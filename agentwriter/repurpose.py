"""Repurpose agent: turn a finished piece into another format from the same verified facts.

One LLM call (writer role) + the deterministic editor + cheap automatic checks. No new
research and no new facts, so every citation still points at an already-verified source.
"""

from __future__ import annotations

import time

from . import editor as ed
from . import prompts
from .agents import Agents, _trace
from .evidence import build_evidence
from .llm import ChatLLM
from .metrics import auto_issues


def repurpose(llm: ChatLLM, piece: dict, target: str) -> dict:
    """piece: a finished result (topic, audience, tone, format, draft, facts, outline)."""
    if target == piece["format"]:
        raise ValueError("target format must differ from the source format")
    t0 = time.perf_counter()
    facts = piece.get("facts") or []
    msgs = prompts.repurpose(piece, target)
    res = llm.chat("writer", msgs, max_tokens=2500, temperature=0.5)
    draft = ed.normalize_citations(res.text)
    issues = auto_issues(draft, len(facts)) if facts else []

    state = {**piece, "format": target, "draft": draft, "feedback": None, "llm_calls": 1}
    edited = Agents.editor(Agents(llm, searcher=None), state)  # deterministic, no LLM here
    trace = [_trace("repurpose", [res], t0, f"{piece['format']} -> {target}"),
             *edited["trace"]]
    final_text, sources = edited["final_text"], edited["sources"]
    return {
        "format": target,
        "draft": draft,
        "final_text": final_text,
        "sources": sources,
        "issues": issues,
        "evidence": build_evidence(final_text, sources, facts, None),
        "llm_calls": 1 + edited["llm_calls"],
        "trace": trace,
    }
