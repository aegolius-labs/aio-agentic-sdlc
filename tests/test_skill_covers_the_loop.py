"""The shared skill must name every command that takes a requirement to done.

An agent that has the skill follows it instead of the getting-started guide, so
a command missing from the skill is a step the agent never takes.
"""

import re
from pathlib import Path

import click

from aio_agentic_sdlc import cli as backlog_cli
from aio_agentic_sdlc.dag_cli import cli as dag_cli

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "aio-agentic-sdlc" / "skills" / "manage-sdlc"
SKILL_TEXT = "\n".join(
    path.read_text(encoding="utf-8") for path in sorted(SKILL.rglob("*.md"))
)
GUIDE = (ROOT / "doc" / "getting-started.md").read_text(encoding="utf-8")
COMMAND = re.compile(r"\b(dag-tool|aio-sdlc) ([a-z][a-z-]*)(?: ([a-z][a-z-]*))?")
# Setting a project up comes before the skill's workflow.
SETUP = {
    ("aio-sdlc", "init"),
    ("aio-sdlc", "setup"),
    ("dag-tool", "doctor"),
    ("dag-tool", "demo"),
}


def _resolve(tool, first, second):
    """Return the command path the text names, or None when it is not one."""

    if tool == "aio-sdlc":
        return (tool, first) if f'"{first}"' in _BACKLOG_SOURCE else None
    command = dag_cli.commands.get(first)
    if command is None:
        return None
    if isinstance(command, click.Group):
        return (tool, first, second) if second in command.commands else None
    return (tool, first)


_BACKLOG_SOURCE = Path(backlog_cli.__file__).read_text(encoding="utf-8")


def _commands(text):
    return [
        (match.group(0), _resolve(*match.groups())) for match in COMMAND.finditer(text)
    ]


def test_the_skill_names_every_command_in_the_first_requirement_guide():
    guide = {path for _, path in _commands(GUIDE) if path} - SETUP
    skill = {path for _, path in _commands(SKILL_TEXT) if path}

    assert ("aio-sdlc", "apply") in guide
    assert ("dag-tool", "triage-decide") in guide
    assert guide - skill == set()


def test_every_command_in_the_skill_exists():
    unknown = [text for text, path in _commands(SKILL_TEXT) if path is None]

    assert unknown == []


def test_every_reference_file_is_reachable_from_the_skill():
    for path in SKILL.rglob("references/**/*.md"):
        assert path.name in SKILL_TEXT, path


def test_a_reopened_task_is_handed_over_with_its_finding():
    federation = (SKILL / "references" / "federation.md").read_text(encoding="utf-8")

    assert "fails on the reported defect" in " ".join(federation.split())
