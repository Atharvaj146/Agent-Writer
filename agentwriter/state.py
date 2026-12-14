"""Shared graph state and the structured outputs the agents produce."""

from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

Format = Literal["blog", "linkedin", "x_thread"]


# ---- structured LLM outputs (validated with Pydantic) ----
class Section(BaseModel):
    heading: str
    key_points: list[str] = Field(default_factory=list)


class Outline(BaseModel):
    title: str
    hook: str = ""
    sections: list[Section] = Field(min_length=2, max_length=6)
    search_queries: list[str] = Field(min_length=1, max_length=6)


class PickedFact(BaseModel):
    source_id: int
    fact: str


class FactPicks(BaseModel):
    facts: list[PickedFact] = Field(min_length=3, max_length=15)


class Feedback(BaseModel):
    unsupported_claims: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    score: int = Field(ge=1, le=10)
    passed: bool = Field(alias="pass")

    model_config = {"populate_by_name": True}


# ---- graph state (plain dicts so checkpoints serialize cleanly) ----
class TraceEntry(TypedDict, total=False):
    agent: str
    model: str
    calls: int
    tokens: int
    seconds: float
    cached: bool
    note: str


class WriterState(TypedDict, total=False):
    # inputs
    topic: str
    audience: str
    format: Format
    tone: str
    auto_approve: bool
    approval_note: str  # set when the outline was approved outside the graph (web UI)
    # agent outputs
    outline: dict
    snippets: list[dict]  # {id, url, title, text}
    facts: list[dict]  # {id, fact, source_url, title, snippet}
    draft: str
    feedback: dict
    revision_count: int
    writer_failed: bool
    final_text: str
    sources: list[dict]  # {n, url, title}
    # bookkeeping (reducers accumulate across nodes)
    llm_calls: Annotated[int, operator.add]
    trace: Annotated[list[TraceEntry], operator.add]
