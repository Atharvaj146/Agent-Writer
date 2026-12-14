import json

from conftest import DRAFT, OUTLINE, FakeLLM, FakeSearcher, facts_json, feedback_json

from agentwriter.evaluate import (
    cited_claims,
    evaluate_topic,
    parse_single_prompt,
    spot_check,
    summarize,
    summary_table,
    text_metrics,
)

TOPIC = {"id": "ssb", "topic": "solid-state batteries", "audience": "engineers",
         "format": "blog"}

SINGLE = (
    "# Batteries\n\nSolid-state cells use a solid electrolyte [1]. Toyota plans cars in 2027 [2]."
    "\n\nSources:\n[1] https://example.org/a.\n[2] https://dead.example/x\n"
)


def test_parse_single_prompt_splits_body_and_sources():
    body, sources = parse_single_prompt(SINGLE, "blog", "Batteries")
    assert body.startswith("# Batteries") and "Sources" not in body
    assert "[1]" in body
    raw = "Cells use a solid electrolyte【1】.\n\nSources:\n[1] https://a.b"
    body2, _ = parse_single_prompt(raw, "blog", "T")
    assert "[1]" in body2 and "【" not in body2
    assert sources == [{"n": 1, "url": "https://example.org/a"},
                       {"n": 2, "url": "https://dead.example/x"}]


def test_cited_claims_and_metrics():
    text = "Solid-state cells use a solid electrolyte [1]. Toyota plans cars in 2027 [2]."
    items = cited_claims(text, evidence={1: "Solid-state batteries use a solid electrolyte."})
    assert [i["cites"] for i in items] == [[1], [2]]
    assert items[1]["evidence"] == {2: ""}  # unknown source -> no evidence
    items[0]["supported"], items[1]["supported"] = True, False
    uncited = [{"sentence": "It launched in 2019.", "specific": True},
               {"sentence": "Batteries wear out.", "specific": False}]
    m = text_metrics({"text": text, "claims": items, "uncited": uncited, "sources": [{}, {}]})
    assert (m["claims"], m["cited_claims"], m["supported_cited"]) == (3, 2, 1)
    assert m["source_backed"] == 0.333 and m["unsupported_cited"] == 0.5


def test_evaluate_topic_end_to_end_with_fakes():
    verdicts = json.dumps({"verdicts": [{"i": i, "supported": True} for i in range(1, 11)],
                           "specific": [1]})  # one schema answers both verifier prompts
    scores = json.dumps({"scores": [{"piece": "P1", "score": 6}, {"piece": "Piece 2", "score": 8},
                                    {"piece": "p3", "score": 7}]})
    llm = FakeLLM({"planner": [json.dumps(OUTLINE)], "researcher": [facts_json()],
                   "writer": [SINGLE, DRAFT], "critic": [feedback_json(True)], "editor": ["x"],
                   "verifier": [verdicts], "judge": [scores]})
    text = ("Solid-state batteries use a solid electrolyte instead of a liquid one, which "
            "makes them safer. ") * 12
    pages = {"https://example.org/a": {"status": 200, "text": text},
             "https://dead.example/x": {"status": 404, "text": "Not found " * 100}}
    rec = evaluate_topic(llm, FakeSearcher, TOPIC, fetch=lambda u: dict(pages[u]))

    out = rec["outputs"]
    assert set(out) == {"A", "B", "C"}
    assert {u: p["readable"] for u, p in out["A"]["pages"].items()} == {
        "https://example.org/a": True, "https://dead.example/x": False}
    assert out["A"]["claims"][0]["evidence"][1]  # readable page -> evidence passage
    assert out["A"]["metrics"]["llm_calls"] == 1
    assert out["C"]["metrics"]["source_backed"] > 0 and out["C"]["claims"]
    assert sorted(rec["judge"]["labels"].values()) == ["A", "B", "C"]
    assert all(m is not None for m in rec["judge"]["scores"].values())  # "Piece 2" understood
    roles = [r for r, _ in llm.calls]
    assert "verifier" in roles and roles.count("judge") == 1
    assert out["B"]["uncited"][0]["specific"] is True  # classified
    assert out["B"]["metrics"]["uncited_specific"] == 2  # sentence 1 of each batch of 40

    s = summarize([rec])
    assert (s["A"]["cited_urls"], s["A"]["cited_urls_readable"],
            s["A"]["cited_urls_not_found"]) == (2, 1, 1)
    assert "| C. Full pipeline |" in summary_table(s)
    assert spot_check([rec]).count("**Your verdict:**") >= 1


def test_verifier_splits_a_batch_that_keeps_returning_broken_json():
    from agentwriter.evaluate import verify

    class Picky(FakeLLM):
        def chat(self, role, messages, **kw):
            n = messages[1]["content"].count("CLAIM:")  # the prompt, also in repair turns
            self.calls.append((role, messages))
            from agentwriter.llm import LLMResult
            if n > 2:
                return LLMResult("{broken", "fake", 1)
            v = [{"i": i, "supported": True} for i in range(1, n + 1)]
            return LLMResult(json.dumps({"verdicts": v}), "fake", 1)

    items = [{"claim": f"c{i}", "evidence": {1: "e"}} for i in range(4)]
    out, calls, _ = verify(Picky({}), items)
    assert all(it["supported"] for it in out)
    assert calls == 4  # 2 broken (+ repair) then 2 halves
