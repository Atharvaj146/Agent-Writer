"""AgentWriter: Streamlit UI for the multi-agent, fact-checked content writer."""

from __future__ import annotations

import html
import json
import os
import re
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command
from pydantic import ValidationError

from agentwriter.config import CALL_BUDGET, FORMATS, LINKEDIN_MAX, MAX_REVISIONS, X_MAX
from agentwriter.editor import export_markdown
from agentwriter.graph import build_graph, initial_state
from agentwriter.llm import LLMError, RouterLLM
from agentwriter.metrics import citation_coverage
from agentwriter.research import WebSearcher
from agentwriter.state import Outline

ROOT = Path(__file__).parent
MAX_RUNS = 5  # per browser session: the free LLM quota is shared by every visitor
REPO_URL = os.environ.get("AW_REPO_URL", "")

st.set_page_config(page_title="AgentWriter · fact-checked content", page_icon="✍️",
                   layout="wide", initial_sidebar_state="auto")


def load_keys() -> None:
    load_dotenv(ROOT / ".env")
    for k in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        if os.environ.get(k):
            continue
        try:
            v = st.secrets.get(k)
        except Exception:  # no secrets file locally
            v = None
        if v:
            os.environ[k] = str(v)


load_keys()

# --------------------------------------------------------------------------- constants
STEPS = [  # node, label, icon, what it does
    ("planner", "Planner", "🧭", "Outlines the piece and writes 3-5 search queries"),
    ("approve_outline", "You", "✋", "Approve or edit the outline before any research"),
    ("researcher", "Researcher", "🔎", "Searches DuckDuckGo + Wikipedia, extracts cited facts"),
    ("writer", "Writer", "✍️", "Drafts from those facts only, citing each claim [n]"),
    ("critic", "Fact-checker", "🧪", "Checks each claim against its source; scores quality"),
    ("editor", "Editor", "🪄", "Formats for the platform and builds the source list"),
]
LABEL = {n: lab for n, lab, _, _ in STEPS}
ICON = {n: ic for n, _, ic, _ in STEPS}
TRACE_NODE = {"human": "approve_outline"}
FORMAT_LABELS = {"blog": "📝 Blog post", "linkedin": "💼 LinkedIn", "x_thread": "𝕏 Thread"}
TONES = ["informative", "conversational", "professional", "enthusiastic", "witty"]
IDEAS = [
    "How CRISPR gene editing works",
    "Why small language models are winning in enterprises",
    "What the James Webb telescope has discovered",
    "Are four-day work weeks good for business?",
]

CSS = """
<style>
.block-container {padding-top: 2.2rem; max-width: 1180px;}
.aw-hero h1 {font-size: 2.5rem; line-height: 1.1; margin: 0 0 .3rem 0; letter-spacing: -0.02em;
  background: linear-gradient(90deg, #5B4BDB 0%, #9B4BDB 55%, #E0670B 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent;}
.aw-hero p {color: #5d5a75; font-size: 1.06rem; margin: 0;}
.aw-track {display: flex; flex-wrap: wrap; gap: .35rem; align-items: center; margin: .9rem 0 .4rem;}
.aw-chip {padding: .32rem .75rem; border-radius: 999px; border: 1px solid #E4E1F5;
  background: #fff; font-size: .86rem; color: #77748f; white-space: nowrap;}
.aw-chip.done {background: #ECFDF3; border-color: #A6E9C0; color: #166534;}
.aw-chip.active {background: #EEEBFF; border-color: #5B4BDB; color: #3B2DB0; font-weight: 600;
  animation: awpulse 1.4s ease-out infinite;}
.aw-arrow {color: #c3c0dc; font-size: .8rem;}
.aw-rev {margin-left: .4rem; font-size: .8rem; color: #8a5a00; background: #FFF6E0;
  border: 1px solid #F5DFA6; border-radius: 999px; padding: .2rem .6rem;}
@keyframes awpulse {0% {box-shadow: 0 0 0 0 rgba(91,75,219,.35);}
  70% {box-shadow: 0 0 0 9px rgba(91,75,219,0);} 100% {box-shadow: 0 0 0 0 rgba(91,75,219,0);}}
.aw-post {border: 1px solid #E4E1F5; border-radius: 14px; padding: 14px 16px; background: #fff;
  margin-bottom: 10px; box-shadow: 0 1px 2px rgba(30,27,51,.04);}
.aw-post .meta {display: flex; justify-content: space-between; align-items: center;
  color: #8a87a3; font-size: .8rem; margin-bottom: 8px;}
.aw-post .who {display: flex; align-items: center; gap: 8px; color: #1E1B33; font-weight: 600;
  font-size: .9rem;}
.aw-post .who small {color: #8a87a3; font-weight: 400;}
.aw-post .body {white-space: pre-wrap; font-size: .98rem; line-height: 1.55; color: #1E1B33;}
.aw-avatar {width: 34px; height: 34px; border-radius: 50%; flex: none;
  background: linear-gradient(135deg, #5B4BDB, #F59E0B);}
.aw-count.over {color: #B42318; font-weight: 600;}
.aw-cite a, sup.aw-cite a {text-decoration: none; color: #5B4BDB; font-weight: 600;}
.aw-src {font-size: .92rem; line-height: 1.45; margin: 0 0 .55rem 0;}
.aw-src .n {display: inline-block; min-width: 1.6rem; color: #5B4BDB; font-weight: 700;}
.aw-src .host {color: #8a87a3; font-size: .8rem;}
.aw-claim {font-size: .9rem; border-left: 3px solid #F5B5A6; padding: .15rem 0 .15rem .6rem;
  margin: .35rem 0; color: #5d2a1d;}
.aw-issue {font-size: .9rem; border-left: 3px solid #D9D5F3; padding: .15rem 0 .15rem .6rem;
  margin: .35rem 0; color: #3f3b5c;}
</style>
"""
st.html(CSS)

