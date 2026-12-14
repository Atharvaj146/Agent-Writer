"""Claim evidence map: every cited sentence, its sources, and the fact-checker's verdict."""

from __future__ import annotations

from .editor import claim_keys, matches_claim
from .metrics import citation_coverage, citations, sentences


def build_evidence(final_text: str, sources: list[dict], facts: list[dict],
                   feedback: dict | None) -> dict:
    """Return {"claims": [...], "sources": [...], "stats": {...}} for the UI.

    status per claim: "flagged" (the final fact-check still disputes it), "supported" (it was
    checked and not disputed) or "unchecked" (no fact-check result for the final draft).
    """
    by_id = {f["id"]: f for f in facts}
    fb = feedback or {}
    checked = bool(fb) and not fb.get("unavailable")
    keys = claim_keys(fb.get("unsupported_claims") or [])

    claims = []
    for sent in sentences(final_text):
        cites = list(dict.fromkeys(citations(sent)))
        if not cites:
            continue
        if not checked:
            status = "unchecked"
        else:
            status = "flagged" if keys and matches_claim(sent, keys) else "supported"
        claims.append({"text": sent, "cites": cites, "status": status})

    evidence_sources = [
        {
            "n": s["n"], "url": s["url"], "title": s["title"],
            "facts": [{"id": fid, "fact": by_id[fid]["fact"], "snippet": by_id[fid]["snippet"]}
                      for fid in s.get("fact_ids", []) if fid in by_id],
        }
        for s in sources
    ]
    cov = citation_coverage(final_text)
    return {
        "claims": claims,
        "sources": evidence_sources,
        "stats": {
            **cov,
            "cited_sentences": len(claims),
            "flagged": sum(c["status"] == "flagged" for c in claims),
            "supported": sum(c["status"] == "supported" for c in claims),
        },
    }
