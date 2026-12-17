from __future__ import annotations

from chatter.vault.chunking import chunk_markdown


def test_strips_frontmatter():
    src = "---\ntype: daily\n---\n\n# Day\n\nSome body text."
    chunks = chunk_markdown(src, "Daily/x.md")
    assert all("type: daily" not in c.text for c in chunks)
    assert any("Some body text" in c.text for c in chunks)


def test_heading_sections():
    src = "# One\n\nalpha\n\n## Two\n\nbeta gamma\n\n# Three\n\ndelta"
    chunks = chunk_markdown(src, "n.md")
    bodies = [(c.heading, c.text) for c in chunks]
    assert ("ROOT", "") not in bodies
    assert any(h == "Two" and "beta" in t for h, t in bodies)
    assert any(h == "Three" and "delta" in t for h, t in bodies)


def test_long_body_split():
    src = "# H\n\n" + " ".join(["word"] * 4000)
    chunks = chunk_markdown(src, "long.md", max_chars=400, overlap_chars=50)
    assert len(chunks) >= 2
    assert all(len(c.text) <= 500 for c in chunks)
    assert "".join(c.text for c in chunks).startswith("word")


def test_wikilinks_preserved_in_text():
    src = "# H\n\nSee [[Body Training]] and #fitness."
    chunks = chunk_markdown(src, "n.md")
    joined = "\n".join(c.text for c in chunks)
    assert "[[Body Training]]" in joined
    assert "#fitness" in joined


def test_empty_returns_nothing():
    assert chunk_markdown("", "e.md") == []


def test_overlap_at_least_as_large_as_max_chars_terminates():
    from chatter.vault.chunking import chunk_markdown

    text = "# H\n\n" + ("word " * 200)
    chunks = chunk_markdown(text, "p.md", max_chars=50, overlap_chars=100)
    assert chunks