ss = st.session_state
ss.setdefault("stage", "input")  # input -> planning -> review -> running -> done
ss.setdefault("runs", 0)
ss.setdefault("log", [])


# --------------------------------------------------------------------------- helpers
def new_graph() -> None:
    ss.graph = build_graph(RouterLLM(), WebSearcher())
    ss.cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}
    ss.log = []


def reset() -> None:
    for k in ("graph", "cfg", "outline", "result", "inputs", "error", "example"):
        ss.pop(k, None)
    ss.log = []
    ss.stage = "input"


def tracker_html(done: set[str], active: str | None, revision: int = 0) -> str:
    chips = []
    for node, label, icon, _ in STEPS:
        cls = "active" if node == active else ("done" if node in done else "")
        mark = "✓ " if cls == "done" else ""
        chips.append(f'<span class="aw-chip {cls}">{mark}{icon} {label}</span>')
    rev = (f'<span class="aw-rev">↻ revision {revision}/{MAX_REVISIONS}</span>'
           if revision else "")
    return '<div class="aw-track">' + '<span class="aw-arrow">➜</span>'.join(chips) + rev + "</div>"


def log_line(t: dict) -> str:
    node = TRACE_NODE.get(t["agent"], t["agent"])
    model = t.get("model") or "-"
    model_txt = f" · `{model}`" if model != "-" else ""
    cached = " · cached" if t.get("cached") else ""
    return (f"{ICON.get(node, '•')} **{LABEL.get(node, node)}** — {t.get('note', '')}"
            f"{model_txt} · {t.get('seconds', 0):.1f}s{cached}")


def stream_graph(inp, status, tracker_ph) -> None:
    """Run the graph until it pauses or ends, showing each agent as it finishes."""
    g, cfg = ss.graph, ss.cfg
    done = {TRACE_NODE.get(t["agent"], t["agent"]) for t in g.get_state(cfg).values.get(
        "trace", [])} if g.get_state(cfg).values else set()
    for update in g.stream(inp, cfg, stream_mode="updates"):
        for node, delta in update.items():
            if node == "__interrupt__":
                continue
            done.add(node)
            for t in (delta or {}).get("trace", []):
                line = log_line(t)
                ss.log.append(line)
                status.markdown(line)
        snap = g.get_state(cfg)
        nxt = snap.next[0] if snap.next else None
        tracker_ph.html(tracker_html(done, nxt, snap.values.get("revision_count", 0)))
        if nxt and nxt != "approve_outline":
            status.update(label=f"{ICON[nxt]} {LABEL[nxt]} is working…", expanded=True)


def friendly_error(e: Exception) -> str:
    if isinstance(e, LLMError):
        return ("The free AI models are busy or out of quota right now. Please try again in a "
                "minute, or open one of the examples in the sidebar.\n\n"
                f"Details: {str(e)[:300]}")
    return f"Something went wrong: {type(e).__name__}: {str(e)[:300]}"


