import json

import pytest

from agentwriter.llm import LLMResult


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """No real keys, no shared cache: tests never touch the network."""
    monkeypatch.setenv("AW_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)


OUTLINE = {
    "title": "Solid-State Batteries Explained",
    "hook": "Your next car battery might not be liquid inside.",
    "sections": [
        {"heading": "What they are", "key_points": ["solid electrolyte"]},
        {"heading": "Why it matters", "key_points": ["energy density", "safety"]},
    ],
    "search_queries": ["solid-state battery energy density", "solid-state battery safety"],
}

SNIPPETS = [
    {"id": 1, "url": "https://example.org/a", "title": "Source A",
     "text": "Solid-state batteries use a solid electrolyte instead of a liquid one."},
    {"id": 2, "url": "https://example.org/b", "title": "Source B",
     "text": "Prototypes have reached energy densities around 400 Wh/kg."},
    {"id": 3, "url": "https://example.org/a", "title": "Source A",
     "text": "Solid electrolytes are not flammable, which improves safety."},
]

DRAFT = (
    "# Solid-State Batteries Explained\n\n"
    "Your next car battery might not be liquid inside.\n\n"
    "## What they are\n\n"
    "Solid-state batteries replace the liquid electrolyte with a solid one [1].\n\n"
    "## Why it matters\n\nPrototypes reach about 400 Wh/kg [2]. "
    "Solid electrolytes do not burn, which makes them safer [3].\n\n"
    # general explanation (no citation needed) to reach the blog length target
    + "## How they work\n\n"
    + "A battery moves charged particles between two electrodes through an electrolyte. " * 60
)


class FakeLLM:
    """Scripted responses per role; records every call."""

    def __init__(self, scripts: dict[str, list[str]]):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.calls: list[tuple[str, list[dict]]] = []

    def chat(self, role, messages, *, json_mode=False, max_tokens=1500, temperature=0.2):
        self.calls.append((role, messages))
        queue = self.scripts[role]
        text = queue.pop(0) if len(queue) > 1 else queue[0]
        return LLMResult(text=text, model=f"fake:{role}", tokens=100, seconds=0.0)


class FakeSearcher:
    def __init__(self, snippets=None):
        self.snippets = SNIPPETS if snippets is None else snippets
        self.queries: list[str] = []

    def search(self, queries, topic):
        self.queries = list(queries)
        return [dict(s) for s in self.snippets]


def facts_json():
    return json.dumps({"facts": [
        {"source_id": 1, "fact": "Solid-state batteries use a solid electrolyte."},
        {"source_id": 2, "fact": "Prototypes reach about 400 Wh/kg."},
        {"source_id": 3, "fact": "Solid electrolytes are not flammable."},
        {"source_id": 99, "fact": "Hallucinated source should be dropped."},
    ]})


def feedback_json(passed: bool, score: int = 8, unsupported=None):
    return json.dumps({"unsupported_claims": unsupported or [], "issues": [],
                       "score": score, "pass": passed})
