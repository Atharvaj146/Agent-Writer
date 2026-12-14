"""FastAPI backend for the web app (deployed as one Vercel Python function).

  GET  /api/health            providers configured, limits
  POST /api/plan              topic -> outline (planner only; the browser is the checkpoint)
  POST /api/write             approved outline -> Server-Sent Events (active/step per agent)
  POST /api/repurpose         finished piece -> another format from the same facts
  POST /api/publish/devto     blog post -> dev.to draft (visitor's own dev.to key)
  GET  /api/examples[/{id}]   saved runs (no quota used)

Visitors may send their own Groq key in `X-Groq-Key`; it is used for that request only and
never stored or logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import CALL_BUDGET, MAX_REVISIONS, PROVIDERS
from .editor import export_markdown
from .evidence import build_evidence
from .graph import build_graph, initial_state
from .llm import ChatLLM, LLMError, RouterLLM, _default_client_factory
from .publish import DEVTO_KEY, PublishError, devto_draft
from .repurpose import repurpose
from .research import Searcher, WebSearcher
from .state import Outline

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"  # Vite build output
EXAMPLES = ROOT / "examples"
RUN_DEADLINE_S = 240  # stay well inside Vercel Hobby's 300 s function limit

log = logging.getLogger("agentwriter")
logging.basicConfig(level=logging.INFO, format="%(message)s")

Format = Literal["blog", "linkedin", "x_thread"]
GROQ_KEY = re.compile(r"^[A-Za-z0-9_\-]{20,200}$")


# --------------------------------------------------------------------------- schemas
class PlanRequest(BaseModel):
    topic: str = Field(min_length=5, max_length=300)
    audience: str = Field(default="general readers", max_length=120)
    format: Format = "blog"
    tone: str = Field(default="informative", max_length=40)


class WriteRequest(PlanRequest):
    outline: Outline
    edited: bool = False


class FactIn(BaseModel):
    id: int
    fact: str = Field(max_length=1000)
    source_url: str = Field(max_length=2000)
    title: str = Field(default="", max_length=500)
    snippet: str = Field(default="", max_length=3000)


class PieceIn(BaseModel):
    topic: str = Field(max_length=300)
    audience: str = Field(max_length=120)
    tone: str = Field(max_length=40)
    format: Format
    draft: str = Field(min_length=20, max_length=20000)
    facts: list[FactIn] = Field(default_factory=list, max_length=20)
    outline: dict | None = None


class RepurposeRequest(BaseModel):
    piece: PieceIn
    target: Format


class SourceIn(BaseModel):
    n: int
    url: str = Field(max_length=2000)
    title: str = Field(default="", max_length=500)


class DevtoRequest(BaseModel):
    title: str = Field(default="", max_length=300)
    text: str = Field(min_length=1, max_length=100_000)
    sources: list[SourceIn] = Field(default_factory=list, max_length=40)


# --------------------------------------------------------------------------- helpers
class RateLimiter:
    """Sliding-window limit per client IP (per instance: good enough for a free demo)."""

    def __init__(self, limit: int, window_s: int = 3600):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> float | None:
        """Record a hit; return seconds to wait if over the limit, else None."""
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return round(self.window - (now - q[0]), 1)
            q.append(now)
            return None


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def user_groq_key(request: Request) -> str | None:
    key = (request.headers.get("x-groq-key") or "").strip()
    return key if GROQ_KEY.match(key) else None


def make_llm(groq_key: str | None, deadline_s: float | None = None) -> RouterLLM:
    def factory(provider: str):
        if provider == "groq" and groq_key:
            from openai import OpenAI

            return OpenAI(base_url=PROVIDERS["groq"][0], api_key=groq_key, timeout=90,
                          max_retries=0)
        return _default_client_factory(provider)

    return RouterLLM(client_factory=factory, deadline_s=deadline_s)


def result_payload(s: dict) -> dict:
    keys = ("topic", "audience", "format", "tone", "outline", "facts", "draft", "final_text",
            "sources", "feedback", "revision_count", "llm_calls", "trace")
    out = {k: s.get(k) for k in keys}
    out["evidence"] = build_evidence(s.get("final_text", ""), s.get("sources") or [],
                                     s.get("facts") or [], s.get("feedback"))
    out["markdown"] = export_markdown(s.get("final_text", ""), s.get("sources") or [],
                                      s["format"])
    return out


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def error_body(code: str, message: str, status: int, **extra) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, **extra}}, status)


QUOTA_MSG = ("The free AI models are busy or out of today's quota. Try again in a minute, add "
             "your own free Groq key in Settings, or open an example.")


# --------------------------------------------------------------------------- app
def create_app(
    llm_factory: Callable[[str | None, float | None], ChatLLM] = make_llm,
    searcher_factory: Callable[[], Searcher] = WebSearcher,
    limits: tuple[int, int, int] = (20, 8, 20),  # plan, write, repurpose per IP per hour
) -> FastAPI:
    app = FastAPI(title="AgentWriter API", version=__version__, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    # (shared-key limiter, own-key limiter): own keys get 5x headroom, the shared quota is
    # the scarce part
    limiters = {name: (RateLimiter(n), RateLimiter(n * 5))
                for name, n in zip(("plan", "write", "repurpose"), limits, strict=True)}

    def limited(name: str, request: Request, own_key: bool) -> JSONResponse | None:
        wait = limiters[name][own_key].check(client_ip(request))
        if wait is None:
            return None
        return error_body("rate_limited", "Too many runs from your network. Please wait a bit, "
                          "or use your own free Groq key in Settings.", 429, retry_after=wait)

    def has_shared_key() -> bool:
        return any(os.environ.get(env) for _, env in PROVIDERS.values())

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["x-request-id"] = rid
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["referrer-policy"] = "strict-origin-when-cross-origin"
        if request.url.path.startswith("/api/"):
            log.info(json.dumps({"rid": rid, "method": request.method,
                                 "path": request.url.path, "status": response.status_code,
                                 "ms": round((time.perf_counter() - t0) * 1000)}))
        return response

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "version": __version__,
            "providers": {p: bool(os.environ.get(env)) for p, (_, env) in PROVIDERS.items()},
            "limits": {"llm_calls_per_run": CALL_BUDGET, "max_revisions": MAX_REVISIONS,
                       "runs_per_hour": limits[1]},
        }

    @app.post("/api/plan")
    def plan(req: PlanRequest, request: Request):
        key = user_groq_key(request)
        if not key and not has_shared_key():
            return error_body("no_key", "No LLM key configured on the server.", 503)
        if resp := limited("plan", request, bool(key)):
            return resp
        graph = build_graph(llm_factory(key, 60), searcher_factory())
        cfg = {"configurable": {"thread_id": uuid.uuid4().hex}}
        try:
            graph.invoke(initial_state(req.topic, req.audience, req.format, req.tone), cfg)
        except LLMError as e:
            log.warning(json.dumps({"event": "plan_failed", "error": str(e)[:300]}))
            return error_body("quota", QUOTA_MSG, 503)
        s = graph.get_state(cfg).values
        return {"outline": s["outline"], "trace": s.get("trace", []),
                "llm_calls": s.get("llm_calls", 0)}

    @app.post("/api/write")
    def write(req: WriteRequest, request: Request):
        key = user_groq_key(request)
        if not key and not has_shared_key():
            return error_body("no_key", "No LLM key configured on the server.", 503)
        if resp := limited("write", request, bool(key)):
            return resp
        run_id = uuid.uuid4().hex[:12]
        llm, searcher = llm_factory(key, RUN_DEADLINE_S), searcher_factory()

        def events() -> Iterator[str]:
            graph = build_graph(llm, searcher)
            cfg = {"configurable": {"thread_id": run_id}}
            note = "edited & approved in browser" if req.edited else "approved in browser"
            state = initial_state(req.topic, req.audience, req.format, req.tone,
                                  auto_approve=True, outline=req.outline.model_dump(),
                                  approval_note=note)
            t0 = time.perf_counter()
            yield sse("start", {"run_id": run_id, "budget": CALL_BUDGET,
                                "max_revisions": MAX_REVISIONS})
            calls, revision = 0, 0
            try:
                # "tasks" says when a node starts (drives the live UI); "updates" carries what it
                # produced. Totals come from the deltas: get_state() lags one step mid-stream.
                for mode, chunk in graph.stream(state, cfg, stream_mode=["tasks", "updates"]):
                    if mode == "tasks":
                        if "input" in chunk and not chunk["name"].startswith("__"):
                            yield sse("active", {"node": chunk["name"]})
                        continue
                    for node, delta in chunk.items():
                        if node.startswith("__"):
                            continue
                        delta = delta or {}
                        calls += delta.get("llm_calls", 0)
                        revision = delta.get("revision_count", revision)
                        yield sse("step", {
                            "node": node,
                            "trace": delta.get("trace", []),
                            "revision": revision,
                            "llm_calls": calls,
                            "feedback": delta.get("feedback"),
                        })
                s = graph.get_state(cfg).values
                payload = result_payload(s)
                log.info(json.dumps({
                    "event": "run", "run_id": run_id, "format": req.format,
                    "calls": s.get("llm_calls"), "pass": (s.get("feedback") or {}).get("pass"),
                    "revisions": s.get("revision_count"), "own_key": bool(key),
                    "s": round(time.perf_counter() - t0, 1)}))
                yield sse("result", payload)
            except LLMError as e:
                log.warning(json.dumps({"event": "run_failed", "run_id": run_id,
                                        "error": str(e)[:300]}))
                yield sse("error", {"code": "quota", "message": QUOTA_MSG})
            except Exception:  # never leak internals to the browser
                log.exception("run %s crashed", run_id)
                yield sse("error", {"code": "internal",
                                    "message": "Something went wrong on our side. Please retry."})

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"cache-control": "no-cache", "x-accel-buffering": "no"})

    publish_limiter = RateLimiter(20)

    @app.post("/api/publish/devto")
    def publish_devto(req: DevtoRequest, request: Request):
        key = (request.headers.get("x-devto-key") or "").strip()
        if not DEVTO_KEY.match(key):
            return error_body("no_devto_key", "Add your dev.to API key first.", 400)
        if (wait := publish_limiter.check(client_ip(request))) is not None:
            return error_body("rate_limited", "Too many drafts this hour. Try again later.", 429,
                              retry_after=wait)
        try:
            return devto_draft(key, req.title, req.text, [s.model_dump() for s in req.sources])
        except PublishError as e:
            return error_body(e.code, e.message, e.status)

    @app.post("/api/repurpose")
    def repurpose_route(req: RepurposeRequest, request: Request):
        key = user_groq_key(request)
        if not key and not has_shared_key():
            return error_body("no_key", "No LLM key configured on the server.", 503)
        if req.target == req.piece.format:
            return error_body("bad_request", "Pick a different format.", 400)
        if resp := limited("repurpose", request, bool(key)):
            return resp
        try:
            out = repurpose(llm_factory(key, 90), req.piece.model_dump(), req.target)
        except LLMError:
            return error_body("quota", QUOTA_MSG, 503)
        out["markdown"] = export_markdown(out["final_text"], out["sources"], req.target)
        return out

    def load_examples() -> dict[str, dict]:
        return {p.stem: json.loads(p.read_text(encoding="utf-8"))
                for p in sorted(EXAMPLES.glob("*.json"))}

    @app.get("/api/examples")
    def examples():
        return [{"id": k, "topic": v["topic"], "format": v["format"], "audience": v["audience"],
                 "score": (v.get("feedback") or {}).get("score"),
                 "sources": len(v.get("sources") or [])}
                for k, v in load_examples().items()]

    @app.get("/api/examples/{example_id}")
    def example(example_id: str):
        data = load_examples().get(example_id)
        if not data:
            return error_body("not_found", "No such example.", 404)
        return result_payload(data)

    # ---- single-page app: serve the built frontend, fall back to index.html ----
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return error_body("not_found", "No such endpoint.", 404)
        target = (PUBLIC / path).resolve()
        if path and target.is_file() and PUBLIC.resolve() in target.parents:
            return FileResponse(target)
        index = PUBLIC / "index.html"
        if index.exists():
            return FileResponse(index, headers={"cache-control": "no-cache"})
        return error_body("not_built", "Frontend not built: run `npm run build` in web/.", 404)

    return app


app = create_app()
