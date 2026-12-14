"""Prompt templates for every agent (kept together so they are easy to tune)."""

from __future__ import annotations

import json

FORMAT_RULES = {
    "blog": (
        "a blog post in Markdown, 600-900 words: a '# Title', a short intro, "
        "2-5 '## ' sections, and a brief conclusion."
    ),
    "linkedin": (
        "a LinkedIn post of 900-1,200 characters (hard limit 1,300): a one-line hook, "
        "short paragraphs of 1-2 sentences, no Markdown headings, at most 3 hashtags at the end."
    ),
    "x_thread": (
        "an X (Twitter) thread of 5-8 posts. Separate posts with a line containing only '---'. "
        "Each post must be under 250 characters including citations. The first post is a hook. "
        "No numbering (it is added later)."
    ),
}


SECTIONS = {"blog": "3-5", "linkedin": "2-3", "x_thread": "3-5"}


def planner(topic: str, audience: str, fmt: str, tone: str) -> list[dict]:
    schema = {
        "title": "string",
        "hook": "one-sentence opening hook (a question or framing, no numbers or claims)",
        "sections": [
            {"heading": "section 1", "key_points": ["point", "point"]},
            {"heading": "section 2", "key_points": ["point", "point"]},
            {"heading": "...", "key_points": ["..."]},
        ],
        "search_queries": ["3-5 specific web search queries that will find facts and data"],
    }
    return [
        {
            "role": "system",
            "content": "You are a content strategist. You plan well-structured, factual content. "
            "Reply with a single JSON object only.",
        },
        {
            "role": "user",
            "content": f"Plan {FORMAT_RULES[fmt]}\n\nTopic: {topic}\nAudience: {audience}\n"
            f"Tone: {tone}\n\nUse {SECTIONS[fmt]} sections, each with 2-4 key points. The hook "
            f"must not contain numbers or factual claims (research has not happened yet). Search "
            f"queries should target concrete facts, numbers and recent developments.\n\n"
            f"JSON shape:\n{json.dumps(schema, indent=1)}",
        },
    ]


def researcher(topic: str, outline: dict, snippets: list[dict]) -> list[dict]:
    blocks = "\n\n".join(f"[{s['id']}] ({s['title']})\n{s['text']}" for s in snippets)
    points = "; ".join(p for sec in outline["sections"] for p in sec.get("key_points", []))
    return [
        {
            "role": "system",
            "content": "You are a meticulous research assistant. You only extract facts that are "
            "explicitly stated in the given sources. Reply with a single JSON object only.",
        },
        {
            "role": "user",
            "content": f"Topic: {topic}\nKey points to support: {points}\n\nSources:\n{blocks}\n\n"
            f"Pick 8-14 useful, specific facts (numbers, dates, findings, definitions) from "
            f"these {len(snippets)} sources that help write about the topic; most sources "
            "contain at least one. Each fact must be one short sentence fully supported by the "
            "source it cites; do not combine sources or add outside knowledge.\n"
            'JSON shape: {"facts": [{"source_id": 3, "fact": "..."}]}',
        },
    ]


def _facts_block(facts: list[dict]) -> str:
    return "\n".join(f"[{f['id']}] {f['fact']}" for f in facts) or "(no facts available)"


def writer(state: dict) -> list[dict]:
    o = state.get("outline") or {"title": state["topic"], "hook": "", "sections": []}
    outline_txt = "\n".join(
        f"- {s['heading']}: " + "; ".join(s.get("key_points", [])) for s in o["sections"]
    )
    grounded = bool(state.get("facts"))
    cite_rules = (
        "Two kinds of sentences are allowed:\n"
        "1. Specific claims - numbers, statistics, dates, named people, organisations, studies "
        "or products, research findings, events. These must come ONLY from the numbered facts "
        "below: end the sentence with the fact's number in square brackets, e.g. [2] or "
        "[1][4], and say no more than that fact says. Use as many of the facts as fit.\n"
        "2. General explanation - textbook-level background on how or why something works, "
        "definitions, context, opinions, advice and transitions, with no specific numbers, "
        "dates or names. These need no citation; use them to explain each key point properly.\n"
        "Never add a specific detail from your own knowledge. Meet the length target in full: "
        "a short piece is a failure, so explain the key points in depth."
        if grounded
        else "No verified facts are available. Keep every claim general: no specific numbers, "
        "dates, names, studies or citations."
        if "snippets" in state  # research ran but found nothing usable
        else "Write from general knowledge; be accurate and avoid made-up statistics."
    )
    msg = (
        f"Write {FORMAT_RULES[state['format']]}\n\nTopic: {state['topic']}\n"
        f"Audience: {state['audience']}\nTone: {state['tone']}\n"
        f"Title: {o['title']}\nHook idea (no claims): {o.get('hook', '')}\n"
        f"Outline:\n{outline_txt}\n\n"
        f"{cite_rules}\n"
    )
    if grounded:
        msg += f"\nFacts:\n{_facts_block(state['facts'])}\n"
    fb = state.get("feedback")
    if fb and state.get("draft"):
        claims = "\n".join(f"- {c}" for c in fb.get("unsupported_claims") or []) or "- none"
        issues = "\n".join(f"- {c}" for c in fb.get("issues") or []) or "- none"
        msg += (
            f"\nRevise the previous draft below with minimal edits. Keep every sentence that was "
            f"not flagged. For each unsupported claim, in this order of preference: cite a fact "
            f"that supports it (changing the wording to match the fact), or rewrite it as a "
            f"general explanation without the unsupported specific detail; delete it only if "
            f"neither works. Do not introduce new specific claims, and keep the full length "
            f"target: if the draft is short, expand the general explanation.\n"
            f"Unsupported claims:\n{claims}\nOther issues:\n{issues}\n"
            f"\nPrevious draft:\n<<<\n{state['draft']}\n>>>\n"
        )
    msg += "\nReturn only the content itself, no preamble."
    return [
        {"role": "system", "content": "You are an expert writer who writes clear, accurate, "
         "engaging content and cites sources precisely."},
        {"role": "user", "content": msg},
    ]


