# AgentWriter

A team of AI agents (LangGraph) that **plans, researches, writes, fact-checks and polishes**
blog posts, LinkedIn posts and X threads — with a source for every factual claim, and an
evidence map that shows the exact passage behind each one.

**Live demo: [agent-writer.vercel.app](https://agent-writer.vercel.app)**

![A finished blog post with its fact-check scorecard](docs/screenshot-result.png)

| Start from a topic | Every citation opens the passage behind it |
|---|---|
| ![Home page: topic, format, audience and tone](docs/screenshot-home.png) | ![Evidence drawer: the claim, the verdict and the source passage](docs/screenshot-evidence.png) |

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
| Writer | Specific claims (numbers, dates, names, findings) only from those facts, each cited `[n]`; general explanation needs no citation; revisions fix the flagged sentences only | 1–3 |
| Fact-checker | Checks every cited claim against its source passage and flags uncited specifics → `{unsupported_claims, issues, score, pass}`; the pass gate is deterministic | 1–3 |
| Editor | Deterministic: renumbers citations, enforces LinkedIn ≤ 1,300 chars / X ≤ 280 per post, drops still-unsupported uncited sentences | 0 |
| Repurpose | Turns a finished piece into another format from the same verified facts | 1 |

At most **8 LLM calls per piece**, every call cached on disk. If a free model is rate-limited the
router waits or falls back to the next free model; if the fact-checker is unavailable the piece
is still delivered, marked *not fact-checked*.

### Architecture

```mermaid
flowchart LR
    U[Browser<br/>React SPA] -- "POST /api/write<br/>(SSE stream)" --> API[FastAPI<br/>Vercel Python function]
    CDN[Vercel CDN<br/>public/] -- static files --> U
    API --> G[LangGraph<br/>state machine]
    G --> R[LLM router<br/>fallback chains + disk cache]
    R --> GQ[Groq free tier<br/>gpt-oss, Qwen]
    R --> OR[OpenRouter :free<br/>Gemma, Nemotron]
    G --> S[Search<br/>DuckDuckGo + Wikipedia<br/>+ trafilatura]
    U -. "optional own key<br/>X-Groq-Key" .-> API
```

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

Three systems, same writer model (`gpt-oss-120b` on Groq), on 15 topics
([`eval/topics.json`](eval/topics.json): 5 blog posts, 5 LinkedIn posts, 5 X threads):

- **A. Single prompt:** one call that writes the piece and cites web sources from the model's
  own knowledge.
- **B. Writer + critic loop:** writer → critic (up to 2 revisions) → editor; no plan, no research.
- **C. Full pipeline:** planner → researcher → writer ⇄ fact-checker → editor.

<!-- results:start -->
_The evaluation run is in progress; this table is generated from `results/` when it finishes._
<!-- results:end -->

**How each number is measured** ([`agentwriter/evaluate.py`](agentwriter/evaluate.py)):

- **Claims** are every cited sentence plus every uncited sentence that makes a specific claim
  (a number, date, named person, organisation or study, a research finding or a precise
  technical claim). An independent model (`gpt-oss-20b`, not the critic that approved C's
  claims) decides which uncited sentences are specific.
- **Source-backed claims** are the claims whose cited source supports them. The same verifier
  reads each cited sentence next to the source text: for C, the passage the fact came from;
  for A, the page at the cited URL, fetched during the evaluation (pages that return an
  error, block bots or have no readable text count as no evidence). B cites nothing.
- **Citation coverage** is cited claims ÷ claims. **Unsupported cited claims** is the share of
  cited claims that their source does not support.
- **Quality** is a blind 1–10 score from `nemotron-3-ultra` (OpenRouter), a different model
  family from the writer (gpt-oss) and the critic (Qwen). It sees the three pieces in random
  order with citation markers and source lists removed.
- **LLM calls** count every request, including JSON repair retries. **Latency** is wall time
  per piece on free tiers, including rate-limit waits.

Every run saves its config, git commit and per-topic outputs, claims, evidence, verdicts and
judge reasons in `results/<run>/`. Rebuild the table with
`python -m agentwriter.evaluate --run <run> --summarize --readme`.
`spot_check.md` in the run folder lists 5 verifier verdicts for a manual check.
