"""Command-line run: python -m agentwriter "topic" --format blog [--yes]."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langgraph.types import Command

from .editor import export_markdown, sources_markdown
from .graph import build_graph, initial_state
from .llm import RouterLLM
from .research import WebSearcher


def print_trace(trace: list[dict], calls: int) -> None:
    print("\n=== Agent trace ===")
    print(f"{'agent':<11}{'model':<38}{'calls':>5}{'tokens':>8}{'sec':>7}  note")
    for t in trace:
        model = (t.get("model") or "-")[:36] + (" *" if t.get("cached") else "")
        print(f"{t['agent']:<11}{model:<38}{t.get('calls', 0):>5}{t.get('tokens', 0):>8}"
              f"{t.get('seconds', 0):>7.1f}  {t.get('note', '')}")
    total_t = sum(t.get("tokens", 0) for t in trace)
    total_s = sum(t.get("seconds", 0) for t in trace)
    print(f"{'TOTAL':<11}{'':<38}{calls:>5}{total_t:>8}{total_s:>7.1f}  (* = cache hit)")


def review_outline(outline: dict, path: Path) -> dict:
    path.write_text(json.dumps(outline, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== Proposed outline ===")
    print(f"Title: {outline['title']}\nHook: {outline.get('hook', '')}")
    for s in outline["sections"]:
        print(f"  - {s['heading']}: " + "; ".join(s.get("key_points", [])))
    print("Search queries:\n  " + "\n  ".join(outline["search_queries"]))
    print(f"\nOutline saved to {path}. Edit it if you like, then press Enter to approve")
    input("(Ctrl+C to abort) > ")
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    p = argparse.ArgumentParser(prog="agentwriter", description=__doc__)
    p.add_argument("topic")
    p.add_argument("--audience", default="general readers")
    p.add_argument("--format", choices=["blog", "linkedin", "x_thread"], default="blog")
    p.add_argument("--tone", default="informative")
    p.add_argument("--yes", action="store_true", help="auto-approve the outline")
    p.add_argument("--out", type=Path, help="save the result as Markdown")
    p.add_argument("--json", type=Path, help="save the full final state as JSON")
    args = p.parse_args(argv)

    llm = RouterLLM()
    if not llm.available():
        print("No API key: set GROQ_API_KEY and/or OPENROUTER_API_KEY (see .env.example).")
        return 2
    graph = build_graph(llm, WebSearcher())
    cfg = {"configurable": {"thread_id": str(uuid.uuid4())}}
    inp = initial_state(args.topic, args.audience, args.format, args.tone, args.yes)

    while True:
        for update in graph.stream(inp, cfg, stream_mode="updates"):
            for node, delta in update.items():
                if node == "__interrupt__":
                    continue
                for t in (delta or {}).get("trace", []):
                    print(f"[{t['agent']}] {t.get('note', '')} ({t.get('seconds', 0):.1f}s)")
        snap = graph.get_state(cfg)
        if not snap.next:
            break
        outline = review_outline(snap.values["outline"], Path("outline.json"))
        inp = Command(resume=outline)

    s = graph.get_state(cfg).values
    print("\n=== Final content ===\n")
    print(s["final_text"])
    if s.get("sources"):
        print("\nSources:\n" + sources_markdown(s["sources"]))
    fb = s.get("feedback", {})
    print(f"\nFact-check: score {fb.get('score')}, pass={fb.get('pass')}, "
          f"revisions={s.get('revision_count', 0)}")
    print_trace(s.get("trace", []), s.get("llm_calls", 0))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(export_markdown(s["final_text"], s.get("sources", []),
                                            args.format), encoding="utf-8")
        print(f"\nSaved to {args.out}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"State saved to {args.json}")
    return 0
