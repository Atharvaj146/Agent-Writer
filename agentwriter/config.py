"""Static configuration: providers, per-role model fallback chains, limits."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROVIDERS: dict[str, tuple[str, str]] = {
    # name: (OpenAI-compatible base URL, env var holding the API key)
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
}

# Extra request params per model (sent only to that model).
MODEL_EXTRA: dict[str, dict] = {
    "openai/gpt-oss-120b": {"reasoning_effort": "low"},
    "openai/gpt-oss-20b": {"reasoning_effort": "low"},
}

# Free-tier models, tried in order. Roles are spread over different models because
# free limits are per model; the critic and judge use a different family (Qwen, Gemma)
# from the writer (gpt-oss).
DEFAULT_CHAINS: dict[str, list[str]] = {
    "planner": [
        "groq:openai/gpt-oss-20b",
        "groq:qwen/qwen3.8-27b",
        "openrouter:google/gemma-4-31b-it:free",
        "openrouter:meta/muse-ember-1.1:free",
    ],
    "researcher": [  # gpt-oss-20b sometimes returns no facts at all
        "groq:openai/gpt-oss-120b",
        "groq:qwen/qwen3.8-27b",
        "openrouter:google/gemma-4-31b-it:free",
        "openrouter:meta/muse-ember-1.1:free",
    ],
    "writer": [
        "groq:openai/gpt-oss-120b",
        "groq:qwen/qwen3.8-27b",
        "openrouter:google/gemma-4-31b-it:free",
        "openrouter:meta/muse-ember-1.1:free",
    ],
    "critic": [  # gpt-oss-20b over-flags framing sentences: last resort only
        "groq:qwen/qwen3.8-27b",
        "openrouter:google/gemma-4-31b-it:free",
        "openrouter:meta/muse-ember-1.1:free",
        "groq:openai/gpt-oss-120b",
        "groq:openai/gpt-oss-20b",
    ],
    "editor": [
        "groq:openai/gpt-oss-20b",
        "groq:qwen/qwen3.8-27b",
        "openrouter:google/gemma-4-31b-it:free",
        "openrouter:meta/muse-ember-1.1:free",
    ],
    # evaluation only. The judge must not be the writer (gpt-oss) or the critic (Qwen) family;
    # the claim verifier must not be the critic that already approved pipeline C's claims.
    # (free Gemma was rate-limited upstream on every call in Dec 2026; muse-ember spends its
    # whole budget reasoning on long judging prompts)
    "judge": [
        "openrouter:nvidia/nemotron-3-ultra-550b-a55b:free",
        "openrouter:nvidia/nemotron-3.5-super-vl:free",
    ],
    "verifier": [
        "groq:openai/gpt-oss-20b",
        "openrouter:nvidia/nemotron-3.5-super-vl:free",
    ],
}

MAX_REVISIONS = 2
CALL_BUDGET = 8  # max LLM calls per run (free-tier friendly)
PASS_SCORE = 7

FORMATS = {
    "blog": "Blog post",
    "linkedin": "LinkedIn post",
    "x_thread": "X thread",
}
LINKEDIN_MAX = 1300
X_MAX = 280


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str

    @property
    def key(self) -> str:
        return f"{self.provider}:{self.model}"


def parse_spec(text: str) -> ModelSpec:
    provider, _, model = text.strip().partition(":")
    if provider not in PROVIDERS or not model:
        raise ValueError(f"Bad model spec {text!r}; expected 'provider:model'")
    return ModelSpec(provider, model)


def chain_for(role: str) -> list[ModelSpec]:
    override = os.environ.get(f"AW_{role.upper()}_MODELS")
    items = override.split(",") if override else DEFAULT_CHAINS[role]
    return [parse_spec(s) for s in items if s.strip()]


def cache_dir() -> Path:
    # serverless functions can only write to /tmp
    default = "/tmp/agentwriter-cache" if os.environ.get("VERCEL") else ".cache"
    return Path(os.environ.get("AW_CACHE_DIR", default))
