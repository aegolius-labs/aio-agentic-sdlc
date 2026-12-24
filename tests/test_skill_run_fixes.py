"""What the first real-model run of the shared skill got wrong (2026-12-24)."""

import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from aio_agentic_sdlc import core, orchestrator_loop
from aio_agentic_sdlc.audit_time import AuditTimeError, audit_time
from aio_agentic_sdlc.closed_loop_demo import intake_payload
from aio_agentic_sdlc.core import AWAITING_APPROVAL
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.mcp_server import create_intent_node
from aio_agentic_sdlc.orchestrator_loop import AWAITING_EVIDENCE, NO_CHANGES
from aio_agentic_sdlc.traceability import build_trace, render_trace_markdown

from .test_agent_runtime import _fake_cli
from .test_two_runtime_state import INTENTION, REQUIREMENTS, STATE, Project

NODE_ID = next(iter(REQUIREMENTS))


def _git(root, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.test"]
    subprocess.run(["git", *identity, *args], cwd=root, check=True, capture_output=True)


# Times


def test_a_missing_time_is_now():
    before = datetime.now(timezone.utc)
    assert before <= audit_time(None, "--decided-at") <= datetime.now(timezone.utc)


def test_a_past_time_is_kept_and_a_future_one_is_refused():
    assert audit_time("2026-01-15T12:00:00Z", "x").year == 2026
    later = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    with pytest.raises(AuditTimeError, match="--decided-at is in the future"):
        audit_time(later, "--decided-at")


@pytest.mark.parametrize("value", ["soon", "2026-01-15T12:00:00"])
def test_an_unusable_time_is_refused(value):
    with pytest.raises(AuditTimeError):
        audit_time(value, "x")


def test_the_decision_is_stamped_without_a_time(tmp_path):
    project = Project(tmp_path)
    before = datetime.now(timezone.utc)
    project.run(
        "dag_cli", "intent", "decide", "--file", INTENTION, "--node-id", NODE_ID,
        "--state", "rejected", "--decided-by", "Test Reviewer",
        "--rationale", "Not now.", "--expected-revision", "2",
    )  # fmt: skip

    node = DAGManager.load(str(project.root / INTENTION)).get_node(NODE_ID)
    assert before <= node.intent.revision_history[-1].recorded_at


# An agent that changed nothing


def _blockers(project):
    return [blockers for _, blockers in project.tasks().values() if blockers]


def test_apply_says_when_the_agent_changed_nothing(tmp_path):
    project = Project(tmp_path)
    _git(project.root, "init", "-q")
    _git(project.root, "add", "src")
    _git(project.root, "commit", "-qm", "init")

    output = project.apply("claude")

    assert "without changing any project file" in output
    assert _blockers(project) == [[NO_CHANGES]]


def test_apply_reports_a_build_when_a_file_changed(tmp_path):
    project = Project(tmp_path)
    _git(project.root, "init", "-q")
    _git(project.root, "add", "src")
    _git(project.root, "commit", "-qm", "init")
    _fake_cli(
        tmp_path,
        "claude",
        "import pathlib\npathlib.Path('src/new.py').write_text('')\n"
        "print('QA PASSED')",
    )

    output = project.apply("claude")

    assert "awaiting evidence" in output
    assert _blockers(project) == [[AWAITING_EVIDENCE]]


def test_the_fingerprint_sees_every_kind_of_change(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    fingerprint = orchestrator_loop.project_fingerprint
    assert fingerprint() is None

    (tmp_path / "a.py").write_text("1\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "a.py")
    _git(tmp_path, "commit", "-qm", "init")
    seen = {fingerprint()}
    (tmp_path / STATE).mkdir()
    (tmp_path / STATE / "backlog.json").write_text("{}", encoding="utf-8")
    assert {fingerprint()} == seen

    (tmp_path / "a.py").write_text("2\n", encoding="utf-8")
    seen.add(fingerprint())
    (tmp_path / "b.py").write_text("1\n", encoding="utf-8")
    seen.add(fingerprint())
    (tmp_path / "b.py").write_text("2\n", encoding="utf-8")
    seen.add(fingerprint())
    _git(tmp_path, "add", "a.py", "b.py")
    _git(tmp_path, "commit", "-qm", "more")
    seen.add(fingerprint())
    assert len(seen) == 5


# The rest


def test_trace_waits_for_the_person(tmp_path):
    trace = build_trace(Project(tmp_path).root, NODE_ID)
    trace["done"] = True
    trace["tasks"] = [
        {"name": "t", "status": "Blocked", "resolution": None, "blockers": []}
    ]
    assert "**Status: done.**" in render_trace_markdown(trace)

    trace["tasks"][0]["blockers"] = [AWAITING_APPROVAL]
    report = render_trace_markdown(trace)
    assert "waiting for a person to accept it" in report
    assert "**Status: done.**" not in report


def test_the_first_node_creates_the_dag_over_mcp(tmp_path):
    (tmp_path / STATE).mkdir()

    result = create_intent_node(
        node_id=NODE_ID,
        node_type="component",
        name="Token Verifier",
        payload_json=json.dumps(intake_payload()),
        domain=None,
        description=None,
        project_path=str(tmp_path),
    )

    assert "created" in result
    dag = DAGManager.load(str(tmp_path / INTENTION))
    assert dag.metadata.name == tmp_path.name
    assert dag.get_node(NODE_ID).name == "Token Verifier"


def test_a_blocker_is_removed_by_its_label_and_a_wrong_one_is_refused(tmp_path):
    (tmp_path / STATE).mkdir()
    project = str(tmp_path)
    core.add_item("t", 3, 2, "Feature", "a task", project_path=project)
    core.add_blocker("t", NO_CHANGES, project)
    core.add_blocker("t", "needs a key", project)

    with pytest.raises(core.BacklogOperationError, match="No changes.*needs a key"):
        core.remove_blocker("t", "No change", project)
    core.remove_blocker("t", "No changes", project)
    item = core.load_backlog(project)["nodes"]["t"]
    assert item["blockers"] == ["needs a key"]
    core.remove_blocker("t", "needs a key", project)
    assert core.load_backlog(project)["nodes"]["t"]["status"] == "New"


def test_a_label_does_not_bypass_the_approval_gate(tmp_path):
    (tmp_path / STATE).mkdir()
    project = str(tmp_path)
    core.add_item("t", 3, 2, "Feature", "a task", project_path=project)
    core.add_blocker("t", AWAITING_APPROVAL, project)

    with pytest.raises(core.BacklogOperationError, match="awaiting approval"):
        core.remove_blocker("t", "Awaiting approval", project)
