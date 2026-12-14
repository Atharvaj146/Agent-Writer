"""Free web research: DuckDuckGo (ddgs) + Wikipedia API, page text via trafilatura.

No LLM here: we search, fetch, and keep the passages that best match the queries.
Results are cached on disk so evaluation runs are reproducible.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol
from urllib.parse import quote

import requests

from .config import cache_dir
from .llm import cache_key

UA = "AgentWriter/0.1 (open-source educational project)"
STOP = set(
    "the a an and or of to in on for with from by is are was were be been this that these those "
    "it its as at into about how what why when which who will can could should would your their "
    "our more most than then also not but over under between after before".split()
)


class Searcher(Protocol):
    def search(self, queries: list[str], topic: str) -> list[dict]:
        """Return snippets: [{id, url, title, text}] with id starting at 1."""
        ...


def _terms(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in STOP}


def _passages(text: str, max_chars: int = 420) -> list[str]:
    """Split text into short passages of whole sentences."""
    sents = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text))
    out, cur = [], ""
    for s in sents:
        if len(cur) + len(s) + 1 > max_chars and cur:
            out.append(cur.strip())
            cur = ""
        cur += " " + s
    if cur.strip():
        out.append(cur.strip())
    return [p for p in out if len(p) > 60]


def best_passages(text: str, query_terms: set[str], k: int = 2) -> list[str]:
    def score(p: str) -> float:
        overlap = len(_terms(p) & query_terms)
        has_number = 1 if re.search(r"\d", p) else 0
        return overlap + 0.5 * has_number

    ranked = sorted(_passages(text), key=score, reverse=True)
    return [p for p in ranked[:k] if score(p) >= 2]


class WebSearcher:
    def __init__(self, per_query: int = 3, max_pages: int = 8, timeout: float = 6.0,
                 max_snippets: int = 18):
        self.per_query = per_query
        self.max_pages = max_pages
        self.timeout = timeout
        self.max_snippets = max_snippets
        self.cache_root = cache_dir() / "search"

    # -- public --
    def search(self, queries: list[str], topic: str) -> list[dict]:
        key = cache_key({"q": queries, "topic": topic, "v": 1})
        path = self.cache_root / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        snippets = self._search(queries, topic)
        if snippets:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(snippets, ensure_ascii=False), encoding="utf-8")
        return snippets

    # -- internals --
    def _search(self, queries: list[str], topic: str) -> list[dict]:
        # Wikipedia + every search query run at once (they were ~3s each one after another);
        # results are merged in a fixed order so the same queries give the same pages.
        with ThreadPoolExecutor(max_workers=6) as pool:
            wiki = pool.submit(self._wikipedia, topic)
            per_query = list(pool.map(self._ddg, queries))
        hits: dict[str, dict] = {}  # url -> {url, title, body}
        for rows in [wiki.result(), *per_query]:
            for h in rows:
                hits.setdefault(h["url"], h)
        pages = list(hits.values())[: self.max_pages + 2]
        terms = _terms(topic + " " + " ".join(queries))
        with ThreadPoolExecutor(max_workers=8) as pool:
            texts = list(pool.map(self._page_text, pages))
        snippets: list[dict] = []
        for page, text in zip(pages, texts, strict=True):
            passages = best_passages(text, terms) if text else []
            if not passages and page.get("body"):
                passages = [page["body"]]
            for p in passages:
                snippets.append({"url": page["url"], "title": page["title"], "text": p})
        snippets = snippets[: self.max_snippets]
        for i, s in enumerate(snippets, 1):
            s["id"] = i
        return snippets

    def _ddg(self, query: str) -> list[dict]:
        try:
            from ddgs import DDGS

            rows = DDGS().text(query, max_results=self.per_query) or []
        except Exception:
            return []
        return [
            {"url": r.get("href", ""), "title": r.get("title", ""), "body": r.get("body", "")}
            for r in rows
            if r.get("href", "").startswith("http")
        ]

    def _wikipedia(self, topic: str) -> list[dict]:
        try:
            r = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": topic,
                        "srlimit": 1, "format": "json"},
                headers={"User-Agent": UA},
                timeout=self.timeout,
            )
            results = r.json().get("query", {}).get("search", [])
        except Exception:
            return []
        out = []
        for res in results:
            title = res["title"]
            url = "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))
            out.append({"url": url, "title": f"{title} - Wikipedia", "body": "", "wiki": title})
        return out

    def _page_text(self, page: dict) -> str:
        try:
            if page.get("wiki"):
                r = requests.get(
                    "https://en.wikipedia.org/w/api.php",
                    params={"action": "query", "prop": "extracts", "explaintext": 1,
                            "titles": page["wiki"], "format": "json"},
                    headers={"User-Agent": UA},
                    timeout=self.timeout,
                )
                pages = r.json().get("query", {}).get("pages", {})
                return next(iter(pages.values()), {}).get("extract", "")[:60000]
            r = requests.get(page["url"], headers={"User-Agent": UA}, timeout=self.timeout)
            if "html" not in r.headers.get("content-type", "") or len(r.content) > 3_000_000:
                return ""
            import trafilatura

            return (trafilatura.extract(r.text, include_comments=False) or "")[:60000]
        except Exception:
            return ""
