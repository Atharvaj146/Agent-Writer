"""A/B/C evaluation. Every number in the README comes from a run of this script.

Systems (same writer model in all three):
  A  single prompt  - one writer call, asked to cite real web sources from its own knowledge
  B  writer+critic  - writer -> critic loop (<= 2 revisions) -> editor; no plan, no research
  C  full pipeline  - planner -> researcher -> writer <-> critic -> editor (outline auto-approved)

Measured per output:
  factual sentences, citation coverage  deterministic (metrics.py)
  cited-claim verification              a verifier model (not the critic that approved C) reads
                                        each cited sentence with the text of the source it cites:
                                        C -> the passage the fact was taken from;
                                        A -> the cited URL, fetched during the evaluation
  source-backed claims                  factual sentences with >= 1 supporting citation / factual
  unsupported cited claims              cited sentences whose sources do not support them / cited
  quality 1-10                          blind judge from another model family: the three outputs,
                                        citations and source lists removed, shuffled, one call
  LLM calls, seconds                    seconds only counted when no cached call was involved

Usage:
  python -m agentwriter.evaluate --run 2026-12-14            # resumable: finished topics skip
  python -m agentwriter.evaluate --run 2026-12-14 --limit 2  # smoke test
  python -m agentwriter.evaluate --run 2026-12-14 --summarize --readme
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from .config import chain_for
from .editor import format_blog, format_linkedin, normalize_citations, split_thread
from .llm import ChatLLM, LLMError, chat_json
from .metrics import CITE, citation_coverage, citations, sentences
from .prompts import FORMAT_RULES

ROOT = Path(__file__).resolve().parent.parent
SYSTEMS = {"A": "Single prompt", "B": "Writer + critic loop", "C": "Full pipeline"}
EVIDENCE_CHARS = 900
# Fixed during the evaluation: all three systems must use the same writer, so it never falls
# back to another model (the run stops and resumes later instead); the critic never uses the
# verifier's model (gpt-oss-20b) or the writer's.
EVAL_CHAINS = {
    "writer": "groq:openai/gpt-oss-120b",
    "researcher": "groq:openai/gpt-oss-120b",
    "critic": "groq:qwen/qwen3.8-27b,openrouter:google/gemma-4-31b-it:free,"
              "openrouter:meta/muse-ember-1.1:free",
}
VERIFY_BATCH = 10


# ----------------------------------------------------------------------------- systems
def single_prompt_messages(t: dict) -> list[dict]:
    return [
        {"role": "system", "content": "You are an expert writer who writes clear, accurate, "
         "engaging content and cites sources precisely."},
        {"role": "user", "content": (
            f"Write {FORMAT_RULES[t['format']]}\n\nTopic: {t['topic']}\n"
            f"Audience: {t['audience']}\nTone: informative\n\n"
            "Support factual claims with numbered citations like [1] that point to real, "
            "specific web pages. After the content, add a line 'Sources:' followed by one "
            "source per line in the form '[n] URL'.\n\nReturn only the content and the sources."
        )},
    ]


_SOURCES_HEADER = re.compile(r"^\s*(?:#+\s*)?\**\s*(?:sources|references)\s*:?\s*\**\s*$",
                             re.I | re.M)
_SOURCE_LINE = re.compile(r"^\s*[-*]?\s*\[?(\d+)\]?[.):]?\s*.*?(https?://[^\s)>\]]+)", re.M)


def parse_single_prompt(text: str, fmt: str, title: str) -> tuple[str, list[dict]]:
    """Split a single-prompt answer into (formatted body, [{n, url}]); same deterministic
    formatting as the editor uses, so only the content differs between systems."""
    m = _SOURCES_HEADER.search(text)
    body, tail = (text[: m.start()], text[m.end():]) if m else (text, "")
    sources = {int(n): url.rstrip(".,;") for n, url in _SOURCE_LINE.findall(tail)}
    body = normalize_citations(body.strip())  # 【1】 / [1, 3] -> [1] / [1][3], as for C
    if fmt == "blog":
        body = format_blog(body, title)
    elif fmt == "linkedin":
        body = format_linkedin(body)
    else:
        body = "\n\n".join(split_thread(body))
    return body, [{"n": n, "url": u} for n, u in sorted(sources.items())]


def run_a(llm: ChatLLM, t: dict) -> dict:
    t0 = time.perf_counter()
    res = llm.chat("writer", single_prompt_messages(t), max_tokens=2500)
    body, sources = parse_single_prompt(res.text, t["format"], t["topic"])
    return {"text": body, "sources": sources, "llm_calls": 1, "cached_calls": int(res.cached),
            "seconds": round(time.perf_counter() - t0, 1), "models": [res.model]}


def run_graph(llm: ChatLLM, searcher, t: dict, mode: str) -> dict:
    from .graph import build_graph, initial_state

    t0 = time.perf_counter()
    g = build_graph(llm, searcher, mode=mode)
    s = g.invoke(initial_state(t["topic"], t["audience"], t["format"], auto_approve=True),
                 {"configurable": {"thread_id": f"{mode}-{t['id']}"}})
    trace = s.get("trace", [])
    return {
        "text": s.get("final_text", ""), "sources": s.get("sources") or [],
        "facts": s.get("facts") or [], "feedback": s.get("feedback"),
        "revisions": s.get("revision_count", 0), "llm_calls": s.get("llm_calls", 0),
        "cached_calls": sum(e["calls"] for e in trace if e.get("cached")),
        "seconds": round(time.perf_counter() - t0, 1), "trace": trace,
        "models": sorted({m for e in trace for m in e["model"].split(", ") if m != "-"}),
    }


# ----------------------------------------------------------------------------- evidence
def evidence_for_c(out: dict) -> dict[int, str]:
    facts = {f["id"]: f for f in out.get("facts", [])}
    return {s["n"]: "\n".join(facts[i]["snippet"] for i in s.get("fact_ids", []) if i in facts)
            for s in out["sources"]}


MIN_PAGE_CHARS = 800  # shorter extracts are error, login or "enable JavaScript" pages


def fetch_page(url: str) -> dict:
    """Fetch a cited page (free, no LLM): HTTP status and readable main text."""
    import requests
    import trafilatura

    from .research import UA

    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=8)
        text = ""
        if "html" in r.headers.get("content-type", "") and len(r.content) < 3_000_000:
            text = (trafilatura.extract(r.text, include_comments=False) or "")[:60000]
        return {"status": r.status_code, "text": text}
    except Exception as e:  # DNS failure, timeout, TLS error...
        return {"status": None, "text": "", "error": type(e).__name__}


def fetch_pages(urls: list[str], fetch=None) -> dict[str, dict]:
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = dict(zip(urls, pool.map(fetch or fetch_page, urls), strict=True))
    for p in pages.values():
        p["readable"] = p.get("status") == 200 and len(p["text"]) >= MIN_PAGE_CHARS
        if not p["readable"]:
            p["text"] = ""
    return pages


def best_evidence(page: str, sentence: str) -> str:
    from .research import _terms, best_passages

    if not page:
        return ""
    return "\n".join(best_passages(page, _terms(CITE.sub("", sentence)), k=2))


def cited_claims(text: str, evidence: dict[int, str] | None = None,
                 pages: dict[int, str] | None = None) -> list[dict]:
    """Every cited sentence with the evidence for each source it cites."""
    items = []
    for s in sentences(text):
        cites = list(dict.fromkeys(citations(s)))
        if not cites:
            continue
        ev = {}
        for n in cites:
            if evidence is not None:
                ev[n] = (evidence.get(n) or "")[:EVIDENCE_CHARS]
            else:
                ev[n] = best_evidence((pages or {}).get(n, ""), s)[:EVIDENCE_CHARS]
        items.append({"claim": CITE.sub("", s).strip(), "cites": cites, "evidence": ev})
    return items


# ----------------------------------------------------------------------------- verifier
class Verdict(BaseModel):
    i: int
    supported: bool
    reason: str = ""


class Verdicts(BaseModel):
    verdicts: list[Verdict] = Field(default_factory=list)


def verify_messages(items: list[dict]) -> list[dict]:
    blocks = []
    for i, it in enumerate(items, 1):
        ev = "\n".join(f"[source {n}] {txt or '(no text: page missing or unreadable)'}"
                       for n, txt in it["evidence"].items())
        blocks.append(f"{i}. CLAIM: {it['claim']}\nEVIDENCE:\n{ev}")
    return [
        {"role": "system", "content": "You are a strict, fair fact-checker."},
        {"role": "user", "content": (
            "For each numbered claim, decide whether its evidence (text from the sources the "
            "claim cites) supports it. supported=true only if the evidence states or directly "
            "implies every specific part of the claim (numbers, names, dates, causes). General "
            "framing that the evidence agrees with counts as supported. Missing or unrelated "
            "evidence means supported=false.\n\n"
            'Return JSON: {"verdicts": [{"i": 1, "supported": true, "reason": "short"}]} with '
            f"one entry per claim, i = 1..{len(items)}.\n\n" + "\n\n".join(blocks)
        )},
    ]


def _ask_batch(llm: ChatLLM, batch: list, messages, schema, max_tokens: int, stats: dict):
    """One verifier call for a batch; if the model keeps returning broken JSON, split the
    batch in two (a different prompt, so the cached broken answer is not reused)."""
    try:
        v, results = chat_json(llm, "verifier", messages(batch), schema, max_tokens=max_tokens)
    except LLMError as e:
        stats["calls"] += e.calls
        if "invalid JSON" not in str(e) or len(batch) == 1:
            e.calls = stats["calls"]
            raise
        mid = len(batch) // 2
        return (_ask_batch(llm, batch[:mid], messages, schema, max_tokens, stats)
                + _ask_batch(llm, batch[mid:], messages, schema, max_tokens, stats))
    stats["calls"] += len(results)
    stats["models"].update(r.model for r in results)
    return [(batch, v)]


def verify(llm: ChatLLM, items: list[dict]) -> tuple[list[dict], int, list[str]]:
    """Attach supported/reason to each item. Returns (items, llm_calls, models)."""
    stats = {"calls": 0, "models": set()}
    for start in range(0, len(items), VERIFY_BATCH):
        for batch, v in _ask_batch(llm, items[start: start + VERIFY_BATCH], verify_messages,
                                   Verdicts, 2500, stats):
            by_i = {x.i: x for x in v.verdicts}
            for i, it in enumerate(batch, 1):
                x = by_i.get(i)
                it["supported"] = bool(x and x.supported)
                it["reason"] = x.reason if x else "no verdict returned (counted as unsupported)"
    return items, stats["calls"], sorted(stats["models"])


class Specific(BaseModel):
    specific: list[int] = Field(default_factory=list)


CLASSIFY_BATCH = 40


def classify_messages(sents: list[str]) -> list[dict]:
    listing = "\n".join(f"{i}. {s}" for i, s in enumerate(sents, 1))
    return [
        {"role": "system", "content": "You are a careful fact-checking editor."},
        {"role": "user", "content": (
            "Below are sentences from an article that carry no source citation. List the "
            "numbers of the sentences that make a SPECIFIC factual claim a careful reader would "
            "want a source for: a number, statistic, amount or duration, a date or year, a "
            "claim about a named person, organisation, study, product or event, a research "
            "finding, or a precise technical or causal claim beyond common textbook knowledge. "
            "Do NOT list general explanations of how or why something works, definitions, "
            "background everyone in the field agrees on, opinions, questions, advice or "
            "transitions.\n\n"
            'Return JSON: {"specific": [2, 5]} (an empty list if none).\n\n' + listing
        )},
    ]


def classify_uncited(llm: ChatLLM, sents: list[str]) -> tuple[list[bool], int, list[str]]:
    stats, flags = {"calls": 0, "models": set()}, []
    for start in range(0, len(sents), CLASSIFY_BATCH):
        for batch, v in _ask_batch(llm, sents[start: start + CLASSIFY_BATCH], classify_messages,
                                   Specific, 1500, stats):
            flags += [i in set(v.specific) for i in range(1, len(batch) + 1)]
    return flags, stats["calls"], sorted(stats["models"])


# ----------------------------------------------------------------------------- judge
class Score(BaseModel):
    piece: str
    score: int = Field(ge=1, le=10)
    reason: str = ""


class Scores(BaseModel):
    scores: list[Score]


def blind(text: str) -> str:
    """Remove citation markers so the judge cannot tell which system wrote what."""
    return re.sub(r"\s+([.,;:!?])", r"\1", CITE.sub("", text)).strip()


def judge_messages(t: dict, pieces: list[tuple[str, str]]) -> list[dict]:
    body = "\n\n".join(f"=== {label} ===\n{blind(text)}" for label, text in pieces)
    return [
        {"role": "system", "content": "You are an experienced editor judging writing quality."},
        {"role": "user", "content": (
            f"Three {FORMAT_RULES[t['format']].split(':')[0].split(',')[0]} drafts on the topic "
            f"'{t['topic']}' for {t['audience']}. Score each from 1 to 10 for overall quality: "
            "clarity, structure, engagement, depth and specificity, and fit to the format and "
            "audience. Judge each on its own merits; differences in formatting or numbering of "
            "posts do not matter.\n\n"
            'Return JSON: {"scores": [{"piece": "P1", "score": 7, "reason": "short"}, ...]}\n\n'
            + body
        )},
    ]


def judge(llm: ChatLLM, t: dict, outputs: dict[str, dict]) -> dict:
    order = sorted(outputs)
    random.Random(t["id"]).shuffle(order)
    labels = {f"P{i}": sys_ for i, sys_ in enumerate(order, 1)}
    pieces = [(lab, outputs[s]["text"]) for lab, s in labels.items()]
    v, results = chat_json(llm, "judge", judge_messages(t, pieces), Scores, max_tokens=1200)
    by_label = {}
    for x in v.scores:  # accept "P1", "p1", "Piece 1"
        m = re.search(r"\d+", x.piece)
        if m:
            by_label[f"P{m.group()}"] = x
    return {"labels": labels, "models": sorted({r.model for r in results}),
            "llm_calls": len(results),
            "scores": {s: (by_label[lab].score if lab in by_label else None)
                       for lab, s in labels.items()},
            "reasons": {s: (by_label[lab].reason if lab in by_label else "")
                        for lab, s in labels.items()}}


# ----------------------------------------------------------------------------- metrics
def text_metrics(out: dict) -> dict:
    """claims = cited sentences + uncited sentences the verifier marked as specific."""
    cited = out.get("claims", [])
    supported = sum(1 for c in cited if c.get("supported"))
    uncited_specific = sum(1 for u in out.get("uncited", []) if u.get("specific"))
    claims = len(cited) + uncited_specific
    return {
        "words": len(re.findall(r"\w+", blind(out["text"]))),
        "claims": claims,
        "cited_claims": len(cited),
        "supported_cited": supported,
        "uncited_specific": uncited_specific,
        "source_backed": round(supported / claims, 3) if claims else None,
        "citation_coverage": round(len(cited) / claims, 3) if claims else None,
        "unsupported_cited": round(1 - supported / len(cited), 3) if cited else None,
        "sources": len(out.get("sources", [])),
        "regex": citation_coverage(out["text"]),  # the app's cheap heuristic, for reference
    }


def generate(llm: ChatLLM, searcher_factory, t: dict, fetch=None) -> dict:
    """Stage 1: run A, B and C, and collect each cited claim with its evidence."""
    outputs = {"A": run_a(llm, t), "B": run_graph(llm, searcher_factory(), t, "critic"),
               "C": run_graph(llm, searcher_factory(), t, "full")}
    # A: fetch the pages it cites; C: the passages its facts came from; B cites nothing
    a = outputs["A"]
    pages = fetch_pages(list(dict.fromkeys(s["url"] for s in a["sources"])), fetch)
    a["pages"] = {u: {"status": p.get("status"), "readable": p["readable"],
                      "chars": len(p["text"])} for u, p in pages.items()}
    a["claims"] = cited_claims(a["text"],
                               pages={s["n"]: pages[s["url"]]["text"] for s in a["sources"]})
    outputs["C"]["claims"] = cited_claims(outputs["C"]["text"],
                                          evidence=evidence_for_c(outputs["C"]))
    outputs["B"]["claims"] = cited_claims(outputs["B"]["text"], evidence={})
    for out in outputs.values():
        out["uncited"] = [{"sentence": s} for s in sentences(out["text"]) if not CITE.search(s)]
    return {"topic": t, "outputs": outputs, "verified": False, "judge": None,
            "verifier_models": [], "eval_llm_calls": 0}


def verify_stage(llm: ChatLLM, rec: dict) -> dict:
    """Stage 2: verify every cited claim, and find the uncited specific claims."""
    for key in ("A", "B", "C"):
        out = rec["outputs"][key]
        if out["claims"]:
            _, n, models = verify(llm, out["claims"])
            rec["eval_llm_calls"] += n
            rec["verifier_models"] = sorted(set(rec["verifier_models"]) | set(models))
        if out["uncited"]:
            flags, n, models = classify_uncited(llm, [u["sentence"] for u in out["uncited"]])
            for u, f in zip(out["uncited"], flags, strict=True):
                u["specific"] = f
            rec["eval_llm_calls"] += n
            rec["verifier_models"] = sorted(set(rec["verifier_models"]) | set(models))
    rec["verified"] = True
    return rec


def judge_stage(llm: ChatLLM, rec: dict, sleep=time.sleep, tries: int = 3) -> dict:
    """Stage 3: blind quality judge. Free judge models are often busy: wait and retry."""
    for attempt in range(tries):
        try:
            rec["judge"] = judge(llm, rec["topic"], rec["outputs"])
            break
        except LLMError as e:
            rec["eval_llm_calls"] += e.calls
            if attempt == tries - 1:
                raise
            sleep(30 * (attempt + 1))
    rec["eval_llm_calls"] += rec["judge"]["llm_calls"]
    return finish(rec)


def finish(rec: dict) -> dict:
    scores = rec["judge"]["scores"]
    for key, out in rec["outputs"].items():
        out["metrics"] = {**text_metrics(out), "quality": scores.get(key),
                          "llm_calls": out["llm_calls"], "seconds": out["seconds"],
                          "cached_calls": out["cached_calls"]}
    rec["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    rec["git_commit"] = _git("rev-parse", "HEAD")  # the code this topic was finished with
    return rec


def evaluate_topic(llm: ChatLLM, searcher_factory, t: dict, fetch=None) -> dict:
    return judge_stage(llm, verify_stage(llm, generate(llm, searcher_factory, t, fetch)))


# ----------------------------------------------------------------------------- summary
def _median(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 1) if xs else None


def summarize(records: list[dict]) -> dict:
    out = {}
    for key in SYSTEMS:
        ms = [r["outputs"][key]["metrics"] for r in records]
        claims = sum(m["claims"] for m in ms)
        cited = sum(m["cited_claims"] for m in ms)
        backed = sum(m["supported_cited"] for m in ms)
        q = [m["quality"] for m in ms if m["quality"] is not None]
        uncached = [m["seconds"] for m in ms if m["cached_calls"] == 0]
        out[key] = {
            "system": SYSTEMS[key], "topics": len(ms),
            "claims": claims, "cited_claims": cited, "supported_cited": backed,
            "source_backed": round(backed / claims, 3) if claims else None,
            "citation_coverage": round(cited / claims, 3) if claims else None,
            "words_median": _median([m["words"] for m in ms]),
            "unsupported_cited": round(1 - backed / cited, 3) if cited else None,
            "quality_mean": round(statistics.mean(q), 2) if q else None,
            "quality_n": len(q),
            "llm_calls_median": _median([m["llm_calls"] for m in ms]),
            "llm_calls_max": max((m["llm_calls"] for m in ms), default=None),
            "seconds_median": _median(uncached), "seconds_n": len(uncached),
        }
    pages = [p for r in records for p in r["outputs"]["A"].get("pages", {}).values()]
    out["A"]["cited_urls"] = len(pages)
    out["A"]["cited_urls_readable"] = sum(p["readable"] for p in pages)
    out["A"]["cited_urls_not_found"] = sum(p["status"] in (404, 410) for p in pages)
    out["A"]["cited_urls_blocked_or_error"] = (len(pages) - out["A"]["cited_urls_readable"]
                                               - out["A"]["cited_urls_not_found"])
    return out


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.0f}%"


def summary_table(s: dict) -> str:
    rows = [
        "| System | Source-backed claims | Citation coverage | Unsupported cited claims "
        "| Quality (1-10, blind judge) | LLM calls (median) | Latency (median) |",
        "|---|---|---|---|---|---|---|",
    ]
    for key in SYSTEMS:
        m = s[key]
        q = "n/a" if m["quality_mean"] is None else f"{m['quality_mean']:.1f}"
        sec = "n/a" if m["seconds_median"] is None else f"{m['seconds_median']:.0f} s"
        rows.append(f"| {key}. {m['system']} | **{_pct(m['source_backed'])}** "
                    f"| {_pct(m['citation_coverage'])} | {_pct(m['unsupported_cited'])} "
                    f"| {q} | {m['llm_calls_median']:g} | {sec} |")
    return "\n".join(rows)


def spot_check(records: list[dict], k: int = 5, seed: int = 7) -> str:
    """Sample verified claims (both verdicts, systems A and C) for a manual check."""
    pool = [(r["topic"]["id"], key, c) for r in records for key in ("A", "C")
            for c in r["outputs"][key].get("claims", [])]
    rng = random.Random(seed)
    yes = [p for p in pool if p[2].get("supported")]
    no = [p for p in pool if not p[2].get("supported")]
    picks = rng.sample(yes, min(3, len(yes))) + rng.sample(no, min(k - min(3, len(yes)), len(no)))
    lines = ["# Manual spot check (5 claims)", "",
             "For each claim, read the evidence (or open the source) and write **yes** if the "
             "source supports the claim, **no** if not. Then compare with the verifier.", ""]
    for i, (tid, key, c) in enumerate(picks, 1):
        ev = "\n".join(f"> [source {n}] {txt[:600] or '(page missing or unreadable)'}"
                       for n, txt in c["evidence"].items())
        lines += [f"## {i}. `{tid}` · system {key}", "", f"**Claim:** {c['claim']}", "",
                  ev, "", f"**Verifier:** {'supported' if c['supported'] else 'NOT supported'}"
                  f" — {c.get('reason', '')}", "", "**Your verdict:** ____", ""]
    return "\n".join(lines)


# ----------------------------------------------------------------------------- run
def _git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def write_config(run_dir: Path, topics_file: Path, n_topics: int) -> None:
    from importlib.metadata import version

    roles = ["planner", "researcher", "writer", "critic", "editor", "verifier", "judge"]
    cfg = {
        "run": run_dir.name, "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": _git("rev-parse", "HEAD"), "git_dirty": bool(_git("status", "--porcelain")),
        "topics_file": str(topics_file.relative_to(ROOT)), "topics": n_topics,
        "chains": {r: [f"{m.provider}:{m.model}" for m in chain_for(r)] for r in roles},
        "python": sys.version.split()[0],
        "packages": {p: version(p) for p in ("langgraph", "openai", "pydantic", "ddgs")},
    }
    cfg["chains_overridden"] = [r for r in roles if os.environ.get(f"AW_{r.upper()}_MODELS")]
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def save(path: Path, rec: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")


def load_records(run_dir: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((run_dir / "topics").glob("*.json"))]


def write_summary(run_dir: Path) -> dict:
    records = load_records(run_dir)
    s = summarize(records)
    (run_dir / "summary.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    md = [f"# Evaluation `{run_dir.name}`", "",
          f"{len(records)} topics · commit `{cfg['git_commit'][:7]}` · "
          f"writer `{cfg['chains']['writer'][0]}` · verifier `{cfg['chains']['verifier'][0]}` · "
          f"judge `{cfg['chains']['judge'][0]}`", "", summary_table(s), ""]
    a = s["A"]
    if a["cited_urls"]:
        md.append(f"The single prompt cited {a['cited_urls']} URLs: {a['cited_urls_readable']} "
                  f"readable, {a['cited_urls_not_found']} not found (404/410), "
                  f"{a['cited_urls_blocked_or_error']} blocked, paywalled or unreachable.")
    (run_dir / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (run_dir / "spot_check.md").write_text(spot_check(records), encoding="utf-8")
    return s


def update_readme(run_dir: Path) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    table = (run_dir / "summary.md").read_text(encoding="utf-8").split("\n", 2)[2].strip()
    block = (f"<!-- results:start (generated by `python -m agentwriter.evaluate --run "
             f"{run_dir.name} --summarize --readme`) -->\n{table}\n\n"
             f"Full data: [`results/{run_dir.name}/`](results/{run_dir.name}/)\n"
             f"<!-- results:end -->")
    new, n = re.subn(r"<!-- results:start.*?<!-- results:end -->", block, text, flags=re.S)
    if not n:
        raise SystemExit("README has no <!-- results:start --> ... <!-- results:end --> block")
    readme.write_text(new, encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run", required=True, help="results/<run>/ folder name")
    ap.add_argument("--topics", default=str(ROOT / "eval" / "topics.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--summarize", action="store_true", help="only rebuild the summary")
    ap.add_argument("--readme", action="store_true", help="copy the table into README.md")
    args = ap.parse_args(argv)

    run_dir = ROOT / "results" / args.run
    (run_dir / "topics").mkdir(parents=True, exist_ok=True)
    if not args.summarize:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
        # a cache per run: resuming is free, and fresh calls give honest latency
        os.environ.setdefault("AW_CACHE_DIR", str(run_dir / ".cache"))
        for role, models in EVAL_CHAINS.items():
            os.environ.setdefault(f"AW_{role.upper()}_MODELS", models)
        from .llm import RouterLLM
        from .research import WebSearcher

        topics = json.loads(Path(args.topics).read_text(encoding="utf-8"))
        if args.limit:
            topics = topics[: args.limit]
        if not (run_dir / "config.json").exists():
            write_config(run_dir, Path(args.topics).resolve(), len(topics))
        llm = RouterLLM()
        for t in topics:
            done = run_dir / "topics" / f"{t['id']}.json"
            partial = run_dir / "partial" / f"{t['id']}.json"
            if done.exists():
                print(f"[skip] {t['id']} (done)")
                continue
            t0 = time.perf_counter()
            try:
                if partial.exists():  # outputs kept from an earlier attempt: real timings
                    rec = json.loads(partial.read_text(encoding="utf-8"))
                else:
                    rec = generate(llm, WebSearcher, t)
                    save(partial, rec)
            except LLMError as e:
                print(f"[stop] {t['id']}: {e}\nFree quota used up (Groq: 200K tokens/day per "
                      "model, rolling); rerun the same command later to resume.")
                break
            try:
                if not rec["verified"]:
                    rec = verify_stage(llm, rec)
                    save(partial, rec)
                rec = judge_stage(llm, rec)
            except LLMError as e:
                save(partial, rec)
                print(f"[later] {t['id']}: outputs saved, {e}; rerun to finish it.")
                continue
            save(done, rec)
            partial.unlink(missing_ok=True)
            m = {k: rec["outputs"][k]["metrics"] for k in SYSTEMS}
            print(f"[done] {t['id']} {time.perf_counter() - t0:.0f}s  " + "  ".join(
                f"{k}: backed {_pct(m[k]['source_backed'])} q={m[k]['quality']}" for k in m))
    if load_records(run_dir):
        s = write_summary(run_dir)
        print(summary_table(s))
        if args.readme:
            update_readme(run_dir)
            print("README table updated.")


if __name__ == "__main__":
    main()
