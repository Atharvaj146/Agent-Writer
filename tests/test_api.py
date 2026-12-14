import json

import pytest
from conftest import DRAFT, OUTLINE, FakeLLM, FakeSearcher, facts_json, feedback_json
from fastapi.testclient import TestClient

from agentwriter.server import create_app

BODY = {"topic": "solid-state batteries", "audience": "engineers", "format": "blog",
        "tone": "informative"}


def scripts(critic=None):
    return {"planner": [json.dumps(OUTLINE)], "researcher": [facts_json()],
            "writer": [DRAFT], "critic": critic or [feedback_json(True)], "editor": ["x"]}


@pytest.fixture
def make_client(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "server-key-for-tests")

    def _make(llm=None, limits=(20, 8, 20)):
        llm = llm or FakeLLM(scripts())
        keys = []

        def factory(key, deadline):
            keys.append(key)
            return llm

        app = create_app(llm_factory=factory, searcher_factory=FakeSearcher, limits=limits)
        return TestClient(app), llm, keys

    return _make


def read_events(resp) -> list[tuple[str, dict]]:
    events = []
    for block in resp.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_health(make_client):
    client, *_ = make_client()
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["providers"]["groq"] is True
    assert "x-request-id" in r.headers


def test_plan_returns_outline_only(make_client):
    client, llm, _ = make_client()
    r = client.post("/api/plan", json=BODY)
    assert r.status_code == 200
    assert r.json()["outline"]["title"] == OUTLINE["title"]
    assert [role for role, _ in llm.calls] == ["planner"]  # stops at the human checkpoint


def test_plan_validates_input(make_client):
    client, *_ = make_client()
    assert client.post("/api/plan", json={**BODY, "topic": "x"}).status_code == 422
    assert client.post("/api/plan", json={**BODY, "format": "tiktok"}).status_code == 422


def result_calls(events):
    return events[-1][1]["llm_calls"]


def test_write_streams_steps_and_result(make_client):
    client, llm, _ = make_client()
    edited = dict(OUTLINE, search_queries=["my query"])
    r = client.post("/api/write", json={**BODY, "outline": edited, "edited": True})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = read_events(r)
    names = [e for e, _ in events]
    assert names[0] == "start" and names[-1] == "result"
    steps = [d["node"] for e, d in events if e == "step"]
    assert steps == ["approve_outline", "researcher", "writer", "critic", "editor"]
    active = [d["node"] for e, d in events if e == "active"]
    assert active == steps  # each node is announced before its result arrives
    step_data = [d for e, d in events if e == "step"]
    assert step_data[-1]["llm_calls"] == result_calls(events)  # running total, not lagging
    assert "planner" not in [role for role, _ in llm.calls]  # outline came from the browser
    result = events[-1][1]
    assert result["trace"][0]["note"] == "edited & approved in browser"
    assert result["evidence"]["stats"]["cited_sentences"] == 3
    assert all(c["status"] == "supported" for c in result["evidence"]["claims"])
    src_a = next(s for s in result["evidence"]["sources"] if s["url"].endswith("/a"))
    assert {f["id"] for f in src_a["facts"]} == {1, 3}  # both facts behind source A
    assert result["markdown"].rstrip().endswith("(https://example.org/b)")


def test_write_marks_flagged_claims(make_client):
    flag = feedback_json(False, 5, ["Prototypes reach about 400 Wh/kg [2]. -- not in source"])
    client, *_ = make_client(FakeLLM(scripts([flag])))
    events = read_events(client.post("/api/write", json={**BODY, "outline": OUTLINE}))
    claims = events[-1][1]["evidence"]["claims"]
    flagged = [c["text"] for c in claims if c["status"] == "flagged"]
    assert flagged == ["Prototypes reach about 400 Wh/kg [2]."]


def test_write_reports_quota_errors_as_event(make_client):
    class Broken(FakeLLM):
        def chat(self, role, messages, **kw):
            from agentwriter.llm import LLMError
            raise LLMError("all models failed")

    client, *_ = make_client(Broken(scripts()))
    events = read_events(client.post("/api/write", json={**BODY, "outline": OUTLINE}))
    assert events[-1][0] == "error" and events[-1][1]["code"] == "quota"
    assert "all models failed" not in events[-1][1]["message"]  # internals stay server-side


