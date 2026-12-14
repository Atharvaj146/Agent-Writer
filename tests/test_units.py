import httpx
import openai
import pytest
from conftest import FakeLLM

from agentwriter.config import ModelSpec
from agentwriter.editor import (
    format_linkedin,
    renumber_citations,
    split_thread,
    truncate_paragraphs,
)
from agentwriter.llm import DiskCache, LLMError, RouterLLM, chat_json, extract_json
from agentwriter.metrics import auto_issues, citation_coverage
from agentwriter.research import best_passages
from agentwriter.state import Feedback


# ---- metrics ----
def test_citation_coverage():
    text = ("# Title\n\nBatteries store 400 Wh/kg [1]. Cars are built by Tesla in Texas. "
            "This is a nice general opinion sentence here. Released in 2024 without citation.")
    m = citation_coverage(text)
    assert m["factual_sentences"] == 3
    assert m["cited_factual"] == 1
    assert m["coverage"] == pytest.approx(0.333, abs=0.001)


def test_citation_after_full_stop_counts():
    assert citation_coverage("Revenue grew 20 percent last year.[2]")["coverage"] == 1.0


def test_auto_issues_flags_bad_and_missing_citations():
    issues = auto_issues("It grew 50 percent in two years [7]. It costs 30 dollars today.", 3)
    assert any("[7]" in i for i in issues)
    assert any("Uncited number" in i for i in issues)


# ---- editor ----
def test_renumber_drops_unknown_and_dedupes():
    facts = [{"id": 1, "source_url": "u1", "title": "T1"},
             {"id": 2, "source_url": "u2", "title": "T2"},
             {"id": 3, "source_url": "u1", "title": "T1"}]
    text, sources = renumber_citations("B [2]. A[1][3]. Bad [9].", facts)
    assert text == "B [1]. A [2]. Bad."
    assert [s["url"] for s in sources] == ["u2", "u1"]


def test_linkedin_strips_markdown_and_truncates():
    text = format_linkedin("## Hook\n\n**Bold** line.\n\n\n\nMore.\n\n#AI #Tech")
    assert text == "Hook\n\nBold line.\n\nMore.\n\n#AI #Tech"
    long = "\n\n".join(["Sentence one is here. Sentence two is here."] * 60) + "\n\n#ai #tech"
    out = truncate_paragraphs(long, 1300)
    assert len(out) <= 1300 and out.endswith("#ai #tech")


def test_split_thread_numbers_and_limits():
    posts = split_thread("First post.\n---\n" + "word " * 120)
    assert all(len(p) <= 280 for p in posts)
    assert posts[0].startswith(f"1/{len(posts)} ")


# ---- research ----
def test_best_passages_prefers_relevant_text():
    text = ("Cats are cute animals that sleep a lot during the day and night. " * 3 +
            "Solid-state battery energy density reached 400 Wh/kg in prototypes from 2024. ")
    top = best_passages(text, {"battery", "energy", "density"}, k=1)
    assert "400 Wh/kg" in top[0]


# ---- llm helpers ----
def test_extract_json_from_fenced_text():
    assert extract_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}


def test_chat_json_repairs_once():
    llm = FakeLLM({"critic": ["not json", '{"score": 8, "pass": true}']})
    fb, results = chat_json(llm, "critic", [{"role": "user", "content": "x"}], Feedback)
    assert fb.passed and fb.score == 8 and len(results) == 2


def test_chat_json_gives_up_after_retry():
    llm = FakeLLM({"critic": ["nope", "still nope"]})
    with pytest.raises(LLMError):
        chat_json(llm, "critic", [{"role": "user", "content": "x"}], Feedback)


class _Msg:
    def __init__(self, content):
        self.content = content


class _Resp:
    def __init__(self, text):
        self.choices = [type("C", (), {"message": _Msg(text)})()]
        self.usage = type("U", (), {"total_tokens": 42})()


class _Client:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.n = 0
        self.chat = type("Chat", (), {})()
        self.chat.completions = self

    def create(self, **kw):
        self.n += 1
        return self.behaviour(kw)


def _rate_limited(_kw):
    req = httpx.Request("POST", "https://x")
    raise openai.RateLimitError("429", response=httpx.Response(429, request=req), body=None)


def test_router_falls_back_and_caches(tmp_path):
    groq = _Client(_rate_limited)
    orouter = _Client(lambda kw: _Resp(f"hello from {kw['model']}"))
    clients = {"groq": groq, "openrouter": orouter}
    chain = {"writer": [ModelSpec("groq", "m1"), ModelSpec("openrouter", "m2")]}
    router = RouterLLM(client_factory=clients.get, cache=DiskCache(tmp_path), chains=chain,
                       sleep=lambda s: None)
    msgs = [{"role": "user", "content": "hi"}]
    r1 = router.chat("writer", msgs)
    assert r1.text == "hello from m2" and r1.model == "openrouter:m2" and not r1.cached
    r2 = router.chat("writer", msgs)
    assert r2.cached and r2.text == r1.text
    assert orouter.n == 1  # second answer came from disk
    assert groq.n == 1  # the cached answer is found before any model is retried


def test_router_errors_when_no_keys(tmp_path):
    router = RouterLLM(client_factory=lambda p: None, cache=DiskCache(tmp_path),
                       chains={"writer": [ModelSpec("groq", "m1")]})
    with pytest.raises(LLMError, match="no API key"):
        router.chat("writer", [{"role": "user", "content": "hi"}])


