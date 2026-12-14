"""Wire the agents into a LangGraph StateGraph.

full (pipeline C):  planner -> approve_outline (interrupt) -> researcher -> writer
                    -> critic -> (writer | editor) -> END
critic (pipeline B): writer -> critic -> (writer | editor) -> END   (no plan, no research)
"""

from __future__ import annotations

from typing import Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from .agents import Agents
from .llm import ChatLLM
from .research import Searcher
from .state import WriterState

Mode = Literal["full", "critic"]


def build_graph(llm: ChatLLM, searcher: Searcher, mode: Mode = "full", checkpointer=None):
    a = Agents(llm, searcher)
    g = StateGraph(WriterState)
    g.add_node("writer", a.writer)
    g.add_node("critic", a.critic)
    g.add_node("editor", a.editor)
    if mode == "full":
        g.add_node("planner", a.planner)
        g.add_node("approve_outline", a.approve_outline)
        g.add_node("researcher", a.researcher)
        # a web request that already carries an approved outline skips the planner
        g.add_conditional_edges(
            START, lambda s: "approve_outline" if s.get("outline") else "planner",
            ["planner", "approve_outline"])
        g.add_edge("planner", "approve_outline")
        g.add_edge("approve_outline", "researcher")
        g.add_edge("researcher", "writer")
    else:
        g.add_edge(START, "writer")
    g.add_conditional_edges("writer", a.route_after_writer, ["critic", "editor"])
    g.add_conditional_edges("critic", a.route_after_critic, ["writer", "editor"])
    g.add_edge("editor", END)
    return g.compile(checkpointer=checkpointer or InMemorySaver())


def initial_state(topic: str, audience: str, fmt: str, tone: str = "informative",
                  auto_approve: bool = False, outline: dict | None = None,
                  approval_note: str = "") -> WriterState:
    state: WriterState = {
        "topic": topic.strip(),
        "audience": audience.strip() or "general readers",
        "format": fmt,  # type: ignore[typeddict-item]
        "tone": tone.strip() or "informative",
        "auto_approve": auto_approve,
        "revision_count": 0,
        "llm_calls": 0,
        "trace": [],
    }
    if outline:
        state["outline"] = outline
        state["approval_note"] = approval_note
    return state
