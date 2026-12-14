"""Text metrics shared by the critic's automatic checks and the evaluation."""

from __future__ import annotations

import re

CITE = re.compile(r"\[(\d+)\]")
NUMBER = re.compile(r"(?<![A-Za-z\-])\d")  # a standalone number, not "Cas9" or "GPT-4"
_COMMON_CAPS = {"I", "AI", "A", "OK"}


def strip_markdown(text: str) -> str:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s == "---":
            continue  # headings and separators are not sentences
        s = re.sub(r"^[-*+]\s+|^\d+[.)]\s+", "", s)  # list markers
        s = re.sub(r"[*_`]+", "", s)
        s = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", s)  # md links -> text
        s = re.sub(r"(?:^|\s)#\w+", "", s)  # hashtags
        lines.append(s)
    return "\n".join(lines)


def sentences(text: str) -> list[str]:
    """Split content into sentences; citations after the full stop stay with their sentence."""
    t = strip_markdown(text)
    t = re.sub(r"([.!?])\s*((?:\[\d+\]\s*)+)", lambda m: " " + m.group(2).strip() + m.group(1), t)
    parts = re.split(r"(?<=[.!?])\s+|\n+", t)
    return [p.strip() for p in parts if len(re.findall(r"[A-Za-z]{2,}", p)) >= 4]


def citations(sentence: str) -> list[int]:
    return [int(n) for n in CITE.findall(sentence)]


def looks_factual(sentence: str) -> bool:
    """Heuristic: a sentence with a citation, a number, or a mid-sentence proper noun."""
    if CITE.search(sentence):
        return True
    plain = CITE.sub("", sentence)
    if NUMBER.search(plain):
        return True
    words = re.findall(r"[A-Za-z][\w'-]*", plain)[1:]
    return any(w[0].isupper() and w not in _COMMON_CAPS for w in words)


def citation_coverage(text: str) -> dict:
    sents = sentences(text)
    factual = [s for s in sents if looks_factual(s)]
    cited = [s for s in factual if CITE.search(s)]
    return {
        "sentences": len(sents),
        "factual_sentences": len(factual),
        "cited_factual": len(cited),
        "coverage": round(len(cited) / len(factual), 3) if factual else 0.0,
    }


MIN_LENGTH = {"blog": 550, "x_thread": 5}  # words / posts (LinkedIn is capped, not padded)


def length_issue(draft: str, fmt: str | None) -> str | None:
    if fmt == "blog":
        n = len(re.findall(r"\w+", strip_markdown(CITE.sub("", draft))))
        if n < MIN_LENGTH["blog"]:
            return (f"Too short: {n} words; the target is 600-900. Expand the explanation of "
                    "each section (general explanation needs no citation).")
    if fmt == "x_thread":
        n = len([p for p in re.split(r"^\s*-{3,}\s*$", draft, flags=re.M) if p.strip()])
        if n < MIN_LENGTH["x_thread"]:
            return f"Too short: {n} posts; the target is 5-8."
    return None


def auto_issues(draft: str, n_facts: int, fmt: str | None = None) -> list[str]:
    """Cheap deterministic checks run before the LLM critic."""
    issues = [i for i in [length_issue(draft, fmt)] if i]
    bad = sorted({n for n in citations(draft) if n < 1 or n > n_facts})
    if bad:
        issues.append(f"Citations {bad} do not match any fact (valid: 1-{n_facts}).")
    if n_facts:
        uncited = [s for s in sentences(draft) if NUMBER.search(s) and not CITE.search(s)]
        for s in uncited[:3]:
            issues.append(f"Uncited number: {s[:140]!r}")
    return issues