def cite_links(text: str, sources: list[dict]) -> str:
    urls = {s["n"]: s["url"] for s in sources}

    def repl(m: re.Match) -> str:
        n = int(m.group(1))
        if n not in urls:
            return m.group(0)
        return (f'<sup class="aw-cite"><a href="{html.escape(urls[n])}" target="_blank">'
                f"[{n}]</a></sup>")

    return re.sub(r"\[(\d+)\]", repl, text)


def host(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "content"


# --------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.markdown("### ✍️ AgentWriter")
    st.caption("A team of AI agents that plans, researches, writes, fact-checks and polishes "
               "your content — with a source for every claim.")
    st.markdown("**How it works**")
    for _, label, icon, what in STEPS:
        st.markdown(f"{icon} **{label}** — {what}")
    st.markdown(f"↻ The writer revises up to **{MAX_REVISIONS}×** until the fact-checker "
                f"passes it; at most **{CALL_BUDGET} LLM calls** per run.")
    st.divider()
    st.markdown("**Try an example** · no quota used")
    for path in sorted((ROOT / "examples").glob("*.json")):
        ex = json.loads(path.read_text(encoding="utf-8"))
        if st.button(f"{FORMAT_LABELS[ex['format']]} · {ex['topic'][:38]}…", key=path.stem,
                     width="stretch"):
            reset()
            ss.result, ss.example, ss.stage = ex, True, "done"
            ss.inputs = {k: ex[k] for k in ("topic", "audience", "format", "tone")}
            st.rerun()
    st.divider()
    left = max(MAX_RUNS - ss.runs, 0)
    st.caption(f"Runs left this session: **{left}/{MAX_RUNS}** · free-tier models "
               "(Groq + OpenRouter) · searches via DuckDuckGo & Wikipedia.")
    if REPO_URL:
        st.markdown(f"[Source code on GitHub]({REPO_URL})")

# --------------------------------------------------------------------------- header
st.html('<div class="aw-hero"><h1>Research-backed content, written by a team of agents</h1>'
        "<p>Blog posts, LinkedIn posts and X threads where every factual claim links to a "
        "real source — and a fact-checker reviews it before you see it.</p></div>")
tracker_ph = st.empty()

if not RouterLLM().available() and ss.stage in ("input", "planning", "running"):
    st.warning("No API key configured. Add GROQ_API_KEY and/or OPENROUTER_API_KEY to "
               "`.env` (local) or the app's Secrets (Streamlit Cloud). Examples still work.")

if err := ss.pop("error", None):
    st.error(err)
body = st.empty()  # every stage renders into this one slot, replacing the previous stage

# --------------------------------------------------------------------------- stage: input
def stage_input() -> None:
    tracker_ph.html(tracker_html(set(), None))

    def use_idea() -> None:
        if ss.get("idea"):
            ss.topic = ss.idea

    with st.container(border=True):
        st.text_area("What should we write about?", key="topic", height=80,
                     placeholder="e.g. How CRISPR gene editing works and where it is used today",
                     max_chars=300)
        st.pills("Need an idea?", IDEAS, key="idea", on_change=use_idea,
                 label_visibility="collapsed")
        fmt = st.segmented_control("Format", list(FORMATS), default="blog", required=True,
                                   format_func=FORMAT_LABELS.get)
        c1, c2 = st.columns([2, 1])
        audience = c1.text_input("Audience", "curious non-experts", max_chars=120)
        tone = c2.selectbox("Tone", TONES)
        out_of_runs = ss.runs >= MAX_RUNS
        go = st.button("Plan my content →", type="primary", disabled=out_of_runs)
        if out_of_runs:
            st.caption("You've used this session's free runs — the examples still work.")
    if go:
        if len((ss.get("topic") or "").strip()) < 5:
            st.error("Please describe the topic in a few words.")
        else:
            ss.inputs = {"topic": ss.topic.strip(), "audience": audience, "format": fmt,
                         "tone": tone}
            ss.stage = "planning"
            st.rerun()

# --------------------------------------------------------------------------- stage: planning
def stage_planning() -> None:
    new_graph()
    ss.runs += 1
    i = ss.inputs
    tracker_ph.html(tracker_html(set(), "planner"))
    with st.status("🧭 Planner is outlining your piece…", expanded=True) as status:
        try:
            stream_graph(initial_state(i["topic"], i["audience"], i["format"], i["tone"]),
                         status, tracker_ph)
            ss.outline = ss.graph.get_state(ss.cfg).values["outline"]
            ss.stage = "review"
        except Exception as e:  # show the error on the input screen
            ss.error, ss.stage = friendly_error(e), "input"
    st.rerun()

# --------------------------------------------------------------------------- stage: review
def stage_review() -> None:
    tracker_ph.html(tracker_html({"planner"}, "approve_outline"))
    o = ss.outline
    st.markdown("#### ✋ Your turn: review the plan")
    st.caption("The agents are paused. Edit anything you like — the researcher will run your "
               "search queries, and the writer will follow your sections.")
    with st.container(border=True):
        title = st.text_input("Title", o["title"])
        hook = st.text_input("Hook", o.get("hook", ""))
        c1, c2 = st.columns([3, 2], gap="medium")
        with c1:
            df = pd.DataFrame([{"Section": s["heading"],
                                "Key points (separate with ;)": "; ".join(s["key_points"])}
                               for s in o["sections"]])
            edited = st.data_editor(df, num_rows="dynamic", hide_index=True, width="stretch",
                                    key="sections_editor")
        with c2:
            queries = st.text_area("Search queries (one per line, max 5)",
                                   "\n".join(o["search_queries"]), height=210)
    b1, b2, _ = st.columns([1.3, 1, 3])
    approve = b1.button("✅ Approve & write", type="primary", width="stretch")
    if b2.button("↺ Start over", width="stretch"):
        reset()
        st.rerun()
    if approve:
        sections = [
            {"heading": str(r["Section"]).strip(),
             "key_points": [p.strip() for p in str(r["Key points (separate with ;)"] or "")
                            .split(";") if p.strip()]}
            for _, r in edited.iterrows() if str(r["Section"] or "").strip()
        ]
        qs = [q.strip() for q in queries.splitlines() if q.strip()][:5]
        try:
            ss.outline = Outline(title=title.strip() or o["title"], hook=hook.strip(),
                                 sections=sections, search_queries=qs).model_dump()
            ss.stage = "running"
            st.rerun()
        except ValidationError:
            st.error("The plan needs at least 2 sections and 1 search query.")

# --------------------------------------------------------------------------- stage: running
def stage_running() -> None:
    tracker_ph.html(tracker_html({"planner", "approve_outline"}, "researcher"))
    with st.status("🔎 Researcher is searching the web…", expanded=True) as status:
        for line in ss.log:
            status.markdown(line)
        try:
            stream_graph(Command(resume=ss.outline), status, tracker_ph)
            ss.result = ss.graph.get_state(ss.cfg).values
            ss.stage = "done"
            status.update(label="Done", state="complete")
        except Exception as e:
            ss.error, ss.stage = friendly_error(e), "input"
    st.rerun()

# --------------------------------------------------------------------------- stage: done
def stage_done() -> None:
    s, i = ss.result, ss.inputs
    tracker_ph.html(tracker_html({n for n, *_ in STEPS}, None, 0))
    fb = s.get("feedback") or {}
    sources = s.get("sources") or []
    text = s.get("final_text", "")
    trace = s.get("trace") or []

    head_l, head_r = st.columns([3, 1.2], vertical_alignment="center")
    with head_l:
        st.markdown(f"#### {FORMAT_LABELS[i['format']]} · {i['topic']}")
        badges = st.container(horizontal=True)
        with badges:
            if fb.get("pass"):
                st.badge(f"Fact-check passed · {fb.get('score')}/10", icon="✅", color="green")
            elif fb.get("unavailable"):
                st.badge("Fact-check unavailable · verify sources", icon="⚠️", color="gray")
            else:
                st.badge(f"Fact-check: {fb.get('score', '?')}/10 · review flagged items",
                         icon="⚠️", color="orange")
            st.badge(f"{s.get('revision_count', 0)} revision(s)", color="violet")
            st.badge(f"{len(sources)} sources", icon="🔗", color="blue")
            if ss.get("example"):
                st.badge("Example · replayed from cache", color="gray")
    with head_r:
        st.download_button("⬇ Download .md", export_markdown(text, sources, i["format"]),
                           file_name=f"{slug(i['topic'])}.md", mime="text/markdown",
                           type="primary", width="stretch")
        if st.button("✍️ Write something new", width="stretch"):
            reset()
            st.rerun()

    cov = citation_coverage(text)
    secs = sum(t.get("seconds", 0) for t in trace)
    m = st.columns(5)
    m[0].metric("Cited claims", f"{cov['coverage']:.0%}", border=True,
                help="Share of factual-looking sentences that carry a [n] source (heuristic).")
    m[1].metric("Sources", len(sources), border=True)
    m[2].metric("Quality score", f"{fb.get('score') or '–'}/10", border=True,
                help="From the fact-checker agent (a different model from the writer).")
    m[3].metric("LLM calls", f"{s.get('llm_calls', 0)} / {CALL_BUDGET}", border=True)
    all_cached = all(t.get("cached") for t in trace if t.get("calls"))
    m[4].metric("Time", "cached" if ss.get("example") or all_cached else f"{secs:.0f}s",
                border=True)

    left, right = st.columns([2.1, 1], gap="large")
    with left:
        t_prev, t_md = st.tabs(["Preview", "Copy text"])
        with t_prev:
            if i["format"] == "blog":
                with st.container(border=True):
                    st.markdown(cite_links(text, sources), unsafe_allow_html=True)
            elif i["format"] == "linkedin":
                n = len(text)
                over = " over" if n > LINKEDIN_MAX else ""
                body = cite_links(html.escape(text), sources)
                st.html(f'<div class="aw-post"><div class="meta"><div class="who">'
                        f'<span class="aw-avatar"></span><div>You<br><small>now · 🌐</small>'
                        f'</div></div><span class="aw-count{over}">{n:,} / {LINKEDIN_MAX:,}'
                        f'</span></div><div class="body">{body}</div></div>')
            else:
                for post in [p for p in text.split("\n\n") if p.strip()]:
                    n = len(post)
                    over = " over" if n > X_MAX else ""
                    body = cite_links(html.escape(post), sources)
                    st.html(f'<div class="aw-post"><div class="meta"><div class="who">'
                            f'<span class="aw-avatar"></span>You <small>@you</small></div>'
                            f'<span class="aw-count{over}">{n} / {X_MAX}</span></div>'
                            f'<div class="body">{body}</div></div>')
        with t_md:
            st.caption("Use the copy icon (top-right of the box). Sources are included below "
                       "the text.")
            st.code(export_markdown(text, sources, i["format"]), language="markdown",
                    wrap_lines=True)
    with right:
        with st.container(border=True):
            st.markdown("**🔗 Sources**")
            if not sources:
                st.caption("No sources were used.")
            for src in sources:
                st.html(f'<div class="aw-src"><span class="n">[{src["n"]}]</span>'
                        f'<a href="{html.escape(src["url"])}" target="_blank">'
                        f'{html.escape(src["title"][:90])}</a><br>'
                        f'<span class="host">{html.escape(host(src["url"]))}</span></div>')
        with st.container(border=True):
            st.markdown("**🧪 Fact-checker's last review**")
            if not fb.get("pass") and not fb.get("unavailable"):
                st.caption("Flagged on the final check (uncited ones were removed by the "
                           "editor; cited ones are left for you to verify):")
            claims, issues = fb.get("unsupported_claims") or [], fb.get("issues") or []
            if fb.get("pass"):
                st.caption("Every cited claim matched its source.")
            for c in claims:
                st.html(f'<div class="aw-claim">{html.escape(c[:300])}</div>')
            for c in issues:
                st.html(f'<div class="aw-issue">{html.escape(c[:300])}</div>')

    with st.expander("🛠 Agent trace — what each agent did"):
        rows = [{"agent": LABEL.get(TRACE_NODE.get(t["agent"], t["agent"]), t["agent"]),
                 "model": t.get("model", "-"), "calls": t.get("calls", 0),
                 "tokens": t.get("tokens", 0), "seconds": t.get("seconds", 0.0),
                 "cached": t.get("cached", False), "what happened": t.get("note", "")}
                for t in trace]
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(f"Total: {s.get('llm_calls', 0)} LLM calls · "
                   f"{sum(r['tokens'] for r in rows):,} tokens · {secs:.1f}s")
    with st.expander("📚 Outline and researched facts"):
        o = s.get("outline") or {}
        if o:
            st.markdown(f"**{o.get('title', '')}** — " + " · ".join(
                sec["heading"] for sec in o.get("sections", [])))
            st.caption("Search queries: " + " · ".join(o.get("search_queries", [])))
        for f in s.get("facts") or []:
            st.markdown(f"- {f['fact']} — [{host(f['source_url'])}]({f['source_url']})")


# --------------------------------------------------------------------------- render
STAGES = {"input": stage_input, "planning": stage_planning, "review": stage_review,
          "running": stage_running, "done": stage_done}
with body.container():
    STAGES[ss.stage]()
