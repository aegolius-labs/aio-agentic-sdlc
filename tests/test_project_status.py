"""What a person sees between setup and accepted work (`aio-sdlc status`)."""

import json
import sys

import pytest

from aio_agentic_sdlc import agent_runtime, core
from aio_agentic_sdlc.closed_loop_demo import intake_payload
from aio_agentic_sdlc.install_check import render_doctor, run_doctor
from aio_agentic_sdlc.project_status import project_status, render_project_status
from tests.accepted_project import run
from tests.seen import seen

NODE_ID = "44444444-4444-4444-8444-444444444444"
INTENTION = ".aio-agentic-sdlc/intention-dag.yaml"
REALITY = ".aio-agentic-sdlc/reality-dag.yaml"
DECISIONS = ".aio-agentic-sdlc/changes/decisions.json"
DAGS = ("--intention", INTENTION, "--reality", REALITY)


def _step(project):
    """Return the first open step, as the person reads it."""

    return project_status(project)["next"][0]


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.js").write_text("export class Other {}\n", encoding="utf-8")
    return root


def _intent(root):
    payload = root.parent / "intent.json"
    payload.write_text(json.dumps(intake_payload()), encoding="utf-8")
    return str(payload)


def _dag(root, *args):
    return run(root, *args, module="dag_cli")


def _approved(root):
    run(root, "setup", "--host", "claude-code", "--delivered-when", "merge")
    file = ("--file", INTENTION, "--node-id", NODE_ID)
    _dag(
        root,
        *("intent", "create-node", *file, "--type", "component"),
        *("--name", "Slug Maker", "--description", "Makes slugs."),
        *("--payload-file", _intent(root)),
    )
    assert _step(root)["names"] == ["Slug Maker"]
    assert "approve or reject" in _step(root)["text"]
    _dag(
        root,
        *("intent", "decide", *file, "--state", "approved", "--decided-by", "T"),
        *("--rationale", "Yes.", "--expected-revision", "1"),
        *seen(root / INTENTION, NODE_ID),
    )


def _authorized(root):
    _approved(root)
    assert "generate-reality" in _step(root)["command"]
    _dag(root, "generate-reality", "--dir", ".", "--system", "p", "--output", REALITY)
    assert "really missing" in _step(root)["text"]
    _dag(
        root,
        *("triage-decide", *DAGS, "--subject-key", f"intent:{NODE_ID}"),
        *("--classification", "missing_implementation", "--rationale", "No."),
        *("--evidence", "src/", "--decided-by", "T"),
    )


def test_status_leads_from_an_empty_folder_to_the_first_apply(project):
    assert "aio-sdlc setup" in run(project, "status")
    assert not (project / ".aio-agentic-sdlc").exists()

    _authorized(project)

    assert (project / DECISIONS).is_file()
    assert _step(project)["command"] == "aio-sdlc apply"
    assert json.loads(run(project, "status", "--format", "json"))["open"] == 1


def test_every_command_finds_the_recorded_decisions(project):
    _authorized(project)

    plan = run(project, "plan")
    assert f"Using the triage decisions in {DECISIONS}." in plan
    assert "Build Component 'Slug Maker'" in plan
    assert "Implementation authorized: yes" in _dag(project, "triage", *DAGS)
    from aio_agentic_sdlc.mcp_server import triage_reconciliation_drift

    report = json.loads(triage_reconciliation_drift(str(project)))
    assert report["summary"]["actionable_implementation"] == 1


def test_a_failed_run_leaves_the_task_ready(project, monkeypatch):
    _authorized(project)
    config = project / ".aio-agentic-sdlc" / "config.json"
    settings = json.loads(config.read_text(encoding="utf-8"))
    settings |= {
        "runtime": "command",
        "runtime_command": [sys.executable, "-c", "raise SystemExit(3)"],
    }
    config.write_text(json.dumps(settings), encoding="utf-8")

    assert "exited with 3" in run(project, "apply", expect=1)

    monkeypatch.chdir(project)
    (name,) = core.load_backlog()["nodes"]
    assert core.load_backlog()["nodes"][name]["status"] == "New"
    assert core.get_next_item()[0]["name"] == name

    # The requirement's name alone is enough.
    run(project, "block", "Slug Maker", "Waiting for a key")
    held = run(project, "status")
    assert "is on hold. Waiting for a key" in held and "aio-sdlc apply" not in held
    run(project, "unblock", "Slug Maker", "Waiting for a key")
    assert not core.load_backlog()["nodes"][name]["blockers"]


def test_a_missing_builder_is_said_before_the_first_apply(project, monkeypatch):
    monkeypatch.delenv("AIO_SDLC_RUNTIME", raising=False)
    monkeypatch.setattr(agent_runtime, "_antigravity_installed", lambda: False)
    run(project, "init", "--yes")

    report = render_project_status(project_status(project))
    assert "No agent runtime is configured" in report
    doctor = render_doctor(run_doctor(project, mcp=False))
    assert "warn builder: No agent runtime is configured" in doctor
    assert "All checks passed" not in doctor

    run(project, "setup", "--host", "codex")
    assert "ok   builder: codex builds the work" in render_doctor(
        run_doctor(project, mcp=False)
    )
    run(project, "setup", "--host", "claude-code")
    assert "codex builds the work" in render_doctor(run_doctor(project, mcp=False))


def test_two_requirements_with_one_name_need_the_full_name(project, monkeypatch):
    run(project, "init", "--yes")
    monkeypatch.chdir(project)
    names = [f"Build Component 'Twin' [{digit * 8}-{NODE_ID[9:]}]" for digit in "12"]
    for name in names:
        core.add_item(name, 1, 1, "Reconciliation", description="x")

    assert names[0] in run(project, "block", "Twin", "why", expect=1)
    run(project, "block", names[0], "why")
