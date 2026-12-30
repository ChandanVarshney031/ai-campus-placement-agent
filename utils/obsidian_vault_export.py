"""Markdown and Obsidian vault export formatter with YAML frontmatter and wikilinks.

Converts prep notes, weak topics, and Q&A records into portable Obsidian-ready
Markdown documents.
"""

from __future__ import annotations

from typing import Dict, List


def render_obsidian_note(
    title: str,
    body: str,
    tags: List[str] | None = None,
    related_notes: List[str] | None = None,
) -> str:
    """Render a Markdown note with YAML frontmatter and Obsidian [[wikilinks]]."""
    tag_list = [t.strip().lstrip("#") for t in (tags or []) if t.strip()]
    yaml_tags = ", ".join(tag_list)
    links = [f"[[{n.strip()}]]" for n in (related_notes or []) if n.strip()]
    related_section = ("\n\n## Related Notes\n" + "\n".join(f"- {lnk}" for lnk in links)) if links else ""
    return (
        "---\n"
        f'title: "{title.strip()}"\n'
        f"tags: [{yaml_tags}]\n"
        "---\n\n"
        f"# {title.strip()}\n\n"
        f"{body.strip()}"
        f"{related_section}\n"
    )
