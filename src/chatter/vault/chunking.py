from __future__ import annotations

import re
from dataclasses import dataclass

_FRONTMATTER_END_RE = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")

# Sentence-window defaults: ~400 tokens roughly maps to ~1600 chars of prose.
DEFAULT_MAX_CHARS = 1600
DEFAULT_OVERLAP_CHARS = 200


@dataclass
class Chunk:
    source: str
    heading: str
    text: str
    seq: int = 0


def _strip_frontmatter(source: str) -> str:
    if source.startswith("---"):
        m = _FRONTMATTER_END_RE.match(source)
        if m:
            return source[m.end() :]
    return source


def _split_by_sentences(text: str, max_chars: int) -> list[str]:
    """Hard fallback: split long section bodies on sentence boundaries."""
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    parts: list[str] = []
    current = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if current and len(current) + len(s) + 1 > max_chars:
            parts.append(current)
            current = s
        else:
            current = f"{current} {s}" if current else s
    if current:
        parts.append(current)
    return parts


def _window(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Overlapping windows over a long body, cutting at sentence boundaries.

    A single sentence longer than max_chars (e.g. a run of words with no
    punctuation) is hard-split into overlapping pieces so no chunk overflows.
    """
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    windows: list[str] = []
    current = ""
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        while len(s) > max_chars:
            piece = s[:max_chars]
            if current:
                windows.append(current)
                current = ""
            windows.append(piece)
            s = s[max_chars - overlap_chars :]
        if current and len(current) + len(s) + 1 > max_chars:
            windows.append(current)
            tail = current[-overlap_chars:].split(" ", 1)[-1] if current[-overlap_chars:] else ""
            current = f"{tail} {s}".strip()
        else:
            current = f"{current} {s}".strip()
    if current:
        windows.append(current)
    return windows


def chunk_markdown(
    source: str,
    path: str,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap_chars: int = DEFAULT_OVERLAP_CHARS,
) -> list[Chunk]:
    # Guard the window parameters: with overlap >= max_chars the hard-split
    # loop advances by zero or fewer characters and never terminates.
    max_chars = max(1, int(max_chars))
    overlap_chars = max(0, min(int(overlap_chars), max_chars - 1))

    body = _strip_frontmatter(source)
    sections: list[tuple[str, list[str]]] = [("ROOT", [])]
    for line in body.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)

    chunks: list[Chunk] = []
    for heading, lines in sections:
        text = "\n".join(lines).strip()
        if not text:
            continue
        if len(text) <= max_chars:
            chunks.append(Chunk(source=path, heading=heading, text=text))
        else:
            for part in _window(text, max_chars, overlap_chars):
                chunks.append(Chunk(source=path, heading=heading, text=part))
    return chunks
