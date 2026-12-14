"""LLM access: OpenAI-compatible free providers, per-role fallback chains, disk cache.

Every agent talks to a `ChatLLM` (anything with a `chat` method), so tests can swap
in a fake with no network.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from .config import MODEL_EXTRA, PROVIDERS, ModelSpec, cache_dir, chain_for

log = logging.getLogger("agentwriter")
T = TypeVar("T", bound=BaseModel)
# longest per-minute rate-limit back-off we sit through (shorter on serverless)
MAX_WAIT_S = float(os.environ.get("AW_MAX_WAIT", "25" if os.environ.get("VERCEL") else "60"))


@dataclass
class LLMResult:
    text: str
    model: str
    tokens: int = 0
    seconds: float = 0.0
    cached: bool = False


class LLMError(RuntimeError):
    calls = 0  # LLM requests spent before failing


class TruncatedError(LLMError):
    """The model hit max_tokens before producing an answer (common with reasoning models)."""


class ChatLLM(Protocol):
    def chat(
        self,
        role: str,
        messages: list[dict],
        *,
        json_mode: bool = False,
        max_tokens: int = 1500,
        temperature: float = 0.2,
    ) -> LLMResult: ...


class DiskCache:
    def __init__(self, root: Path):
        self.root = root

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict | None:
        p = self._path(key)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        return None

    def set(self, key: str, value: dict) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def cache_key(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _default_client_factory(provider: str):
    from openai import OpenAI

    base_url, env = PROVIDERS[provider]
    key = os.environ.get(env)
    if not key:
        return None
    return OpenAI(base_url=base_url, api_key=key, timeout=90, max_retries=0)


def _retry_after(exc: Exception) -> float | None:
    resp = getattr(exc, "response", None)
    value = resp.headers.get("retry-after") if resp is not None else None
    try:
        if value is not None:
            return float(value)
    except ValueError:
        pass
    # Groq also says e.g. "Please try again in 1m2.5s" in the message
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", str(exc))
    return int(m.group(1) or 0) * 60 + float(m.group(2)) if m else None


def _limit_kind(exc: Exception) -> str:
    """'provider_daily' (OpenRouter free quota), 'model_daily', or 'minute'."""
    text = (json.dumps(getattr(exc, "body", None) or "") + str(exc)).lower()
    if "free-models-per-day" in text:
        return "provider_daily"
    if "per day" in text or "(rpd)" in text or "(tpd)" in text or "per-day" in text:
        return "model_daily"
    return "minute"


class RouterLLM:
    """Tries each model in a role's chain; skips models that are rate-limited or broken."""

    def __init__(
        self,
        client_factory: Callable[[str], object] = _default_client_factory,
        cache: DiskCache | None = None,
        chains: dict[str, list[ModelSpec]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        deadline_s: float | None = None,
    ):
        self._factory = client_factory
        self._clients: dict[str, object] = {}
        self.cache = cache or DiskCache(cache_dir() / "llm")
        self._chains = chains or {}
        self._dead: set[str] = set()  # models exhausted for this process
        self._dead_providers: set[str] = set()  # provider-wide daily quota used up
        self._sleep = sleep
        # never wait out a rate limit past this point (keeps web requests inside time limits)
        self._deadline = time.monotonic() + deadline_s if deadline_s else None

    def available(self) -> bool:
        return any(os.environ.get(env) for _, env in PROVIDERS.values())

    def _client(self, provider: str):
        if provider not in self._clients:
            self._clients[provider] = self._factory(provider)
        return self._clients[provider]

    def chain(self, role: str) -> list[ModelSpec]:
        return self._chains.get(role) or chain_for(role)

    def chat(self, role, messages, *, json_mode=False, max_tokens=1500, temperature=0.2):
        from openai import APIConnectionError, APIStatusError, RateLimitError

        errors: list[str] = []
        chain = self.chain(role)

        def key_for(spec: ModelSpec) -> str:
            return cache_key({"model": spec.key, "messages": messages, "json": json_mode,
                              "max_tokens": max_tokens, "temperature": temperature})

        for spec in chain:  # any model's cached answer beats a network call
            if hit := self.cache.get(key_for(spec)):
                return LLMResult(hit["text"], spec.key, hit.get("tokens", 0), 0.0, cached=True)
        for spec in chain:
            if spec.key in self._dead or spec.provider in self._dead_providers:
                continue
            key = key_for(spec)
            client = self._client(spec.provider)
            if client is None:
                errors.append(f"{spec.key}: no API key")
                continue
            use_json, budget, waits, truncations = json_mode, max_tokens, 0, 0
            for _ in range(6):
                try:
                    res = self._call(client, spec, messages, use_json, budget, temperature)
                    self.cache.set(key, {"text": res.text, "tokens": res.tokens})
                    return res
                except RateLimitError as e:
                    kind = _limit_kind(e)
                    if kind == "provider_daily":  # shared by all free models: stop asking
                        self._dead_providers.add(spec.provider)
                        errors.append(f"{spec.provider}: daily free quota used up")
                        break
                    if kind == "model_daily":
                        self._dead.add(spec.key)
                        errors.append(f"{spec.key}: daily limit reached")
                        break
                    wait = _retry_after(e)
                    log.warning("429 on %s (wait %s, try %d): %s", spec.key, wait, waits + 1,
                                str(e)[:300])
                    in_time = self._deadline is None or (
                        wait is not None and time.monotonic() + wait < self._deadline)
                    if waits < 3 and wait is not None and wait <= MAX_WAIT_S and in_time:
                        waits += 1
                        self._sleep(wait + 0.5)
                        continue
                    errors.append(f"{spec.key}: rate limited (per minute)")
                    break
                except APIStatusError as e:
                    if e.status_code == 400 and use_json:  # model rejects JSON mode
                        use_json = False
                        continue
                    if e.status_code in (401, 402, 403, 404):
                        self._dead.add(spec.key)
                    errors.append(f"{spec.key}: HTTP {e.status_code}")
                    break
                except TruncatedError as e:
                    if truncations == 0:  # let a reasoning model finish its answer
                        truncations += 1
                        budget = max(budget * 2, 4000)
                        continue
                    errors.append(f"{spec.key}: {e}")
                    break
                except (APIConnectionError, LLMError) as e:
                    errors.append(f"{spec.key}: {type(e).__name__}: {e}")
                    break
        raise LLMError(f"All models failed for role {role!r}: " + "; ".join(errors))

    def _call(self, client, spec, messages, json_mode, max_tokens, temperature) -> LLMResult:
        kwargs = dict(
            model=spec.model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if extra := MODEL_EXTRA.get(spec.model):
            kwargs["extra_body"] = extra
        t0 = time.perf_counter()
        resp = client.chat.completions.create(**kwargs)
        seconds = time.perf_counter() - t0
        choice = resp.choices[0] if resp.choices else None
        text = (choice.message.content or "") if choice else ""
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()  # inline reasoning
        if not text:
            if choice is not None and choice.finish_reason == "length":
                raise TruncatedError(f"no answer within {max_tokens} tokens")
            raise LLMError("empty response")
        tokens = getattr(resp.usage, "total_tokens", 0) or 0
        return LLMResult(text, spec.key, tokens, round(seconds, 2))


# ---- JSON helpers ----
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict:
    """Parse a JSON object from model text (tolerates code fences and chatter)."""
    m = _FENCE.search(text)
    if m:
        text = m.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object found")
    return json.loads(text[start : end + 1])


def chat_json(
    llm: ChatLLM, role: str, messages: list[dict], schema: type[T], **kw
) -> tuple[T, list[LLMResult]]:
    """Ask for JSON, validate with Pydantic; one repair retry on bad output."""
    results: list[LLMResult] = []
    msgs = list(messages)
    for attempt in range(2):
        res = llm.chat(role, msgs, json_mode=True, **kw)
        results.append(res)
        try:
            return schema.model_validate(extract_json(res.text)), results
        except (ValueError, ValidationError) as e:
            if attempt == 1:
                err = LLMError(f"{role}: invalid JSON after retry: {e}")
                err.calls = len(results)
                raise err from e
            msgs = msgs + [
                {"role": "assistant", "content": res.text},
                {
                    "role": "user",
                    "content": f"That was not valid for the schema ({str(e)[:300]}). "
                    "Reply with ONLY the corrected JSON object.",
                },
            ]
    raise AssertionError("unreachable")
