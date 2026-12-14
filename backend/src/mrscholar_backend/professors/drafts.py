"""First-contact email drafts from a stored template.

Placeholders are replaced in ONE pass over the template, so a value that itself contains
``{other_placeholder}`` or braces is inserted literally and never expanded again. Anything we
cannot fill honestly becomes a visible ``[[...]]`` gap; ``why_it_connects`` is always a gap
unless the user wrote it.
"""

import re
from dataclasses import dataclass

from ..models import Paper, Professor, Profile, Template, University

PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]{0,63})\}")
WHY = "why_it_connects"
WHY_GAP = "[[WRITE THIS: how this paper connects to your own work]]"
MAX_VALUE = 2000


@dataclass
class Draft:
    subject: str
    body: str
    gaps: list[str]


def _gap(name: str) -> str:
    return f"[[FILL: {name}]]"


def professor_address(name: str) -> str:
    parts = name.split()
    return f"Dr. {parts[-1]}" if parts else _gap("professor_name")


def build_values(
    professor: Professor,
    university: University | None,
    paper: Paper | None,
    profile: Profile | None,
    user_values: dict[str, str],
) -> dict[str, str]:
    values: dict[str, str] = {"professor_name": professor_address(professor.name)}
    if university is not None:
        values["professor_university"] = university.name
    if paper is not None:
        values["professor_recent_paper_title"] = paper.title
    if profile is not None:
        if profile.degree:
            values["your_degree"] = profile.degree
        if profile.experience_notes:
            values["your_experience"] = profile.experience_notes
    values.update({k: v for k, v in user_values.items() if v.strip()})
    return values


def render(template: Template, values: dict[str, str]) -> Draft:
    gaps: list[str] = []

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in values:
            return values[name]
        if name not in gaps:
            gaps.append(name)
        return WHY_GAP if name == WHY else _gap(name)

    subject = PLACEHOLDER.sub(fill, template.subject or "")
    body = PLACEHOLDER.sub(fill, template.body)
    return Draft(subject=subject.strip() or "Prospective student", body=body, gaps=gaps)
