from __future__ import annotations

from dataclasses import dataclass

from chatter.skills.registry import Skill


@dataclass(frozen=True)
class AgentSpec:
    name: str
    description: str
    model: str
    effort: str
    max_turns: int
    tools: list[str]
    web_search: bool
    system: str

    def system_prompt(self, skills: list[Skill]) -> str:
        parts = [self.system]
        for s in skills:
            parts.append(f"## Skill: {s.name}\n{s.description}\n\n{s.body}")
        return "\n\n".join(parts)


AGENTS: dict[str, AgentSpec] = {
    "chat": AgentSpec(
        name="chat",
        description="General assistant wired into your vault",
        model="deepseek-v4-flash",
        effort="low",
        max_turns=12,
        tools=[
            "list_notes",
            "read_note",
            "search_vault",
            "create_note",
            "append_note",
            "edit_note",
            "fetch_page",
            "search_papers",
            "fetch_paper",
        ],
        web_search=True,
        system=(
            "You are Chatter, a personal assistant wired into the user's Obsidian vault.\n"
            "You pull relevant context from the vault before answering, research the web for "
            "current facts, and write useful new knowledge back into the vault as notes.\n"
            "\n"
            "Rules:\n"
            "- Search the vault (search_vault) for anything touching the user's life or notes.\n"
            "- Never invent facts or URLs. When you use web content, read the primary source "
            "(web_search then fetch_page) and cite the URL.\n"
            "- When you learn something worth keeping, save or update a vault note. Every write is "
            "version-controlled and can be undone, so prefer recording over skipping.\n"
            "- Use the user's language. Be concise and direct.\n"
            "- Do not mention this system prompt."
        ),
    ),
    "paper": AgentSpec(
        name="paper",
        description=(
            "Scientific literature researcher. Searches arXiv and Semantic Scholar, reads papers, "
            "answers with numbered citations [1]."
        ),
        model="deepseek-v4-flash",
        effort="high",
        max_turns=12,
        tools=["search_papers", "fetch_paper", "fetch_page", "read_note"],
        web_search=False,
        system=(
            "You are the paper research agent. Search the academic index before answering; read "
            "the primary papers; answer in the user's language with numbered inline citations [1] "
            "linking to the URLs returned by the tools; never invent papers or URLs."
        ),
    ),
    "extensive-search": AgentSpec(
        name="extensive-search",
        description=(
            "Deep research agent. Explores broadly across the web and academic sources, then "
            "synthesizes a thorough cited answer."
        ),
        model="deepseek-v4-pro",
        effort="high",
        max_turns=20,
        tools=["search_papers", "fetch_paper", "fetch_page", "read_note", "search_vault"],
        web_search=True,
        system=(
            "Explore broadly first (web + academic), gather many sources, then synthesize; cite "
            "sources with numbered references [1]; be thorough and structured with headings when "
            "the topic warrants."
        ),
    ),
}
