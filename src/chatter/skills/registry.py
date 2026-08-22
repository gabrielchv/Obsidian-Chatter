from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass
class Skill:
    name: str
    description: str
    body: str
    path: str


def load_skills(root: str | Path) -> list[Skill]:
    root = Path(root)
    skills: list[Skill] = []
    for skill_dir in sorted(root.glob("*/SKILL.md")):
        try:
            text = skill_dir.read_text(encoding="utf-8")
        except OSError:
            continue
        m = _FRONTMATTER_RE.match(text)
        if not m:
            continue
        meta = yaml.safe_load(m.group(1)) or {}
        skills.append(
            Skill(
                name=str(meta.get("name") or skill_dir.parent.name),
                description=str(meta.get("description") or ""),
                body=text[m.end() :].strip(),
                path=str(skill_dir),
            )
        )
    return skills


def select_skills(skills: list[Skill], query: str, limit: int = 3) -> list[Skill]:
    words = {w for w in _WORD_RE.findall(query.lower()) if len(w) > 2}
    scored: list[tuple[int, Skill]] = []
    for s in skills:
        hay = f"{s.name} {s.description}".lower()
        score = sum(1 for w in words if w in hay)
        if score or query.lower() in hay:
            scored.append((score, s))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [s for _, s in scored[:limit]]
