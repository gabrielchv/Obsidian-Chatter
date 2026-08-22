from __future__ import annotations

from types import SimpleNamespace

import httpx

from chatter.config import get_settings
from chatter.web.academic import (
    FETCH_PAPER_SPEC,
    SEARCH_PAPERS_SPEC,
    execute_search_papers,
    search_arxiv,
    search_semantic_scholar,
)

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2401.00001v1</id>
    <title>  My  Paper  </title>
    <summary>Abstract here</summary>
    <published>2024-01-01T00:00:00Z</published>
    <author><name>Alice</name></author>
    <author><name>Bob</name></author>
  </entry>
</feed>
"""

S2_JSON = {
    "data": [
        {
            "paperId": "p1",
            "title": "T",
            "abstract": "A",
            "authors": [{"name": "N"}],
            "url": "https://example.com/p1",
            "citationCount": 3,
            "year": 2024,
        }
    ]
}


def _fake_response(body):
    return SimpleNamespace(
        status_code=200,
        raise_for_status=lambda: None,
        json=lambda: body.get("json"),
        text=body.get("text", ""),
    )


def _get_by_url(url, **kwargs):
    if "arxiv.org" in url:
        return _fake_response({"text": ARXIV_XML})
    return _fake_response({"json": S2_JSON})


def test_search_arxiv_parses_atom(monkeypatch):
    monkeypatch.setattr("chatter.web.academic.httpx.get", _get_by_url)
    records = search_arxiv("attention")
    assert len(records) == 1
    assert records[0]["source"] == "arxiv"
    assert records[0]["id"] == "2401.00001v1"
    assert records[0]["title"] == "My Paper"
    assert records[0]["abstract"] == "Abstract here"
    assert records[0]["authors"] == ["Alice", "Bob"]
    assert records[0]["year"] == 2024
    assert records[0]["url"] == "http://arxiv.org/abs/2401.00001v1"


def test_search_arxiv_empty_on_error(monkeypatch):
    def raise_get(url, **kwargs):
        raise httpx.ConnectError("x")

    monkeypatch.setattr("chatter.web.academic.httpx.get", raise_get)
    assert search_arxiv("x") == []


def test_search_semantic_scholar_parses(monkeypatch):
    def s2_get(url, **kwargs):
        return _fake_response({"json": S2_JSON})

    monkeypatch.setattr("chatter.web.academic.httpx.get", s2_get)
    records = search_semantic_scholar("x")
    assert records[0]["source"] == "semanticscholar"
    assert records[0]["id"] == "p1"
    assert records[0]["title"] == "T"
    assert records[0]["authors"] == ["N"]
    assert records[0]["year"] == 2024
    assert records[0]["url"] == "https://example.com/p1"
    assert records[0]["citation_count"] == 3


def test_execute_search_papers_aggregates(monkeypatch):
    monkeypatch.setattr("chatter.web.academic.httpx.get", _get_by_url)
    result = execute_search_papers({"query": "x", "limit": 3}, get_settings())
    assert len(result["papers"]) == 2
    assert result["papers"][0]["source"] == "arxiv"


def test_execute_search_papers_error(monkeypatch):
    def raise_get(url, **kwargs):
        raise httpx.ConnectError("x")

    monkeypatch.setattr("chatter.web.academic.httpx.get", raise_get)
    result = execute_search_papers({"query": "x"}, get_settings())
    assert "error" in result


def test_specs_shape():
    assert SEARCH_PAPERS_SPEC["name"] == "search_papers"
    assert "query" in SEARCH_PAPERS_SPEC["parameters"]["properties"]
    assert FETCH_PAPER_SPEC["name"] == "fetch_paper"
