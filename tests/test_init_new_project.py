"""What `aio-sdlc init` leaves in a new user's repository."""

import argparse
import re
import subprocess

import pytest

from aio_agentic_sdlc import dag_cli
from aio_agentic_sdlc.cli import init_cmd

SKILL = "skills/aio-agentic-sdlc/SKILL.md"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q", "."], check=True)
    return tmp_path


def _init():
    init_cmd(argparse.Namespace(yes=True, platforms=None))


def _committable(project):
    listed = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=project,
        capture_output=True,
        check=True,
        encoding="utf-8",
    )
    return set(listed.stdout.splitlines())


def test_git_sees_the_durable_state_and_not_the_local_one(project):
    _init()
    workspace = project / ".aio-agentic-sdlc"
    for name in ("intention-dag.yaml", "reality-dag.yaml", "evidence.json"):
        (workspace / name).write_text("", encoding="utf-8")

    assert (workspace / "backlog.json").is_file()
    assert _committable(project) == {
        ".agents/" + SKILL,
        ".claude/" + SKILL,
        ".aio-agentic-sdlc/.gitignore",
        ".aio-agentic-sdlc/config.json",
        ".aio-agentic-sdlc/evidence.json",
        ".aio-agentic-sdlc/intention-dag.yaml",
        ".aio-agentic-sdlc/reality-dag.yaml",
    }


def test_init_keeps_the_projects_own_ignore_rules(project):
    ignore = project / ".aio-agentic-sdlc" / ".gitignore"
    ignore.parent.mkdir()
    ignore.write_text("mine\n", encoding="utf-8")

    _init()

    assert ignore.read_text(encoding="utf-8") == "mine\n"


def test_the_injected_skill_names_a_real_repository_and_real_commands(project):
    _init()
    skill = (project / ".claude" / SKILL).read_text(encoding="utf-8")

    assert skill == (project / ".agents" / SKILL).read_text(encoding="utf-8")
    assert "aio-agentic-sdlc-cli" not in skill
    named = re.findall(r"dag-tool\s+([a-z-]+)(?:\s+([a-z-]+))?`", skill)
    assert named
    for command, subcommand in named:
        found = dag_cli.cli.commands[command]
        if subcommand:
            assert subcommand in found.commands
