from __future__ import annotations

from chatter.skills.registry import load_skills, select_skills


def test_load_skills(tmp_path):
    d = tmp_path / "vault-writing"
    d.mkdir()
    (d / "SKILL.md").write_text(
        "---\nname: vault-writing\ndescription: How to write notes.\n---\n\nBody here.\n",
        encoding="utf-8",
    )
    skills = load_skills(str(tmp_path))
    assert len(skills) == 1
    assert skills[0].name == "vault-writing"
    assert "Body here." in skills[0].body


def test_select_skills_by_description(tmp_path):
    d = tmp_path / "web-research"
    d.mkdir()
    (d / "SKILL.md").write_text(
        "---\nname: web-research\ndescription: Search the web and cite sources.\n---\n\nX\n",
        encoding="utf-8",
    )
    skills = load_skills(str(tmp_path))
    picked = select_skills(skills, "please search the web for current facts")
    assert picked and picked[0].name == "web-research"
