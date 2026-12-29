"""Load MyAITeam Markdown agent definitions as a single source of truth."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

AUDITOR_NAMES: frozenset[str] = frozenset(
    {
        "gcp-jenny",
        "gcp-karen",
        "gcp-task-validator",
        "gcp-code-quality",
    }
)

EXCLUDED_MARKDOWN: frozenset[str] = frozenset({"README.md", "LICENSE.md", "SECURITY.md"})


@dataclass(frozen=True)
class AgentSpec:
    """Parsed persona specification loaded from a root MyAITeam Markdown file."""

    name: str
    description: str
    system_instructions: str
    role: Literal["auditor", "builder"]
    source_path: Path
    model: str | None = None


def _parse_frontmatter(block: str) -> dict[str, str]:
    """Parse YAML frontmatter, falling back to lenient key: value lines for unquoted colons."""
    try:
        loaded = yaml.safe_load(block)
        if isinstance(loaded, dict):
            return {str(k): str(v) for k, v in loaded.items() if v is not None}
    except yaml.YAMLError:
        pass

    meta: dict[str, str] = {}
    for line in block.splitlines():
        if ":" not in line or line.startswith((" ", "\t")):
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def parse_agent_markdown(path: Path) -> AgentSpec:
    """Parse YAML frontmatter and Markdown system instructions from an agent file."""
    raw = path.read_text(encoding="utf-8")
    if not raw.startswith("---\n"):
        raise ValueError(f"{path.name} is missing opening YAML frontmatter '---'")

    parts = raw.split("\n---\n", 1)
    if len(parts) != 2:
        raise ValueError(f"{path.name} is missing closing YAML frontmatter '---'")

    meta = _parse_frontmatter(parts[0][4:])
    name = str(meta.get("name") or path.stem).strip()
    description = str(meta.get("description") or "").strip()
    body = parts[1].strip()
    if not description:
        raise ValueError(f"{path.name} has an empty description in frontmatter")
    if not body:
        raise ValueError(f"{path.name} has empty system instructions")

    role: Literal["auditor", "builder"] = "auditor" if name in AUDITOR_NAMES else "builder"
    return AgentSpec(
        name=name,
        description=description,
        system_instructions=body,
        role=role,
        source_path=path,
        model=None,
    )


def load_agent_specs(root: Path | None = None) -> dict[str, AgentSpec]:
    """Load all root-level agent Markdown definitions keyed by agent name."""
    base = root or REPO_ROOT
    specs: dict[str, AgentSpec] = {}
    for md_file in sorted(base.glob("*.md")):
        if md_file.name in EXCLUDED_MARKDOWN:
            continue
        spec = parse_agent_markdown(md_file)
        specs[spec.name] = spec
    return specs
