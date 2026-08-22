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
