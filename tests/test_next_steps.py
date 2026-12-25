"""`apply` says what to do next, also when there is nothing to build."""

import json
import shutil

import pytest

from aio_agentic_sdlc.closed_loop_demo import DEMO_INTENT_ID
from aio_agentic_sdlc.dag_manager import DAGManager

from .accepted_project import build_waiting_project, run


def test_apply_without_a_requirement_says_how_to_start(tmp_path):
    run(tmp_path, "init", "--yes")

    said = run(tmp_path, "apply", expect=1)

    assert said.count("no requirement yet") == 1
    assert "no requirement yet" in run(tmp_path, "plan", expect=1)
    assert "dag-tool intent create-node" in said


@pytest.fixture(scope="module")
def waiting(tmp_path_factory):
    return build_waiting_project(tmp_path_factory.mktemp("next-steps"))


@pytest.fixture
def project(waiting, tmp_path):
    return shutil.copytree(waiting, tmp_path / "project")


def _dag_tool(project, *args):
    return run(project, *args, module="dag_cli")


def _generate_reality(project):
    _dag_tool(
        project, "generate-reality", "--dir", ".", "--system", "Demo",
        "--output", ".aio-agentic-sdlc/reality-dag.yaml",
    )  # fmt: skip


def test_the_advice_after_a_lost_mapping_works_in_the_order_given(project):
    """The code has another name than the requirement, so no name match helps."""

    source = project / "src/demo_app/tokens.py"
    lines = source.read_text(encoding="utf-8").splitlines(keepends=True)
    source.write_text(
        "".join(line for line in lines if "aio-sdlc-" not in line), encoding="utf-8"
    )
    name = run(project, "approve").splitlines()[0]
    approve = ("approve", name, "--approved-by", "Test Reviewer", "--rationale", "ok")
    advice = run(project, *approve, expect=1)
    steps = [
        "dag-tool generate-reality", "dag-tool mapping review",
        "dag-tool mapping approve", "dag-tool generate-reality", "aio-sdlc apply",
    ]  # fmt: skip
    position = -1
    for step in steps:
        position = advice.index(step, position + 1)

    _generate_reality(project)
    reality = DAGManager.load(str(project / ".aio-agentic-sdlc/reality-dag.yaml"))
    (code,) = (n.id for n in reality.nodes.values() if n.name == "verify_token")
    review = json.loads(
        _dag_tool(
            project, "mapping", "review", "--project-path", ".",
            "--intent-id", DEMO_INTENT_ID, "--format", "json",
            "--candidate-reality-id", code,
        )
    )  # fmt: skip
    _dag_tool(
        project, "mapping", "approve", "--project-path", ".",
        "--intent-id", DEMO_INTENT_ID, "--approved-by", "Test Reviewer",
        "--candidate-reality-id", code,
        "--selection-mode", "explicit_observed_guid",
        "--evidence-digest", review["evidence_digest"], "--rationale", "Same code.",
    )  # fmt: skip
    _generate_reality(project)
    run(project, "apply")
    assert "Completed" in run(project, *approve)


def test_approve_says_when_the_mapped_code_changed_since(project):
    assert "The code changed since" not in run(project, "approve")
    source = project / "src/demo_app/tokens.py"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace("    return ", "    return not ", 1), "utf-8")

    listed = run(project, "approve")

    assert "The code changed since" in listed
    assert f"receipt review --project-path . --intent-id {DEMO_INTENT_ID}" in listed


def test_plan_says_which_work_apply_would_take(project):
    ledger = project / ".aio-agentic-sdlc/evidence.json"
    ledger.unlink()
    said = run(project, "plan")
    assert '"implementation_authorized": true' in said
    assert "would take" not in said

    source = project / "src/demo_app/tokens.py"
    source.unlink()
    _generate_reality(project)
    said = run(project, "plan")
    assert '"implementation_authorized": false' in said
    assert "would take 0 of these 1 task(s)" in said


def test_apply_says_when_everything_is_done(waiting):
    listed = run(waiting, "approve")
    name = next(line for line in listed.splitlines() if not line.startswith(" "))
    run(
        waiting, "approve", name, "--approved-by", "Test Reviewer",
        "--rationale", "It works.",
    )  # fmt: skip

    assert "nothing is left to build" in run(waiting, "apply")
