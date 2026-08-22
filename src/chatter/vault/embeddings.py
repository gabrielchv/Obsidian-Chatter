from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

import numpy as np
from sentence_transformers import SentenceTransformer

_QUERY_PREFIX = "query: "
_PASSAGE_PREFIX = "passage: "


@runtime_checkable
class EmbedderProtocol(Protocol):
    def encode_passages(self, texts: list[str]) -> np.ndarray: ...

    def encode_query(self, query: str) -> np.ndarray: ...


class Embedder:
    """Local multilingual embeddings (intfloat/multilingual-e5-small).

    e5 requires distinct prefixes for queries and passages; never mix them.
    """

    def __init__(self, model_name: str = "intfloat/multilingual-e5-small"):
        self.model_name = model_name
        self._model: SentenceTransformer | None = None

    def _ensure(self) -> SentenceTransformer:
        if self._model is None:
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode_passages(self, texts: list[str]) -> np.ndarray:
        model = self._ensure()
        return np.asarray(
            model.encode(
                [_PASSAGE_PREFIX + t for t in texts], normalize_embeddings=True
            )
        )

    def encode_query(self, query: str) -> np.ndarray:
        model = self._ensure()
        return np.asarray(
            model.encode([_QUERY_PREFIX + query], normalize_embeddings=True)
        )[0]


class DummyEmbedder:
    """Zero-cost stand-in for tests: deterministic bag-of-words hashing.

    Same interface as Embedder; enough to exercise ranking plumbing without a
    multi-hundred-MB model download.
    """

    def __init__(self, dim: int = 32):
        self.dim = dim

    def _encode(self, texts: list[str]) -> np.ndarray:
        import re

        vocab: dict[str, int] = {}
        rows = []
        for t in texts:
            row = np.zeros(self.dim)
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                if w not in vocab:
                    vocab[w] = len(vocab) % self.dim
                row[vocab[w]] += 1.0
            norm = float(np.linalg.norm(row))
            rows.append(row / norm if norm else row)
        return np.asarray(rows)

    def encode_passages(self, texts: list[str]) -> np.ndarray:
        return self._encode(texts)

    def encode_query(self, query: str) -> np.ndarray:
        return self._encode([query])[0]


def make_embedder(model_name: str | None = None) -> Any:
    if model_name is None or model_name == "dummy":
        return DummyEmbedder()
    return Embedder(model_name)
