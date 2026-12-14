"""Publish a finished blog post to dev.to as a draft, with the visitor's own dev.to API key.

The key comes with the request, is used for that one call and is never stored or logged.
Drafts are never published automatically: the author reviews them on dev.to first.
"""

from __future__ import annotations

import re

import requests

from .editor import sources_markdown

DEVTO_URL = "https://dev.to/api/articles"
DEVTO_KEY = re.compile(r"^[A-Za-z0-9_\-]{16,128}$")


class PublishError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def devto_markdown(title: str, text: str, sources: list[dict]) -> tuple[str, str]:
    """Return (title, body): the leading "# heading" becomes the title and every known [n]
    citation becomes a link to its source, followed by the numbered source list."""
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("# "):
        title = title or lines[0][2:].strip()
        lines = lines[1:]
    body = "\n".join(lines).strip()
    urls = {s["n"]: s["url"] for s in sources}
    body = re.sub(r"\[(\d+)\](?!\()",
                  lambda m: f"[[{m[1]}]]({urls[int(m[1])]})" if int(m[1]) in urls else m[0],
                  body)
    if sources:
        body += "\n\n## Sources\n\n" + sources_markdown(sources)
    return title.strip()[:250] or "Untitled", body + "\n"


def devto_draft(api_key: str, title: str, text: str, sources: list[dict],
                post=requests.post) -> dict:
    """Create an unpublished dev.to article. Returns {url, edit_url}."""
    title, body = devto_markdown(title, text, sources)
    try:
        r = post(DEVTO_URL, timeout=20,
                 headers={"api-key": api_key, "accept": "application/vnd.forem.api-v1+json"},
                 json={"article": {"title": title, "body_markdown": body, "published": False}})
    except requests.RequestException as e:
        raise PublishError("devto_unreachable", "Couldn't reach dev.to. Please retry.", 502) from e
    if r.status_code == 401:
        raise PublishError("devto_auth", "dev.to rejected this API key. Check it in Settings.", 401)
    if r.status_code == 429:
        raise PublishError("devto_rate", "dev.to is rate-limiting you. Wait a minute.", 429)
    if r.status_code >= 300:
        try:
            detail = str(r.json().get("error", ""))[:200]
        except ValueError:
            detail = ""
        msg = f"dev.to refused the draft: {detail}" if detail else "dev.to refused the draft."
        raise PublishError("devto_error", msg, 502)
    data = r.json()
    url = data.get("url") or ""
    return {"url": url, "edit_url": f"{url}/edit" if url else "https://dev.to/dashboard"}