def critic(state: dict, auto_issues: list[str]) -> list[dict]:
    facts = state.get("facts") or []
    evidence = "\n\n".join(
        f"[{f['id']}] fact: {f['fact']}\n    source text: {f['snippet']}" for f in facts
    )
    grounded = (
        "Check each sentence of the draft:\n"
        "- A sentence with citations [n] is SUPPORTED if the cited fact or its source text "
        "states the same thing; paraphrase, hedging ('can', 'aims to') and harmless framing are "
        "fine. It is UNSUPPORTED only if it adds a specific detail (number, date, name, "
        "technical property, causal claim) that the cited evidence does not state.\n"
        "- A sentence without citations is UNSUPPORTED only if it states a specific detail a "
        "reader would want a source for: a number, statistic, date, named person, organisation, "
        "study or product, a research finding, or a disputed claim. General textbook-level "
        "explanation of how or why something works, definitions, background, opinions, "
        "questions, transitions and advice are fine without citations - do not list them.\n"
        "Put ONLY unsupported sentences in unsupported_claims, quoting the sentence exactly, "
        "followed by ' -- ' and a short reason. Never list supported sentences."
        if facts
        else "List any specific statistics or claims that look invented or dubious in "
        "unsupported_claims (quote the sentence)."
    )
    extra = f"\nAutomatic checks already found: {auto_issues}" if auto_issues else ""
    return [
        {
            "role": "system",
            "content": "You are a strict fact-checker and editor. Reply with a single JSON "
            "object only.",
        },
        {
            "role": "user",
            "content": f"Format: {FORMAT_RULES[state['format']]}\nAudience: {state['audience']}\n"
            f"Tone: {state['tone']}\n\nDraft:\n<<<\n{state['draft']}\n>>>\n\n"
            + (f"Evidence:\n{evidence}\n\n" if facts else "")
            + f"{grounded}\nThen review quality: structure, clarity, audience fit, tone, "
            f"format rules. Put only problems that need a fix in issues (max 4, concrete and "
            f"actionable; no praise).{extra}\n"
            "score: 1-10 overall. pass: true only if there are no unsupported claims and "
            "score >= 7.\n"
            'JSON shape: {"unsupported_claims": [], "issues": [], "score": 8, "pass": true}',
        },
    ]


def condense(text: str, limit: int) -> list[dict]:
    return [
        {"role": "system", "content": "You are a precise social-media editor."},
        {
            "role": "user",
            "content": f"Shorten this LinkedIn post to at most {limit} characters. Keep the hook, "
            f"the key message and the [n] citations on the sentences you keep. No Markdown "
            f"headings. Return only the post.\n\n{text}",
        },
    ]


FORMAT_NAMES = {"blog": "blog post", "linkedin": "LinkedIn post", "x_thread": "X thread"}


def repurpose(piece: dict, target: str) -> list[dict]:
    facts = piece.get("facts") or []
    rules = (
        "Use ONLY the numbered facts below for factual claims and keep their [n] citations "
        "(fact numbers, as in the source piece). Do not add facts from your own knowledge."
        if facts
        else "Keep every claim general: no specific numbers, dates, names or citations."
    )
    msg = (
        f"Repurpose this {FORMAT_NAMES[piece['format']]} into {FORMAT_RULES[target]}\n\n"
        f"Topic: {piece['topic']}\nAudience: {piece['audience']}\nTone: {piece['tone']}\n\n"
        f"{rules}\nAdapt the structure, hook and length to the new platform; do not just "
        f"truncate the original.\n"
    )
    if facts:
        msg += f"\nFacts:\n{_facts_block(facts)}\n"
    msg += (f"\nSource piece:\n<<<\n{piece['draft']}\n>>>\n"
            "\nReturn only the new content, no preamble.")
    return [
        {"role": "system", "content": "You are an expert content strategist who adapts "
         "content across platforms while keeping every claim accurate and cited."},
        {"role": "user", "content": msg},
    ]
