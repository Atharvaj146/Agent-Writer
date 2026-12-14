"""The agents: each is a LangGraph node that reads the shared state and returns updates."""

from __future__ import annotations

import time

from langgraph.types import interrupt

from . import editor as ed
from . import prompts
from .config import CALL_BUDGET, LINKEDIN_MAX, MAX_REVISIONS, PASS_SCORE
from .llm import ChatLLM, LLMError, LLMResult, chat_json
from .metrics import CITE, auto_issues, looks_factual
from .research import Searcher
from .state import FactPicks, Feedback, Outline, WriterState


def _trace(agent: str, results: list[LLMResult], t0: float, note: str = "") -> dict:
    return {
        "agent": agent,
        "model": ", ".join(dict.fromkeys(r.model for r in results)) or "-",
        "calls": len(results),
        "tokens": sum(r.tokens for r in results),
        "seconds": round(time.perf_counter() - t0, 2),
        "cached": bool(results) and all(r.cached for r in results),
        "note": note,
    }


def _specific(claim: str) -> bool:
    """A flagged sentence counts if it is cited or names a specific (number, name)."""
    sentence = claim.split(" -- ")[0]
    return bool(CITE.search(sentence)) or looks_factual(sentence)


class Agents:
    def __init__(self, llm: ChatLLM, searcher: Searcher):
        self.llm = llm
        self.searcher = searcher

    # 1. Planner -------------------------------------------------------------
    def planner(self, s: WriterState) -> dict:
        t0 = time.perf_counter()
        msgs = prompts.planner(s["topic"], s["audience"], s["format"], s["tone"])
        outline, res = chat_json(self.llm, "planner", msgs, Outline, max_tokens=1200)
        outline.search_queries = outline.search_queries[:5]
        note = f"{len(outline.sections)} sections, {len(outline.search_queries)} queries"
        return {
            "outline": outline.model_dump(),
            "revision_count": 0,
            "llm_calls": len(res),
            "trace": [_trace("planner", res, t0, note)],
        }

    # 2. Human checkpoint ------------------------------------------------------
    def approve_outline(self, s: WriterState) -> dict:
        if s.get("auto_approve"):
            note = s.get("approval_note") or "auto-approved"
            return {"trace": [_trace("human", [], time.perf_counter(), note)]}
        edited = interrupt({"outline": s["outline"]})  # pauses until resumed with an outline
        t0 = time.perf_counter()
        outline = Outline.model_validate(edited or s["outline"]).model_dump()
        note = "approved" if outline == s["outline"] else "edited & approved"
        return {"outline": outline, "trace": [_trace("human", [], t0, note)]}

    # 3. Researcher --------------------------------------------------------------
    def researcher(self, s: WriterState) -> dict:
        t0 = time.perf_counter()
        snippets = self.searcher.search(s["outline"]["search_queries"], s["topic"])
        if not snippets:
            return {"snippets": [], "facts": [],
                    "trace": [_trace("researcher", [], t0, "search returned nothing")]}
        msgs = prompts.researcher(s["topic"], s["outline"], snippets)
        try:
            picks, res = chat_json(self.llm, "researcher", msgs, FactPicks, max_tokens=1500)
        except LLMError as e:  # write without facts rather than fail the run
            return {"snippets": snippets, "facts": [], "llm_calls": e.calls,
                    "trace": [_trace("researcher", [], t0, f"no facts: {str(e)[:80]}")]}
        by_id = {sn["id"]: sn for sn in snippets}
        facts = []
        for p in picks.facts:
            sn = by_id.get(p.source_id)
            if sn and p.fact.strip():  # drop facts citing a source we never gave it
                facts.append({"id": len(facts) + 1, "fact": p.fact.strip(),
                              "source_url": sn["url"], "title": sn["title"],
                              "snippet": sn["text"]})
        urls = len({sn["url"] for sn in snippets})
        return {
            "snippets": snippets,
            "facts": facts,
            "llm_calls": len(res),
            "trace": [_trace("researcher", res, t0,
                             f"{len(snippets)} snippets from {urls} pages -> {len(facts)} facts")],
        }

    # 4. Writer ------------------------------------------------------------------
    def writer(self, s: WriterState) -> dict:
        t0 = time.perf_counter()
        revising = bool(s.get("draft") and s.get("feedback"))
        try:
            res = self.llm.chat("writer", prompts.writer(s), max_tokens=3000, temperature=0.5)
        except LLMError as e:
            if not revising:
                raise  # nothing to show without a first draft
            # keep the last draft and its feedback; go straight to the editor
            return {"writer_failed": True, "llm_calls": e.calls,
                    "trace": [_trace("writer", [], t0, f"revision skipped: {str(e)[:80]}")]}
        rev = s.get("revision_count", 0) + (1 if revising else 0)
        return {
            "draft": ed.normalize_citations(res.text),
            "revision_count": rev,
            "writer_failed": False,
            "llm_calls": 1,
            "trace": [_trace("writer", [res], t0, f"revision {rev}" if revising else "draft")],
        }

    # 5. Fact-checker / critic ------------------------------------------------------
    def critic(self, s: WriterState) -> dict:
        t0 = time.perf_counter()
        facts = s.get("facts") or []
        auto = auto_issues(s["draft"], len(facts), s["format"]) if facts else []
        try:
            fb, res = chat_json(self.llm, "critic", prompts.critic(s, auto), Feedback,
                                max_tokens=1200, temperature=0)
        except LLMError as e:  # don't lose the draft because the checker is rate-limited
            feedback = {"unsupported_claims": [], "score": None, "pass": False,
                        "unavailable": True,
                        "issues": auto + ["Fact-check unavailable (free model limit reached); "
                                          "verify the cited claims against the sources."]}
            return {"feedback": feedback, "llm_calls": e.calls,
                    "trace": [_trace("critic", [], t0, f"unavailable: {str(e)[:80]}")]}
        issues = list(dict.fromkeys(auto + fb.issues))
        flagged = list(dict.fromkeys(fb.unsupported_claims))
        if facts:  # uncited general explanation is allowed: only specifics need a source
            fb.unsupported_claims = [c for c in flagged if _specific(c)]
        else:
            fb.unsupported_claims = flagged
        ignored = len(flagged) - len(fb.unsupported_claims)
        # The gate is ours, not the model's: no unsupported claims and a good enough score.
        passed = not fb.unsupported_claims and fb.score >= PASS_SCORE and not auto
        feedback = {"unsupported_claims": fb.unsupported_claims, "issues": issues,
                    "score": fb.score, "pass": passed}
        note = (f"score {fb.score}, {len(fb.unsupported_claims)} unsupported, "
                f"{'pass' if passed else 'revise'}"
                + (f" ({ignored} general sentence(s) not counted)" if ignored else ""))
        return {"feedback": feedback, "llm_calls": len(res),
                "trace": [_trace("critic", res, t0, note)]}

    # 6. Loop decision -------------------------------------------------------------
    @staticmethod
    def route_after_writer(s: WriterState) -> str:
        return "editor" if s.get("writer_failed") else "critic"

    @staticmethod
    def route_after_critic(s: WriterState) -> str:
        fb = s["feedback"]
        if fb["pass"] or fb.get("unavailable") or s.get("revision_count", 0) >= MAX_REVISIONS:
            return "editor"
        if s.get("llm_calls", 0) + 2 > CALL_BUDGET:  # a revision costs writer + critic
            return "editor"
        return "writer"

    # 7. Editor ---------------------------------------------------------------------
    def editor(self, s: WriterState) -> dict:
        t0 = time.perf_counter()
        fmt, results, notes = s["format"], [], []
        draft, fb = s["draft"], s.get("feedback") or {}
        if fb and not fb.get("pass"):  # out of revisions: strip what is still unsupported
            draft, removed = ed.drop_uncited_claims(draft, fb.get("unsupported_claims", []))
            if removed:
                notes.append(f"removed {removed} uncited flagged sentence(s)")
        text, sources = ed.renumber_citations(draft, s.get("facts") or [])
        if fmt == "blog":
            text = ed.format_blog(text, (s.get("outline") or {}).get("title", s["topic"]))
        elif fmt == "linkedin":
            text = ed.format_linkedin(text)
            if len(text) > LINKEDIN_MAX and s.get("llm_calls", 0) < CALL_BUDGET:
                res = self.llm.chat("editor", prompts.condense(text, LINKEDIN_MAX - 100),
                                    max_tokens=800, temperature=0.2)
                results.append(res)
                text = ed.format_linkedin(res.text)
                notes.append("condensed")
            if len(text) > LINKEDIN_MAX:
                text = ed.truncate_paragraphs(text)
                notes.append("trimmed")
        else:
            posts = ed.split_thread(text)
            text = "\n\n".join(posts)
            notes.append(f"{len(posts)} posts")
        notes.append(f"{len(text)} chars, {len(sources)} sources")
        return {"final_text": text, "sources": sources, "llm_calls": len(results),
                "trace": [_trace("editor", results, t0, ", ".join(notes))]}