def _daily_quota(_kw):
    req = httpx.Request("POST", "https://x")
    body = {"message": "Rate limit exceeded: free-models-per-day.", "code": 429}
    raise openai.RateLimitError("429", response=httpx.Response(429, request=req), body=body)


def test_router_skips_provider_after_daily_quota(tmp_path):
    orouter = _Client(_daily_quota)
    groq = _Client(lambda kw: _Resp("from groq"))
    chain = {"writer": [ModelSpec("openrouter", "a:free"), ModelSpec("openrouter", "b:free"),
                        ModelSpec("groq", "g")]}
    router = RouterLLM(client_factory={"groq": groq, "openrouter": orouter}.get,
                       cache=DiskCache(tmp_path), chains=chain)
    assert router.chat("writer", [{"role": "user", "content": "hi"}]).text == "from groq"
    assert orouter.n == 1  # b:free never tried: failed attempts also eat the quota


def test_router_retries_truncated_reasoning_answer(tmp_path):
    budgets = []

    def behaviour(kw):
        budgets.append(kw["max_tokens"])
        resp = _Resp("" if len(budgets) == 1 else "final answer")
        resp.choices[0].finish_reason = "length" if len(budgets) == 1 else "stop"
        return resp

    client = _Client(behaviour)
    router = RouterLLM(client_factory=lambda p: client, cache=DiskCache(tmp_path),
                       chains={"writer": [ModelSpec("openrouter", "r:free")]})
    res = router.chat("writer", [{"role": "user", "content": "hi"}], max_tokens=1200)
    assert res.text == "final answer" and budgets == [1200, 4000]


def test_drop_uncited_claims_keeps_cited_and_headings():
    from agentwriter.editor import drop_uncited_claims

    text = ("# Title\n\nSilicon stores ten times more lithium than graphite. "
            "Toyota targets 2027 for launch [2].\n\n## Next\n\nGreat things are coming soon.")
    claims = ["Silicon stores ten times more lithium than graphite. -- not in evidence",
              "Toyota targets 2027 for launch [2] -- disputed"]
    out, n = drop_uncited_claims(text, claims)
    assert n == 1
    assert "Silicon" not in out and "Toyota targets 2027 for launch [2]." in out
    assert "## Next" in out and "Great things" in out


def _groq_429(message, headers=None):
    def behaviour(_kw):
        req = httpx.Request("POST", "https://x")
        resp = httpx.Response(429, request=req, headers=headers or {})
        raise openai.RateLimitError(message, response=resp, body={"message": message})
    return behaviour


def test_router_waits_on_per_minute_limit_and_keeps_model(tmp_path):
    calls = []

    def behaviour(kw):
        calls.append(1)
        if len(calls) == 1:
            return _groq_429("Rate limit reached on tokens per minute (TPM). "
                             "Please try again in 7.5s.")(kw)
        return _Resp("ok")

    slept = []
    router = RouterLLM(client_factory=lambda p: _Client(behaviour), cache=DiskCache(tmp_path),
                       chains={"critic": [ModelSpec("groq", "q")]}, sleep=slept.append)
    assert router.chat("critic", [{"role": "user", "content": "hi"}]).text == "ok"
    assert slept == [8.0] and not router._dead


def test_router_marks_model_dead_on_daily_limit(tmp_path):
    bad = _Client(_groq_429("Rate limit reached on requests per day (RPD): Limit 1000"))
    good = _Client(lambda kw: _Resp("fallback"))
    clients = {"groq": bad, "openrouter": good}
    router = RouterLLM(client_factory=clients.get, cache=DiskCache(tmp_path),
                       chains={"critic": [ModelSpec("groq", "q"), ModelSpec("openrouter", "g")]})
    assert router.chat("critic", [{"role": "user", "content": "hi"}]).text == "fallback"
    assert "groq:q" in router._dead


def test_normalize_citations():
    from agentwriter.editor import normalize_citations

    assert normalize_citations("A【1】. B［2］. C [1, 3].") == "A[1]. B[2]. C [1][3]."


def test_drop_uncited_claims_refuses_to_gut_the_draft():
    from agentwriter.editor import drop_uncited_claims

    text = "One fake claim here today. Two fake claim here today. Fine sentence [1]."
    claims = ["One fake claim here today", "Two fake claim here today"]
    assert drop_uncited_claims(text, claims) == (text, 0)


def test_model_names_are_not_numbers():
    assert auto_issues("Cas9 cuts DNA at the target site in the cell.", 3) == []
    assert citation_coverage("Researchers use the Cas9 enzyme as a molecular tool."
                             )["factual_sentences"] == 1  # proper noun, not the digit


def test_auto_issues_flags_short_blog_and_thread():
    long_blog = "# T\n\n" + "Batteries slowly lose capacity as they age in use. " * 70
    assert auto_issues(long_blog, 3, "blog") == []
    assert "Too short" in auto_issues("# T\n\nBatteries age over time in use.", 3, "blog")[0]
    assert "3 posts" in auto_issues("one post\n---\ntwo\n---\nthree", 3, "x_thread")[0]
    assert auto_issues("Short LinkedIn post about batteries.", 3, "linkedin") == []
