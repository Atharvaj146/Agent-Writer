import json

from conftest import DRAFT, OUTLINE, FakeLLM, FakeSearcher, facts_json, feedback_json
from langgraph.types import Command

from agentwriter.config import CALL_BUDGET, MAX_REVISIONS
from agentwriter.graph import build_graph, initial_state

CFG = {"configurable": {"thread_id": "t1"}}


def run(llm, searcher=None, fmt="blog", auto=True, mode="full"):
    graph = build_graph(llm, searcher or FakeSearcher(), mode=mode)
    graph.invoke(initial_state("solid-state batteries", "engineers", fmt, auto_approve=auto), CFG)
    return graph, graph.get_state(CFG).values


def scripts(critic):
    return {
        "planner": [json.dumps(OUTLINE)],
        "researcher": [facts_json()],
        "writer": [DRAFT],
        "critic": critic,
        "editor": ["condensed"],
    }


def test_full_pipeline_passes_first_time():
    llm = FakeLLM(scripts([feedback_json(True)]))
    _, s = run(llm)
    assert [r for r, _ in llm.calls] == ["planner", "researcher", "writer", "critic"]
    assert s["llm_calls"] == 4
    assert len(s["facts"]) == 3  # fact citing unknown source 99 dropped
    assert s["revision_count"] == 0
    # facts 1 and 3 share a URL -> one source; citations renumbered by first use
    assert [x["url"] for x in s["sources"]] == ["https://example.org/a", "https://example.org/b"]
    assert "[3]" not in s["final_text"] and "safer [1]" in s["final_text"]
    assert [t["agent"] for t in s["trace"]] == [
        "planner", "human", "researcher", "writer", "critic", "editor"]


def test_revision_loop_is_capped():
    llm = FakeLLM(scripts([feedback_json(False, 5, ["Prototypes reach 400 Wh/kg"])]))
    _, s = run(llm)
    roles = [r for r, _ in llm.calls]
    assert roles.count("writer") == 1 + MAX_REVISIONS
    assert s["revision_count"] == MAX_REVISIONS
    assert s["llm_calls"] <= CALL_BUDGET
    assert s["final_text"]
    # the revision prompt carries the critic's feedback and the previous draft
    revise_prompt = [m for r, m in llm.calls if r == "writer"][1][-1]["content"]
    assert "Prototypes reach 400 Wh/kg" in revise_prompt and "previous draft" in revise_prompt


def test_critic_model_pass_is_overridden_by_unsupported_claims():
    flagged = feedback_json(True, 9, ["Prototypes reach 900 Wh/kg."])
    llm = FakeLLM(scripts([flagged, feedback_json(True)]))
    _, s = run(llm)
    assert s["revision_count"] == 1
    assert s["feedback"]["pass"] is True


def test_human_checkpoint_interrupts_and_resumes_with_edits():
    llm = FakeLLM(scripts([feedback_json(True)]))
    searcher = FakeSearcher()
    graph, s = run(llm, searcher, auto=False)
    snap = graph.get_state(CFG)
    assert snap.next == ("approve_outline",)
    assert "draft" not in s
    edited = dict(OUTLINE, search_queries=["my own query"])
    graph.invoke(Command(resume=edited), CFG)
    s = graph.get_state(CFG).values
    assert searcher.queries == ["my own query"]
    assert s["outline"]["search_queries"] == ["my own query"]
    assert s["trace"][1]["note"] == "edited & approved"
    assert s["final_text"]


def test_no_search_results_still_writes():
    llm = FakeLLM(scripts([feedback_json(True)]))
    _, s = run(llm, FakeSearcher(snippets=[]))
    assert s["facts"] == []
    assert "researcher" not in [r for r, _ in llm.calls]
    assert s["final_text"]


def test_critic_only_mode_skips_planning_and_research():
    llm = FakeLLM(scripts([feedback_json(True)]))
    _, s = run(llm, mode="critic")
    assert [r for r, _ in llm.calls] == ["writer", "critic"]
    assert s["final_text"].startswith("# ")


def test_x_thread_format():
    thread = "\n---\n".join(["Hook post here about batteries."] + [
        "Solid electrolytes are not flammable, which improves safety a lot. " * 5 + "[3]"])
    llm = FakeLLM({**scripts([feedback_json(True)]), "writer": [thread]})
    _, s = run(llm, fmt="x_thread")
    posts = s["final_text"].split("\n\n")
    assert len(posts) >= 3
    assert all(len(p) <= 280 for p in posts)
    assert posts[0].startswith("1/")


class FlakyLLM(FakeLLM):
    """Fails a role from its n-th call on (simulates a free-tier rate limit)."""

    def __init__(self, scripts, fail_role, from_call):
        super().__init__(scripts)
        self.fail_role, self.from_call, self.seen = fail_role, from_call, 0

    def chat(self, role, messages, **kw):
        if role == self.fail_role:
            self.seen += 1
            if self.seen >= self.from_call:
                from agentwriter.llm import LLMError
                raise LLMError("rate limited")
        return super().chat(role, messages, **kw)


def test_critic_outage_keeps_the_draft():
    llm = FlakyLLM(scripts([feedback_json(True)]), "critic", 1)
    _, s = run(llm)
    assert s["final_text"] and s["feedback"]["unavailable"]
    assert s["trace"][-2]["note"].startswith("unavailable")


def test_writer_outage_on_revision_keeps_previous_draft():
    llm = FlakyLLM(scripts([feedback_json(False, 5, ["x claim that is long enough"])]),
                   "writer", 2)
    _, s = run(llm)
    assert s["revision_count"] == 0 and s["final_text"].startswith("# Solid-State")
    assert [t["agent"] for t in s["trace"]][-2:] == ["writer", "editor"]


def test_critic_flags_on_uncited_general_sentences_are_not_counted():
    general = "Batteries slowly wear out with use. -- not supported by the facts"
    llm = FakeLLM(scripts([feedback_json(True, 8, [general])]))
    _, s = run(llm)
    assert s["revision_count"] == 0 and s["feedback"]["pass"] is True
    assert "1 general sentence(s) not counted" in s["trace"][-2]["note"]
