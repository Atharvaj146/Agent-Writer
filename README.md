# AgentWriter

A team of AI agents (LangGraph) that **plans, researches, writes, fact-checks and polishes**
blog posts, LinkedIn posts and X threads — with a source for every factual claim.

```
Planner → You (approve/edit outline) → Researcher → Writer ⇄ Fact-checker (≤2 revisions) → Editor
```

| Agent | What it does | LLM calls |
|---|---|---|
| Planner | Outline (sections, key points) + 3-5 search queries, as validated JSON | 1 |
| You | Human-in-the-loop checkpoint (LangGraph `interrupt`) to approve or edit the outline | 0 |
| Researcher | DuckDuckGo (`ddgs`) + Wikipedia API, page text via trafilatura, keeps the best passages; one call picks facts → `{fact, source_url}` | 1 |
| Writer | Drafts from those facts only, citing each claim `[n]`; revises with the critic's feedback | 1-3 |
| Fact-checker | Checks every cited claim against its source text, reviews quality → `{unsupported_claims, issues, score, pass}` | 1-3 |
| Editor | Deterministic: renumbers citations by source, enforces LinkedIn ≤1,300 chars / X ≤280 per post, strips still-unsupported uncited sentences | 0 |

At most **8 LLM calls per run**, all on free tiers (Groq, OpenRouter `:free`), every call cached on disk.

## Run locally

```bash
python -m venv .venv && .venv/Scripts/activate      # Windows; use bin/activate elsewhere
pip install -r requirements-dev.txt
cp .env.example .env                                 # add a free GROQ_API_KEY and/or OPENROUTER_API_KEY
streamlit run app.py                                 # web app
python -m agentwriter "how CRISPR works" --format blog --yes   # CLI
pytest && ruff check .                               # tests use a fake LLM, no network
```

## Deploy (Streamlit Community Cloud)

New app → this repo, branch `main`, file `app.py`, Python 3.12 → *Advanced settings → Secrets*:

```toml
GROQ_API_KEY = "..."
OPENROUTER_API_KEY = "..."
```

Evaluation (single prompt vs. writer+critic vs. full pipeline) and results: coming in Phase 3.
