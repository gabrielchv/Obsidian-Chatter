from __future__ import annotations

import re

import httpx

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


def execute_fetch_page(args: dict, settings) -> dict:
    url = str(args.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        return {"error": "url must start with http:// or https://"}
    return fetch_page(url, max_bytes=settings.max_fetch_bytes)


def fetch_page(url: str, max_bytes: int = 512_000, timeout: float = 30.0) -> dict:
    try:
        r = httpx.get(
            url,
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": _UA, "Accept-Language": "en,pt-BR;q=0.9"},
        )
        r.raise_for_status()
    except Exception as e:
        return {
            "error": f"fetch failed: {type(e).__name__}: {e}",
            "hint": "retry or pick a different URL",
        }

    ctype = r.headers.get("content-type", "")
    if "html" in ctype:
        text = _text_from_html(r.text)
    elif "json" in ctype or "text/plain" in ctype:
        text = r.text
    else:
        return {
            "error": f"unhandled content-type: {ctype}",
            "hint": "only html/json/plain are supported",
        }

    if not text.strip():
        return {"error": "page returned no readable text"}
    return {
        "url": str(r.url),
        "title": _title(r.text) if "html" in ctype else "",
        "text": text[:max_bytes],
    }
