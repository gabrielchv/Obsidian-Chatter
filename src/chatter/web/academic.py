from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import httpx

_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

_NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}

_ARXIV_ID_RE = re.compile(r"^(\d{4}\.\d{4,5}|[a-z-]+(\.[A-Z]{2})?/\d{7})(v\d+)?$")

SEARCH_PAPERS_SPEC = {
    "type": "function",
    "name": "search_papers",
    "description": (
        "Search academic literature (arXiv + Semantic Scholar) for a topic. "
        "Returns papers with title, authors, year, abstract, url."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Topic or keywords to search for"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}

FETCH_PAPER_SPEC = {
    "type": "function",
    "name": "fetch_paper",
    "description": (
        "Fetch the abstract/record for a specific paper by its arXiv or Semantic "
        "Scholar id, or by URL."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "id": {"type": "string", "description": "arXiv or Semantic Scholar id or URL"}
        },
        "required": ["id"],
        "additionalProperties": False,
    },
}


def _get_json(url: str, params: dict, timeout: float) -> dict | None:
    """GET and decode JSON; return None on any failure.

    Best-effort by design: callers (search_semantic_scholar) treat None as
    "no results" so one unreachable API does not sink the whole search.
    """
    try:
        r = httpx.get(
            url,
            params=params,
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": _UA},
        )
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def _get_text(url: str, params: dict, timeout: float) -> str:
    """GET and return response text, raising ValueError on failure.

    Deliberately unlike _get_json: the original cause is preserved for
    callers that report it. search_arxiv converts it to [], while
    execute_fetch_paper surfaces the message to the model.
    """
    try:
        r = httpx.get(
            url,
            params=params,
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": _UA},
        )
        r.raise_for_status()
        return r.text
    except Exception as e:
        raise ValueError(f"{type(e).__name__}: {e}") from e


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _parse_atom(text: str) -> list[dict]:
    root = ET.fromstring(text)
    records = []
    for entry in root.findall("atom:entry", _NS):
        entry_id = entry.findtext("atom:id", default="", namespaces=_NS)
        published = entry.findtext("atom:published", default="", namespaces=_NS)
        year = None
        if len(published) >= 4:
            try:
                year = int(published[:4])
            except ValueError:
                year = None
        records.append(
            {
                "source": "arxiv",
                "id": entry_id.rsplit("/", 1)[-1],
                "title": _norm(entry.findtext("atom:title", default="", namespaces=_NS)),
                "authors": [
                    a.findtext("atom:name", default="", namespaces=_NS)
                    for a in entry.findall("atom:author", _NS)
                ],
                "year": year,
                "url": entry_id,
                "abstract": _norm(entry.findtext("atom:summary", default="", namespaces=_NS)),
                "citation_count": None,
            }
        )
    return records


def search_arxiv(query: str, limit: int = 5, timeout: float = 20.0) -> list[dict]:
    """Search arXiv; return [] if the request or XML parse fails.

    Swallows _get_text's ValueError so sources can be aggregated: a failed
    arXiv call still lets search_semantic_scholar contribute records.
    """
    try:
        text = _get_text(
            "http://export.arxiv.org/api/query",
            {"search_query": f"all:{query}", "start": 0, "max_results": limit},
            timeout,
        )
        return _parse_atom(text)
    except Exception:
        return []


def search_semantic_scholar(query: str, limit: int = 5, timeout: float = 20.0) -> list[dict]:
    data = _get_json(
        "https://api.semanticscholar.org/graph/v1/paper/search",
        {"query": query, "limit": limit, "fields": "title,abstract,authors,url,citationCount,year"},
        timeout,
    )
    if not data:
        # _get_json already swallowed the failure; None means "no results".
        return []
    records = []
    for paper in data.get("data", []) or []:
        records.append(
            {
                "source": "semanticscholar",
                "id": paper.get("paperId", "") or "",
                "title": paper.get("title", "") or "",
                "authors": [a.get("name", "") for a in paper.get("authors", []) or []],
                "year": paper.get("year"),
                "url": paper.get("url", "") or "",
                "abstract": paper.get("abstract") or "",
                "citation_count": paper.get("citationCount"),
            }
        )
    return records


def execute_search_papers(args: dict, settings) -> dict:
    query = str(args.get("query", "")).strip()
    if not query:
        return {"error": "query is required"}
    limit = max(1, min(int(args.get("limit", 5)), 10))
    papers = search_arxiv(query, limit=limit) + search_semantic_scholar(query, limit=limit)
    if not papers:
        return {"error": "search failed", "hint": "retry or rephrase"}
    return {"papers": papers}


def execute_fetch_paper(args: dict, settings) -> dict:
    paper_id = str(args.get("id", "")).strip()
    if not _ARXIV_ID_RE.match(paper_id):
        return {"error": "only arxiv ids supported"}
    try:
        text = _get_text("http://export.arxiv.org/api/query", {"id_list": paper_id}, 20.0)
        records = _parse_atom(text)
    except Exception as e:
        return {"error": f"fetch failed: {e}", "hint": "retry or rephrase"}
    if not records:
        return {"error": "paper not found"}
    return records[0]
