from __future__ import annotations

from chatter.vault.embeddings import DummyEmbedder
from chatter.vault.index import VaultIndex


def _make_vault(tmp_path) -> VaultIndex:
    (tmp_path / "2_Areas").mkdir()
    (tmp_path / "SQL").mkdir()
    (tmp_path / "Templates").mkdir()
    (tmp_path / "2_Areas" / "Body Training.md").write_text(
        "# Body Training\n\nKettlebell swings and skating are my favorite exercises.\n"
    )
    (tmp_path / "2_Areas" / "Skating.md").write_text(
        "# Skating\n\nSkateboard practice on the street.\n"
    )
    (tmp_path / "SQL" / "structure.md").write_text(
        "# SQL structure\n\nEvery table row must have a primary key.\n"
    )
    (tmp_path / "Templates" / "daily.md").write_text(
        "# template\n\ndo not index this\n"
    )
    index = VaultIndex(DummyEmbedder(dim=64))
    index.build(str(tmp_path))
    return index


def test_build_skips_templates(tmp_path):
    index = _make_vault(tmp_path)
    texts = " ".join(index.texts)
    assert "template" not in texts
    assert len(index.chunks) >= 3


def test_hybrid_search_finds_relevant_note(tmp_path):
    index = _make_vault(tmp_path)
    results = index.search("kettlebell exercise", k=3)
    assert results
    top = results[0]
    assert top["path"] == "2_Areas/Body Training.md"


def test_search_respects_k(tmp_path):
    index = _make_vault(tmp_path)
    assert len(index.search("sql", k=1)) == 1


def test_index_skips_a_symlink_that_points_outside_the_vault(tmp_path):
    """`rglob` follows symlinks. A link the vault repo carries could point at a
    file outside the vault; it must not be indexed, or `search_vault` would return
    content `read_note` refuses to read."""
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "id_rsa.md"
    secret.write_text("TOPSECRET_PRIVATE_KEY_MATERIAL", encoding="utf-8")

    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "ok.md").write_text("# Ok\n\nplain note", encoding="utf-8")
    (vault / "leak.md").symlink_to(secret)

    from chatter.vault.index import VaultIndex

    class FakeEmbedder:
        def encode_passages(self, texts):
            import numpy as np

            return np.zeros((len(texts), 4))
        def encode_query(self, q):
            import numpy as np

            return np.zeros(4)

    index = VaultIndex(FakeEmbedder())
    index.build(vault)

    assert all("TOPSECRET" not in t for t in index.texts)


def test_bm25_only_ranks_chunks_that_actually_match(tmp_path):
    """A zero BM25 score used to receive a rank (and RRF mass) in arbitrary
    order. Only a positive score is a match."""
    import numpy as np

    (tmp_path / "a.md").write_text("# A\n\nkettlebell swings every morning.\n")
    (tmp_path / "b.md").write_text("# B\n\nzzzz qqqq unrelated content here.\n")
    # Enough filler documents that BM25's IDF is positive (with two docs every
    # term appears in at least half the corpus and scores zero).
    for i in range(8):
        (tmp_path / f"filler{i}.md").write_text(f"# F{i}\n\nunrelated filler text {i}\n")

    index = VaultIndex(DummyEmbedder(dim=64))
    index.build(str(tmp_path))

    results = index.search("kettlebell", k=2)
    assert results[0]["path"] == "a.md"

    # The unrelated note has no BM25 match, so its only contribution is dense.
    qv = index.embedder.encode_query("kettlebell")
    dense = (index._vecs @ qv).astype(float)
    order = np.argsort(-dense)
    dense_pos = {int(idx): pos for pos, idx in enumerate(order)}
    b_idx = index.texts.index(next(t for t in index.texts if "zzzz" in t))
    expected = 1.0 / (60.0 + dense_pos[b_idx])
    assert abs(results[1]["score"] - round(expected, 4)) < 1e-3