def test_own_groq_key_is_used_and_gets_its_own_limit(make_client):
    client, _, keys = make_client(limits=(1, 1, 1))
    assert client.post("/api/plan", json=BODY).status_code == 200
    r = client.post("/api/plan", json=BODY)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    own = {"X-Groq-Key": "gsk_" + "a" * 40}
    assert client.post("/api/plan", json=BODY, headers=own).status_code == 200
    assert keys == [None, "gsk_" + "a" * 40]
    bad = {"X-Groq-Key": "not a key"}  # malformed keys are ignored, not forwarded
    assert client.post("/api/plan", json=BODY, headers=bad).status_code == 429


def test_repurpose_uses_same_facts(make_client):
    thread = "Hook about batteries.\n---\nThey reach about 400 Wh/kg [2].\n---\nSafer too [3]."
    llm = FakeLLM({**scripts(), "writer": [thread]})
    client, *_ = make_client(llm)
    result = read_events(client.post("/api/write", json={**BODY, "outline": OUTLINE}))[-1][1]
    piece = {k: result[k] for k in ("topic", "audience", "tone", "format", "draft", "facts",
                                    "outline")}
    r = client.post("/api/repurpose", json={"piece": piece, "target": "x_thread"})
    assert r.status_code == 200
    out = r.json()
    assert out["final_text"].startswith("1/3 ") and out["llm_calls"] == 1
    assert [s["url"] for s in out["sources"]] == ["https://example.org/b", "https://example.org/a"]
    assert client.post("/api/repurpose", json={"piece": piece, "target": "blog"}
                       ).status_code == 400


def test_examples(make_client):
    client, *_ = make_client()
    items = client.get("/api/examples").json()
    assert {i["format"] for i in items} == {"blog", "linkedin", "x_thread"}
    full = client.get(f"/api/examples/{items[0]['id']}").json()
    assert full["final_text"] and "evidence" in full
    assert client.get("/api/examples/nope").status_code == 404


def test_unknown_api_path_is_json_404(make_client):
    client, *_ = make_client()
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


# ---- dev.to drafts (dev.to's API is faked: no network) ----
class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


DEVTO_BODY = {"title": "", "text": "# Batteries\n\nThey store energy [1]. Cells age [2][9].",
              "sources": [{"n": 1, "url": "https://a.example", "title": "A"},
                          {"n": 2, "url": "https://b.example", "title": "B"}]}
DEVTO_KEY = {"x-devto-key": "devto-key-0123456789"}


def test_devto_draft(make_client, monkeypatch):
    sent = {}

    def fake_post(url, **kw):
        sent.update(kw, url=url)
        return FakeResp(201, {"url": "https://dev.to/me/batteries-temp"})

    monkeypatch.setattr("agentwriter.publish.requests.post", fake_post)
    monkeypatch.setattr("agentwriter.publish.devto_draft.__defaults__", (fake_post,))
    client, *_ = make_client()
    r = client.post("/api/publish/devto", json=DEVTO_BODY, headers=DEVTO_KEY)
    assert r.status_code == 200
    assert r.json() == {"url": "https://dev.to/me/batteries-temp",
                        "edit_url": "https://dev.to/me/batteries-temp/edit"}
    article = sent["json"]["article"]
    assert article["published"] is False and article["title"] == "Batteries"
    body = article["body_markdown"]
    assert "[[1]](https://a.example)" in body and "[[2]](https://b.example)" in body
    assert "[9]" in body and "# Batteries" not in body  # unknown cite kept; H1 became the title
    assert "1. [A](https://a.example)" in body
    assert sent["headers"]["api-key"] == "devto-key-0123456789"


def test_devto_needs_key_and_maps_errors(make_client, monkeypatch):
    client, *_ = make_client()
    assert client.post("/api/publish/devto", json=DEVTO_BODY).json()["error"]["code"] == \
        "no_devto_key"
    monkeypatch.setattr("agentwriter.publish.devto_draft.__defaults__",
                        (lambda url, **kw: FakeResp(401, {"error": "unauthorized"}),))
    r = client.post("/api/publish/devto", json=DEVTO_BODY, headers=DEVTO_KEY)
    assert r.status_code == 401 and r.json()["error"]["code"] == "devto_auth"
