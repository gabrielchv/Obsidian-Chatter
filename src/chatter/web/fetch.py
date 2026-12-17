from __future__ import annotations

import re
from urllib.parse import urljoin

import httpx

from chatter.web.guard import UnsafeUrlError, validate_url

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.DOTALL | re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")

FETCH_PAGE_SPEC = {
    "type": "function",
    "name": "fetch_page",
    "description": (
        "Fetch and extract the readable text of a web page. Call this after "
        "web_search to read the primary source before citing it. Returns the "
        "page text, not markup."
    ),
    "parameters": {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "Full http(s) URL"}},
        "required": ["url"],
        "additionalProperties": False,
    },
}


def _strip_scripts_styles(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    return html


def _text_from_html(html: str) -> str:
    html = _strip_scripts_styles(html)
    body = _TAG_RE.sub(" ", html)
    body = re.sub(r"\s+", " ", body).strip()
    return body


def _title(html: str) -> str:
    m = _TITLE_RE.search(html)
    if m:
        return re.sub(r"\s+", " ", m.group(1)).strip()
    return ""


MAX_REDIRECTS = 5


def execute_fetch_page(args: dict, settings) -> dict:
    url = str(args.get("url", "")).strip()
    try:
        validate_url(url)
    except UnsafeUrlError as e:
        return {"error": str(e)}
    return fetch_page(url, max_bytes=settings.max_fetch_bytes)


def fetch_page(url: str, max_bytes: int = 512_000, timeout: float = 30.0) -> dict:
    """Fetch a page with an SSRF guard and a hard read cap.

    Two differences from the previous version, both security boundaries rather
    than conveniences:

    - **Every hop is validated, not just the first URL.** `follow_redirects=True`
      followed a 302 to `http://127.0.0.1/` or to the metadata service without
      the guard ever seeing the target. Redirects are followed manually, each
      `Location` resolved and checked by `validate_url`.
    - **The body is streamed and cut at `max_bytes`.** `httpx.get` read the whole
      response into memory and `text[:max_bytes]` truncated afterwards, so a URL
      serving a huge body exhausted memory regardless of the configured cap.
    """
    try:
        validate_url(url)
    except UnsafeUrlError as e:
        return {"error": str(e)}

    current = url
    try:
        for _ in range(MAX_REDIRECTS + 1):
            with httpx.Client(
                timeout=timeout,
                headers={"User-Agent": _UA, "Accept-Language": "en,pt-BR;q=0.9"},
                follow_redirects=False,
            ) as client, client.stream("GET", current) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    location = r.headers.get("location")
                    if not location:
                        return {"error": f"redirect without location from {current}"}
                    current = urljoin(current, location)
                    try:
                        validate_url(current)
                    except UnsafeUrlError as e:
                        return {"error": f"redirect refused: {e}"}
                    continue

                r.raise_for_status()
                ctype = r.headers.get("content-type", "")
                if "html" not in ctype and "json" not in ctype and "text/plain" not in ctype:
                    return {
                        "error": f"unhandled content-type: {ctype}",
                        "hint": "only html/json/plain are supported",
                    }

                chunks: list[bytes] = []
                total = 0
                for chunk in r.iter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= max_bytes * 4:
                        break
                raw = b"".join(chunks)
                body = raw.decode(r.encoding or "utf-8", errors="replace")

                if "html" in ctype:
                    text = _text_from_html(body)
                    title = _title(body)
                else:
                    text = body
                    title = ""

                if not text.strip():
                    return {"error": "page returned no readable text"}
                return {"url": current, "title": title, "text": text[:max_bytes]}
        return {"error": "too many redirects"}
    except Exception as e:
        return {
            "error": f"fetch failed: {type(e).__name__}: {e}",
            "hint": "retry or pick a different URL",
        }
