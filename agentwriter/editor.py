"""Deterministic platform formatting: citation renumbering, length limits, thread split."""

from __future__ import annotations

import re

from .config import LINKEDIN_MAX, X_MAX
from .metrics import CITE


def normalize_citations(text: str) -> str:
    """Turn 【1】 / ［1］ / [1, 3] style citations into [1] / [1][3]."""
    text = re.sub(r"[【［]\s*(\d+)\s*[】］]", r"[\1]", text)
    return re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]",
                  lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), text)


def renumber_citations(text: str, facts: list[dict]) -> tuple[str, list[dict]]:
    """Map fact ids [n] to source numbers (one per unique URL, in order of first use)."""
    by_id = {f["id"]: f for f in facts}
    order: dict[str, int] = {}
    sources: list[dict] = []

    def repl(m: re.Match) -> str:
        fact = by_id.get(int(m.group(1)))
        if not fact:
            return ""  # drop citations that point nowhere
        url = fact["source_url"]
        if url not in order:
            order[url] = len(order) + 1
            sources.append({"n": order[url], "url": url, "title": fact.get("title") or url,
                            "fact_ids": []})
        src = sources[order[url] - 1]
        if fact["id"] not in src["fact_ids"]:
            src["fact_ids"].append(fact["id"])
        return f"[{order[url]}]"

    out = CITE.sub(repl, text)
    out = re.sub(r"(\[\d+\])(?:\s*\1)+", r"\1", out)  # [1][1] -> [1]
    out = re.sub(r"[ \t]+([.,;:!?])", r"\1", out)
    out = re.sub(r"(?<=[^\s\[\]])\[(\d+)\]", r" [\1]", out)  # "word[1]" -> "word [1]"
    return out, sources


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def claim_keys(claims: list[str]) -> list[str]:
    """Normalized prefixes of the critic's quoted sentences (reason after ' -- ' dropped)."""
    keys = [norm(CITE.sub("", c.split(" -- ")[0]))[:80] for c in claims]
    return [k for k in keys if len(k) >= 20]


def matches_claim(sentence: str, keys: list[str]) -> bool:
    n = norm(CITE.sub("", sentence))
    return any(k in n or (len(n) >= 20 and n in k) for k in keys)


def drop_uncited_claims(text: str, claims: list[str]) -> tuple[str, int]:
    """Remove sentences the fact-checker flagged that carry no citation at all.

    Cited sentences are kept: the reader can check them against the source.
    """
    keys = claim_keys(claims)
    if not keys:
        return text, 0
    total = sum(len(re.split(r"(?<=[.!?])\s+", ln)) for ln in text.splitlines()
                if ln.strip() and not ln.lstrip().startswith("#"))
    removed, out = 0, []
    for line in text.splitlines():
        if line.lstrip().startswith("#") or not line.strip():
            out.append(line)
            continue
        parts = re.split(r"(?<=[.!?])\s+", line)
        kept = []
        for part in parts:
            if matches_claim(part, keys) and not CITE.search(part):
                removed += 1
            else:
                kept.append(part)
        if kept:
            out.append(line if len(kept) == len(parts) else " ".join(kept))
    if removed > total / 2:  # the draft is mostly unverified: keep it, the UI flags it
        return text, 0
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip(), removed


def format_blog(text: str, title: str) -> str:
    text = text.strip()
    if not text.startswith("# "):
        text = f"# {title}\n\n{text}"
    return text


def format_linkedin(text: str) -> str:
    lines = []
    for line in text.strip().splitlines():
        line = re.sub(r"^#{1,6}\s+", "", line)  # headings (LinkedIn has no Markdown); keep #tags
        line = re.sub(r"\*\*|__", "", line)
        lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def truncate_paragraphs(text: str, limit: int = LINKEDIN_MAX) -> str:
    """Drop whole trailing paragraphs/sentences until the text fits (keeps hashtags line)."""
    if len(text) <= limit:
        return text
    paras = text.split("\n\n")
    tags = paras.pop() if paras and paras[-1].lstrip().startswith("#") else ""
    while paras and len("\n\n".join(paras + ([tags] if tags else []))) > limit:
        last = paras[-1]
        sents = re.split(r"(?<=[.!?])\s+", last)
        if len(sents) > 1:
            paras[-1] = " ".join(sents[:-1])
        else:
            paras.pop()
    out = "\n\n".join(paras + ([tags] if tags else []))
    return out if len(out) <= limit else out[: limit - 1].rsplit(" ", 1)[0] + "…"


def _wrap(text: str, limit: int) -> list[str]:
    """Greedy split by sentences, then words, so each chunk is <= limit."""
    chunks, cur = [], ""
    pieces = re.split(r"(?<=[.!?])\s+", text.strip())
    for piece in pieces:
        words = [piece] if len(piece) <= limit else piece.split()
        for w in words:
            cand = f"{cur} {w}".strip()
            if len(cand) <= limit:
                cur = cand
            else:
                if cur:
                    chunks.append(cur)
                cur = w[:limit]
    if cur:
        chunks.append(cur)
    return chunks


def split_thread(text: str, limit: int = X_MAX) -> list[str]:
    raw = re.split(r"^\s*-{3,}\s*$", text.strip(), flags=re.M)
    if len(raw) == 1:  # model ignored the separator: fall back to blank lines
        raw = text.strip().split("\n\n")
    posts: list[str] = []
    body_limit = limit - 7  # room for "10/10 "
    for p in raw:
        p = re.sub(r"^\s*\d+\s*/\s*\d+\s*", "", format_linkedin(p)).strip()
        p = re.sub(r"\s*\n\s*", " ", p)
        if p:
            posts.extend(_wrap(p, body_limit))
    n = len(posts)
    return [f"{i}/{n} {p}" for i, p in enumerate(posts, 1)]


def sources_markdown(sources: list[dict]) -> str:
    return "\n".join(f"{s['n']}. [{s['title']}]({s['url']})" for s in sources)


def export_markdown(final_text: str, sources: list[dict], fmt: str) -> str:
    body = final_text  # x_thread: posts are already separated by blank lines
    if sources:
        body += "\n\n## Sources\n\n" + sources_markdown(sources)
    return body + "\n"
