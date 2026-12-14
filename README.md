# AgentWriter

A team of AI agents (LangGraph) that **plans, researches, writes, fact-checks and polishes**
blog posts, LinkedIn posts and X threads — with a source for every factual claim, and an
evidence map that shows the exact passage behind each one.

**Stack:** React 19 + Vite + Tailwind v4 + Motion (frontend) · FastAPI with Server-Sent Events
(API) · LangGraph (agents) · free-tier LLMs (Groq, OpenRouter `:free`) · DuckDuckGo + Wikipedia
(search). Deployed on Vercel: static frontend on the CDN, API as one Python function.

```
                   ┌──────────── ≤ 2 revisions ───────────┐
                   ▼                                      │
Planner → You → Researcher → Writer ─────────────→ Fact-checker → Editor ─→ Repurpose
 (LLM)  (edit   (search +     (cites                (different     (no LLM)   (any other
         plan)   1 LLM call)   every claim)          model)                     format)
```

| Agent | What it does | LLM calls |
|---|---|---|
| Planner | Outline (sections, key points) + 3–5 search queries, as validated JSON | 1 |
| You | Human-in-the-loop checkpoint: approve or edit the outline in the browser | 0 |
| Researcher | DuckDuckGo (`ddgs`) + Wikipedia API, page text via trafilatura, keeps the best passages; one call picks facts → `{fact, source_url}` | 1 |
| Writer | Drafts from those facts only, citing each claim `[n]`; revises the flagged sentences only | 1–3 |
| Fact-checker | Checks every cited claim against its source passage → `{unsupported_claims, issues, score, pass}` | 1–3 |
| Editor | Deterministic: renumbers citations, enforces LinkedIn ≤ 1,300 chars / X ≤ 280 per post, drops still-unsupported uncited sentences | 0 |
| Repurpose | Turns a finished piece into another format from the same verified facts | 1 |

At most **8 LLM calls per piece**, every call cached on disk. If a free model is rate-limited the
router waits or falls back to the next free model; if the fact-checker is unavailable the piece
is still delivered, marked *not fact-checked*.

## Features

- **Live agent pipeline** streamed over SSE: watch each agent start, finish, and loop.
- **Evidence map**: click any citation to see the source passage, the extracted fact and the
  fact-checker's verdict (supported / flagged / unchecked).
- **Platform previews**: article, LinkedIn post card, X thread cards with character counters.
- **Repurpose** a piece into the other two formats; copy or download Markdown.
- **Publish**: "Share on LinkedIn" and "Start the thread on X" open each platform's composer
  pre-filled (you review and post; no API keys or paid X API needed). Blogs go to **dev.to as a
  private draft** with your own dev.to key, citations turned into source links.
- **Bring your own key**: visitors can paste a free Groq key (kept in their browser, sent only
  with their own requests, never stored or logged) to get their own quota.
- Per-IP rate limits, request IDs, JSON logs, security headers, typed API errors.

## Run locally

```bash
python -m venv .venv && .venv/Scripts/activate      # Windows; use bin/activate elsewhere
pip install -r requirements-dev.txt
cp .env.example .env                                 # add a free GROQ_API_KEY and/or OPENROUTER_API_KEY
uvicorn app:app --reload --port 8000                 # API (also serves the built frontend)

cd web && npm install && npm run dev                 # frontend with hot reload on :5173 (proxies /api)

python -m agentwriter "how CRISPR works" --format blog --yes   # CLI, no browser needed
```

Tests (fake LLM, no network): `pytest && ruff check .` and `cd web && npm test && npm run typecheck`.

## Deploy (Vercel, free Hobby plan)

1. Import this GitHub repo at [vercel.com/new](https://vercel.com/new) as a single **FastAPI**
   project (root `./`). `app.py` runs as a Python function; the built React app is committed in
   `public/` and served by Vercel's CDN. After changing `web/`, run `npm --prefix web run build`
   and commit `public/` (CI fails if you forget).
2. Add environment variables `GROQ_API_KEY` and (optional) `OPENROUTER_API_KEY`.
3. Deploy. Every push to `main` redeploys.

## API

| Method | Path | |
|---|---|---|
| GET | `/api/health` | providers configured, limits |
| POST | `/api/plan` | `{topic, audience, format, tone}` → outline |
| POST | `/api/write` | approved outline → SSE: `start`, `active`, `step`, `result` \| `error` |
| POST | `/api/repurpose` | finished piece + target format → new piece |
| POST | `/api/publish/devto` | blog post → dev.to draft (visitor's key in `X-Devto-Key`) |
| GET | `/api/examples[/{id}]` | saved runs |

Interactive docs at `/api/docs`.

## Evaluation

Single prompt vs. writer + critic vs. the full pipeline: coming in Phase 3, with every number
produced by a saved script run in `results/`.
