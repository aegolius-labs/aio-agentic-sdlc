"""A real project whose one requirement is built, proven and ready to accept."""

import os
import subprocess
import sys

from aio_agentic_sdlc import agent_runtime
from aio_agentic_sdlc.closed_loop_demo import ClosedLoopDemo, DemoError

LAST_GATE = "approve the finished work"


def git(root, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    return subprocess.run(
        ["git", *identity, *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def build_waiting_project(root):
    """Run the closed-loop demo up to the gate where a person accepts the work."""

    project = root / "project"
    shown = []
    demo = ClosedLoopDemo(
        project,
        approver="Test Reviewer",
        confirm=lambda _question: not any(LAST_GATE in line for line in shown),
        echo=shown.append,
    )
    try:
        demo.run()
    except DemoError as error:
        assert LAST_GATE in str(error), error
    git(project, "init", "-q")
    git(project, "add", "-A")
    git(project, "commit", "-qm", "build the requirement")
    return project


def run(project, *args, module="cli", expect=0):
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in (agent_runtime.RUNTIME_ENV, agent_runtime.COMMAND_ENV)
    }
    result = subprocess.run(
        [sys.executable, "-m", f"aio_agentic_sdlc.{module}", *args],
        cwd=project,
        env=env,
        capture_output=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode == expect, output
    return output
