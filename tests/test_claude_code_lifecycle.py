"""RUNTIME-AC2: Claude Code advances one selected task through its lifecycle.

Claude Code is the first target harness. This runs the closed-loop demo with
``runtime: claude-code`` and a stand-in ``claude`` executable on PATH. The
stand-in checks that it was started the way the adapter promises (headless,
allowed to edit files, work order on stdin), then does the scripted agent's
work. The real CLI needs a signed-in account, so it is not run here; the
same command is what a person runs with ``"runtime": "claude-code"``.

The task is selected, started, handed to the agent, and completes only once
it leaves the diff. The canonical intent the agent received is unchanged.
"""

import json
import os
import sys

from aio_agentic_sdlc import agent_runtime
from aio_agentic_sdlc.closed_loop_demo import (
    DEMO_INTENT_ID,
    REPORT_FILE,
    ClosedLoopDemo,
    intake_payload,
)
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.qa_step import QA_INSTRUCTIONS

from .test_agent_runtime import _fake_cli

FAKE_CLAUDE = """\
import json, pathlib, sys

from aio_agentic_sdlc.closed_loop_demo import scripted_agent

work_order = sys.stdin.read()
with pathlib.Path({log!r}).open("a", encoding="utf-8") as calls:
    calls.write(json.dumps({{"argv": sys.argv[1:], "stdin": work_order}}) + "\\n")
if sys.argv[1:5] != ["-p", "--permission-mode", "acceptEdits", "--disallowedTools"]:
    print("not started headless with edits allowed", file=sys.stderr)
    raise SystemExit(64)
scripted_agent(work_order, pathlib.Path.cwd())
"""


def test_claude_code_advances_one_task_through_its_lifecycle(tmp_path, monkeypatch):
    log = tmp_path / "claude-call.json"
    bin_dir = _fake_cli(tmp_path, "claude", FAKE_CLAUDE.format(log=str(log)))
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(sys.path))
    monkeypatch.setenv(agent_runtime.RUNTIME_ENV, agent_runtime.CLAUDE_CODE)
    monkeypatch.delenv(agent_runtime.COMMAND_ENV, raising=False)
    project = tmp_path / "demo"

    report = ClosedLoopDemo(
        project,
        approver="Test Reviewer",
        confirm=lambda _question: True,
        echo=lambda _line: None,
    ).run()

    calls = [json.loads(c) for c in log.read_text(encoding="utf-8").splitlines()]
    argv = list(agent_runtime.CLAUDE_CODE_COMMAND[1:])
    assert [c["argv"] for c in calls] == [argv] * 2
    # The second session is the QA agent: another agent, with the change to check.
    call, check = calls
    assert QA_INSTRUCTIONS in check["stdin"]
    assert "Requirement: Token Verifier" in check["stdin"]
    assert "You are the sdlc_orchestrator." in call["stdin"]
    assert "Requirement: Token Verifier" in call["stdin"]
    assert "Do not approve intent" in call["stdin"]

    backlog = json.loads(
        (project / ".aio-agentic-sdlc" / "backlog.json").read_text(encoding="utf-8")
    )
    (task,) = backlog["nodes"].values()
    assert task["status"] == "Completed"
    assert task["qa"]["verdict"] == "passed"
    assert task["resolution"] == "left the diff; approved by Test Reviewer"
    assert "**Status: done.**" in (project / REPORT_FILE).read_text(encoding="utf-8")
    assert report.name == REPORT_FILE

    intent = (
        DAGManager.load(str(project / ".aio-agentic-sdlc" / "intention-dag.yaml"))
        .get_node(DEMO_INTENT_ID)
        .intent
    )
    stated = intake_payload()
    assert intent.approval.state == ApprovalState.APPROVED
    assert [c.statement for c in intent.acceptance_criteria] == [
        c["statement"] for c in stated["acceptance_criteria"]
    ]
    assert [p.statement for p in intent.provenance] == [
        p["statement"] for p in stated["provenance"]
    ]
