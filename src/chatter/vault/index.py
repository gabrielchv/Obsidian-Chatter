from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from chatter.vault.chunking import Chunk, chunk_markdown
from chatter.vault.embeddings import EmbedderProtocol

SKIP_DIRS = {".obsidian", ".trash", "Templates", "copilot", ".git", "node_modules", "Chats"}

RRF_K = 60.0

_WIKI_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]*)?\]\]")
_TAG_RE = re.compile(r"#([A-Za-z0-9_/\-]+)")


def _tokenize(text: str) -> list[str]:
    """BM25 tokens: wikilink targets + tags kept atomic, plus plain words."""
    tokens: list[str] = []
    for m in _WIKI_RE.finditer(text):
        target = m.group(1).strip().lower()
        if target:
            tokens.append(target.replace(" ", "-"))
    for m in _TAG_RE.finditer(text):
        tokens.append(m.group(1).lower())
    tokens.extend(re.findall(r"[a-z0-9]+", text.lower()))
    return tokens


class VaultIndex:
    """In-memory hybrid index over the vault: dense (e5) + BM25, fused by RRF."""

    def __init__(self, embedder: EmbedderProtocol):
        self.embedder = embedder
        self.chunks: list[Chunk] = []
        self.texts: list[str] = []
        self._vecs: np.ndarray | None = None
        self._bm25: BM25Okapi | None = None

    def build(self, root: str | Path) -> int:
        root = Path(root).resolve()
        self.chunks = []
        self.texts = []
        seq = 0
        for p in sorted(root.rglob("*.md")):
            parts = p.relative_to(root).parts
            if any(part in SKIP_DIRS for part in parts):
                continue
            # `rglob` follows symlinks. A vault repo can carry a symlink (git
            # stores them as symlinks), and a link to a file outside the vault
            # was indexed and returned by `search_vault` even though `read_note`
            # refuses it. Containment is the same rule: resolve, and require the
            # target to stay inside `root`.
            try:
                resolved = p.resolve()
                resolved.relative_to(root)
            except (ValueError, OSError):
                continue
            try:
                src = resolved.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            rel = str(resolved.relative_to(root))
            for chunk in chunk_markdown(src, rel):
                chunk.seq = seq
                seq += 1
                self.chunks.append(chunk)
                self.texts.append(chunk.text)
        if self.texts:
            self._vecs = self.embedder.encode_passages(self.texts)
            self._bm25 = BM25Okapi([_tokenize(t) for t in self.texts])
        return len(self.chunks)

    def search(self, query: str, k: int = 5) -> list[dict]:
        n = len(self.chunks)
        if n == 0 or self._vecs is None or self._bm25 is None:
            return []
        qv = self.embedder.encode_query(query)
        dense_scores = (self._vecs @ qv).astype(float)
        dense_pos = {idx: pos for pos, idx in enumerate(np.argsort(-dense_scores))}
        bm25_scores = np.asarray(self._bm25.get_scores(_tokenize(query)))
        # Only chunks that actually match (score > 0) get a BM25 rank. Ranking
        # every chunk — including the zeros, in unstable-quicksort order — gave
        # irrelevant chunks RRF mass from a rank that meant "did not match".
        bm25_pos = {
            int(idx): pos
            for pos, idx in enumerate(np.argsort(-bm25_scores))
            if bm25_scores[idx] > 0
        }

        fused: list[tuple[float, int]] = []
        for i in range(n):
            dense_term = 1.0 / (RRF_K + dense_pos.get(i, n))
            # No BM25 match means no BM25 contribution. Falling back to rank `n`
            # still awarded 1/(60+n) to a chunk the query does not contain.
            bm25_term = 1.0 / (RRF_K + bm25_pos[i]) if i in bm25_pos else 0.0
            fused.append((dense_term + bm25_term, i))
        fused.sort(key=lambda x: x[0], reverse=True)

        out = []
        for r, i in fused[:k]:
            c = self.chunks[i]
            out.append(
                {
                    "path": c.source,
                    "heading": c.heading,
                    "text": c.text,
                    "score": round(float(r), 4),
                }
            )
        return out
