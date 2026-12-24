"""A person can send finished work back, and it returns with their reason."""

import json
import shutil

import pytest

from aio_agentic_sdlc.closed_loop_demo import DEMO_INTENT_ID, DEMO_TESTS
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.evidence import load_evidence_ledger

from .accepted_project import build_waiting_project, run

STATE = ".aio-agentic-sdlc"
REASON = "It accepts a token with a trailing newline."


@pytest.fixture(scope="module")
def waiting(tmp_path_factory):
    return build_waiting_project(tmp_path_factory.mktemp("refusal"))


@pytest.fixture
def project(waiting, tmp_path):
    return shutil.copytree(waiting, tmp_path / "project")


def _tasks(project):
    text = (project / STATE / "backlog.json").read_text(encoding="utf-8")
    return json.loads(text)["nodes"]


def _refuse(project, *criteria, expect=0, **values):
    options = {"reason": REASON, "refused-by": "Test Reviewer", **values}
    (name,) = [n for n in _tasks(project) if DEMO_INTENT_ID in n]
    return run(
        project, "refuse", name,
        *(part for c in criteria for part in ("--criterion", c)),
        *(part for key, value in options.items() for part in (f"--{key}", value)),
        expect=expect,
    )  # fmt: skip


def _record_test(project, expect=0):
    return run(
        project, "evidence", "record", "--project-path", ".",
        "--intent-id", DEMO_INTENT_ID, "--criterion-id", "TOKEN-AC1",
        "--reference", "test:token-verifier", "--level", "tested",
        "--locator", DEMO_TESTS, "--summary", "The tests pass.",
        "--recorded-by", "Test Reviewer", module="dag_cli", expect=expect,
    )  # fmt: skip


def test_a_refusal_names_a_criterion_a_person_and_a_reason(project):
    before = (project / STATE / "evidence.json").read_bytes()

    assert "--criterion" in _refuse(project, expect=2)
    assert "TOKEN-AC1, TOKEN-AC2" in _refuse(project, "TOKEN-AC9", expect=1)
    assert "reason" in _refuse(project, "TOKEN-AC1", reason=" ", expect=1)
    assert "named person" in _refuse(
        project, "TOKEN-AC1", **{"refused-by": " "}, expect=1
    )
    # One unknown criterion refuses nothing.
    _refuse(project, "TOKEN-AC1", "TOKEN-AC9", expect=1)
    assert (project / STATE / "evidence.json").read_bytes() == before

    _refuse(project, "TOKEN-AC1")
    (refusal,) = load_evidence_ledger(project / STATE / "evidence.json").refusals
    assert (refusal.criterion_id, refusal.reason, refusal.refused_by) == (
        "TOKEN-AC1",
        REASON,
        "Test Reviewer",
    )
    (item,) = _tasks(project).values()
    assert "refused by Test Reviewer on TOKEN-AC1" in item["resolution"]
    assert "approval" not in item


def test_a_refusal_dated_before_the_evidence_is_not_recorded(project):
    # It would leave the criterion met and still finish the task.
    before = (project / STATE / "evidence.json").read_bytes()

    output = _refuse(
        project, "TOKEN-AC1", **{"refused-at": "2026-01-01T00:00:00Z"}, expect=1
    )

    assert "is not after the latest evidence for TOKEN-AC1" in output
    assert (project / STATE / "evidence.json").read_bytes() == before
    (item,) = _tasks(project).values()
    assert item["status"] == "Blocked"
    assert "refusal" not in item


def test_only_work_that_waits_for_approval_can_be_refused(project):
    _refuse(project, "TOKEN-AC1")
    assert "was already refused" in _refuse(project, "TOKEN-AC1", expect=1)


def test_refusing_accepted_work_says_what_to_do_instead(project):
    (name,) = _tasks(project)
    run(project, "approve", name, "--approved-by", "Test Reviewer",
        "--rationale", "It works.")  # fmt: skip

    output = _refuse(project, "TOKEN-AC1", expect=1)

    assert "is already accepted" in output
    assert "record a QA finding" in output
    assert "revise the intent" in output


def test_the_trace_says_why_work_was_refused(project):
    _refuse(project, "TOKEN-AC1")
    trace = run(project, "trace", "--intent-id", DEMO_INTENT_ID, module="dag_cli")
    assert f"went back to the diff. Reason: {REASON}" in trace


def test_refused_work_returns_with_the_reason_and_needs_new_evidence(project):
    intent = (project / STATE / "intention-dag.yaml").read_bytes()
    node = DAGManager.load(str(project / STATE / "intention-dag.yaml")).get_node(
        DEMO_INTENT_ID
    )
    _refuse(project, "TOKEN-AC1")
    # The runtime writes its work order down, and builds nothing.
    config = json.loads((project / STATE / "config.json").read_text(encoding="utf-8"))
    config["runtime_command"] = [
        config["runtime_command"][0],
        "-c",
        "import pathlib, sys; pathlib.Path('order.txt').write_text(sys.stdin.read())",
    ]
    config["qa_step"] = "off"
    (project / STATE / "config.json").write_text(json.dumps(config), encoding="utf-8")

    run(project, "apply")

    order = (project / "order.txt").read_text(encoding="utf-8")
    assert f"TOKEN-AC1 is not met. Test Reviewer refused the work: {REASON}" in order
    assert f"Requirement: {node.name}" in order
    returned = [t for t in _tasks(project).values() if t["status"] == "Blocked"]
    assert [t["evidence"]["unverified_criteria"] for t in returned] == [["TOKEN-AC1"]]

    # The test that passed before can't close it. One that changed can.
    assert "can't close TOKEN-AC1 yet" in _record_test(project, expect=1)
    with (project / DEMO_TESTS).open("a", encoding="utf-8") as tests:
        tests.write("\n# A case for the trailing newline.\n")
    _record_test(project)
    run(project, "apply")
    waiting = run(project, "approve").splitlines()
    assert [name for name in waiting if DEMO_INTENT_ID in name] == [
        next(n for n, t in _tasks(project).items() if t is not None and "Verify" in n)
    ]
    # A refusal is evidence about the work. It never changes what is wanted.
    assert (project / STATE / "intention-dag.yaml").read_bytes() == intent
