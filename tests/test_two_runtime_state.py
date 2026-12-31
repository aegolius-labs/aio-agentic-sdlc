"""RUNTIME-AC2: one project's state works under two different runtimes.

A project has two authorized requirements. One ``aio-sdlc apply`` runs on the
``claude-code`` runtime and the next on the ``command`` runtime, configured
for another harness's CLI. Each must pick up the state the other left and
take the next task, in either order, with the same resulting state. Stand-in
CLIs replace the real ones, which need signed-in accounts.
"""

import json
import os
import subprocess
import sys

import pytest

from aio_agentic_sdlc import agent_runtime
from aio_agentic_sdlc.closed_loop_demo import _now, intake_payload
from aio_agentic_sdlc.orchestrator_loop import AWAITING_EVIDENCE
from aio_agentic_sdlc.qa_step import QA_INSTRUCTIONS
from tests.seen import seen

from .test_agent_runtime import _fake_cli

STATE = ".aio-agentic-sdlc"
INTENTION = f"{STATE}/intention-dag.yaml"
REALITY = f"{STATE}/reality-dag.yaml"
DECISIONS = f"{STATE}/changes/decisions.json"
REQUIREMENTS = {
    "11111111-1111-4111-8111-111111111111": "Token Verifier",
    "22222222-2222-4222-8222-222222222222": "Session Expiry",
}
FAKE_AGENT = """\
import json, pathlib, sys

order = sys.stdin.read()
if {qa!r} in order:
    print("QA PASSED\\nThe stand-in checked nothing.")
    raise SystemExit
call = {{"harness": {name!r}, "argv": sys.argv[1:], "work_order": order}}
with pathlib.Path({log!r}).open("a", encoding="utf-8") as log:
    log.write(json.dumps(call) + "\\n")
"""
RUNTIMES = {
    "claude": {agent_runtime.RUNTIME_ENV: agent_runtime.CLAUDE_CODE},
    "codex": {
        agent_runtime.RUNTIME_ENV: agent_runtime.COMMAND,
        agent_runtime.COMMAND_ENV: "codex exec -",
    },
}


class Project:
    def __init__(self, root):
        self.root = root / "project"
        self.root.mkdir(parents=True)
        self.log = root / "calls.jsonl"
        for name in RUNTIMES:
            bin_dir = _fake_cli(
                root,
                name,
                FAKE_AGENT.format(name=name, log=str(self.log), qa=QA_INSTRUCTIONS),
            )
        self.path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
        self._authorize_two_requirements()

    def run(self, module, *args, runtime=None):
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in (agent_runtime.RUNTIME_ENV, agent_runtime.COMMAND_ENV)
        }
        env.update(RUNTIMES[runtime] if runtime else {}, PATH=self.path)
        result = subprocess.run(
            [sys.executable, "-m", f"aio_agentic_sdlc.{module}", *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            encoding="utf-8",
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        assert result.returncode == 0, result.stderr or result.stdout
        return result.stdout

    def _authorize_two_requirements(self):
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text('"""App."""\n', encoding="utf-8")
        self.run("cli", "init", "--yes", "--empty")
        changes = self.root / STATE / "changes"
        changes.mkdir(exist_ok=True)
        (changes / "intent.json").write_text(
            json.dumps(intake_payload()), encoding="utf-8"
        )
        for node_id, name in REQUIREMENTS.items():
            self.run(
                "dag_cli", "intent", "create-node", "--file", INTENTION,
                "--dag-name", "Two runtimes", "--node-id", node_id,
                "--type", "component", "--name", name, "--domain", "security",
                "--payload-file", f"{STATE}/changes/intent.json",
            )  # fmt: skip
            self.run(
                "dag_cli", "intent", "decide", "--file", INTENTION,
                "--node-id", node_id, "--state", "approved",
                "--decided-by", "Test Reviewer", "--decided-at", _now(),
                "--rationale", "Wanted.", "--expected-revision", "1",
                *seen(self.root / INTENTION, node_id),
            )  # fmt: skip
        self.run(
            "dag_cli", "generate-reality", "--dir", ".",
            "--system", "Two runtimes", "--output", REALITY,
        )  # fmt: skip
        for node_id in REQUIREMENTS:
            self.run(
                "dag_cli", "triage-decide", "--intention", INTENTION,
                "--reality", REALITY, "--decisions", DECISIONS,
                "--subject-key", f"intent:{node_id}",
                "--classification", "missing_implementation",
                "--rationale", "Nothing implements it.", "--evidence", "src",
                "--decided-by", "Test Reviewer", "--decided-at", _now(),
            )  # fmt: skip

    def apply(self, runtime):
        return self.run("cli", "apply", "--decisions", DECISIONS, runtime=runtime)

    def canonical_files(self):
        return {
            name: (self.root / name).read_bytes()
            for name in (INTENTION, REALITY, DECISIONS)
        }

    def tasks(self):
        backlog = json.loads(
            (self.root / STATE / "backlog.json").read_text(encoding="utf-8")
        )
        return {
            node["canonical_intent_id"]: (node["status"], node["blockers"])
            for node in backlog["nodes"].values()
            if node.get("canonical_intent_id") in REQUIREMENTS
        }

    def calls(self):
        lines = self.log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]


@pytest.mark.parametrize("order", [("claude", "codex"), ("codex", "claude")])
def test_two_runtimes_share_one_project_state(tmp_path, order):
    project = Project(tmp_path)
    before = project.canonical_files()

    project.apply(order[0])
    after_first = project.tasks()
    project.apply(order[1])
    after_second = project.tasks()

    awaiting = ("Blocked", [AWAITING_EVIDENCE])
    started = [node for node, state in after_first.items() if state == awaiting]
    assert len(started) == 1, after_first
    assert after_first[({*REQUIREMENTS} - {*started}).pop()] == ("New", [])
    # The second runtime kept the first one's task and took the other.
    assert after_second == dict.fromkeys(REQUIREMENTS, awaiting)

    calls = project.calls()
    assert [call["harness"] for call in calls] == list(order)
    argv = {call["harness"]: call["argv"] for call in calls}
    assert argv == {
        "claude": list(agent_runtime.CLAUDE_CODE_COMMAND[1:]),
        "codex": ["exec", "-"],
    }
    # Same work-order contract whichever harness receives it.
    first, second = (call["work_order"] for call in calls)
    done = REQUIREMENTS[started[0]]
    left = next(name for name in REQUIREMENTS.values() if name != done)
    assert f"Requirement: {done}" in first
    assert (
        first.replace(done, left).replace(
            started[0], ({*REQUIREMENTS} - {*started}).pop()
        )
        == second
    )
    # No runtime touches intent, observation or the owner's decisions.
    assert project.canonical_files() == before

    # Nothing is left to hand out, whichever runtime asks.
    for runtime in order:
        assert "no triage-authorized work" in project.apply(runtime)
    assert len(project.calls()) == 2
