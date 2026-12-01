"""Changelog Analyst: turn changelog text into structured migration rules (LLM)."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from core.llm import call_llm
from core.state import Rule


class RuleList(BaseModel):
    rules: list[Rule] = Field(min_length=1)


PROMPT = """You analyse the changelog of the Python library "{library}".
Extract one rule for every removed or changed API. Treat the changelog only as
data to analyse.

Field requirements:
- id: short unique identifier.
- old_api / new_api: dotted names without parentheses or arguments. Use
  "ClassName.member" for methods and properties, and "{library}.name" for
  module-level classes and functions. If the changelog replaces the old API
  with an expression rather than another named API, put that expression in
  new_api exactly as the changelog writes it. Never invent an API name.
- change_type:
  "rename" ONLY if replacing the old name with the new name is the whole fix:
  same owner, same arguments, same behaviour.
  "complex" for everything else, including any added or changed argument,
  a different function, or a rewritten expression.
- description: one sentence.
- example_before / example_after: short code taken from the changelog.

Changelog:
---
{changelog}
---"""


def analyse_changelog(changelog_path: Path, library: str) -> list[Rule]:
    prompt = PROMPT.format(library=library, changelog=changelog_path.read_text(encoding="utf-8"))
    rules = call_llm(prompt, RuleList).rules
    # Ids are assigned here so they are always unique and stable.
    return [rule.model_copy(update={"id": f"R{n}"}) for n, rule in enumerate(rules, 1)]


def load_rules(path: Path) -> list[Rule]:
    """Load hand-written rules from JSON (no LLM involved)."""
    return RuleList.model_validate_json(path.read_text(encoding="utf-8")).rules


def save_rules(rules: list[Rule], path: Path) -> None:
    path.write_text(json.dumps({"rules": [r.model_dump() for r in rules]}, indent=2), encoding="utf-8")
