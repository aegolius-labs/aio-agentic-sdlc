"""Work that a QA finding reopens reaches the agent with the defect, and stays
open until evidence that could have caught the defect is recorded."""

import json
from datetime import datetime, timedelta

import pytest

from aio_agentic_sdlc.evidence import (
    EvidenceError,
    EvidenceEvaluator,
    EvidenceLedger,
    QADisposition,
    load_evidence_ledger,
    record_evidence,
)
from aio_agentic_sdlc.orchestrator_loop import intent_node, work_order
from tests.test_evidence import _manager, _node, _record
from tests.test_seam_b_findings import (
    AFTER,
    BEFORE,
    MAPPED_GUID,
    _document,
    _plan,
    _revert,
)

TEST_FILE = "tests/test_rounding.py"
SCHEMA_FILE = "schema.json"
RUN_URL = "https://example.test/runs/1"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".aio-agentic-sdlc").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / TEST_FILE).write_text("def test_even(): ...\n", encoding="utf-8")
    (tmp_path / SCHEMA_FILE).write_text("{}\n", encoding="utf-8")
    return tmp_path


def _ledger(project):
    return project / ".aio-agentic-sdlc" / "evidence.json"


def _reopened(project, locators=(TEST_FILE,)):
    """A node whose AC1 was met by `locators` and then reopened by a finding."""

    node = _node(MAPPED_GUID)
    references = node.intent.acceptance_criteria[0].required_evidence
    test = next(r for r in references if r.startswith("test:"))
    for locator in locators:
        level = "tested" if locator == TEST_FILE else "behaviorally_verified"
        record_evidence(
            _ledger(project),
            _manager(node),
            _record(
                node, reference=test, level=level, locator=locator, recorded_at=BEFORE
            ),
            project_root=project,
        )
    _revert(_ledger(project), _manager(node), project_root=project)
    return node, test


def _record_after(project, node, reference, locator, level="tested"):
    return record_evidence(
        _ledger(project),
        _manager(node),
        _record(
            node, reference=reference, level=level, locator=locator, recorded_at=AFTER
        ),
        project_root=project,
    )


def test_the_work_order_carries_the_requirement_and_the_defect(project):
    node, _ = _reopened(project)
    ((_, task),) = _plan(node, load_evidence_ledger(_ledger(project)))["nodes"].items()

    order = work_order(task, _manager(node))

    finding = _document()["findings"][0]
    assert f"Requirement: {node.name}" in order
    assert node.intent.acceptance_criteria[0].statement in order
    for text in (finding["title"], finding["expected"], finding["actual"]):
        assert text in order
    for step in finding["reproduction"]["steps"]:
        assert step in order
    assert "first write a test that fails because of it" in order
    assert "record it with `dag-tool evidence record`" not in order
    assert "if the code is already right and only a test is missing" in order


def test_the_qa_agent_gets_the_requirement_without_an_order_to_build(project):
    node, _ = _reopened(project)
    ((_, reopened),) = _plan(node, load_evidence_ledger(_ledger(project)))[
        "nodes"
    ].items()
    unbuilt = {"action": "investigate_intent", "canonical_intent_id": node.id}

    for task in (reopened, unbuilt):
        order = work_order(task, _manager(node), rules=False)
        assert f"Requirement: {node.name}" in order
        for instruction in ("Implement the", "Make the code", "fix the code", "Rules:"):
            assert instruction not in order
    assert _document()["findings"][0]["title"] in work_order(
        reopened, _manager(node), rules=False
    )


def test_a_defect_that_was_fixed_before_a_later_one_is_left_out(project):
    node, test = _reopened(project)
    (project / TEST_FILE).write_text("def test_half_cent(): ...\n", encoding="utf-8")
    _record_after(project, node, test, TEST_FILE)
    ledger = load_evidence_ledger(_ledger(project))
    ledger.qa_dispositions.append(
        ledger.qa_dispositions[0].model_copy(
            update={
                "source": "agentic-qa-kit:session=later;finding=f2",
                "session_id": "later",
                "finding_id": "f2",
                "title": "Negative totals crash",
                "recorded_at": datetime.fromisoformat(AFTER) + timedelta(hours=1),
            }
        )
    )
    _ledger(project).write_text(ledger.model_dump_json(), encoding="utf-8")
    ((_, task),) = _plan(node, ledger)["nodes"].items()

    order = work_order(task, _manager(node))

    assert "Negative totals crash" in order
    assert _document()["findings"][0]["title"] not in order


def test_the_task_leads_back_to_its_node(project):
    # A variance report on this task is filed under the node it names.
    node = _node(MAPPED_GUID)
    ((_, task),) = _plan(node, EvidenceLedger())["nodes"].items()

    assert task["action"] == "verify_acceptance"
    assert intent_node(_manager(node), task) is node


def test_a_task_that_only_lacks_evidence_names_no_defect(project):
    node = _node(MAPPED_GUID)
    ((_, task),) = _plan(node, EvidenceLedger())["nodes"].items()

    order = work_order(task, _manager(node))

    assert f"Requirement: {node.name}" in order
    assert "QA found defects" not in order


def test_the_unchanged_test_can_not_close_the_work_again(project):
    node, test = _reopened(project)

    with pytest.raises(EvidenceError, match="can't close AC1 yet"):
        _record_after(project, node, test, f"{TEST_FILE}::test_even")

    acceptance = EvidenceEvaluator(load_evidence_ledger(_ledger(project))).evaluate(
        node, mapped=True
    )
    assert acceptance["unverified_criteria"] == ["AC1"]


def test_the_same_run_can_not_close_the_work_again(project):
    node, test = _reopened(project, [RUN_URL])

    with pytest.raises(EvidenceError, match="can't close AC1 yet"):
        _record_after(project, node, test, RUN_URL, "behaviorally_verified")


def test_changed_line_endings_are_not_a_change(project):
    node, test = _reopened(project)
    (project / TEST_FILE).write_bytes(b"def test_even(): ...\r\n")

    with pytest.raises(EvidenceError, match="can't close AC1 yet"):
        _record_after(project, node, test, TEST_FILE)


@pytest.mark.parametrize("new_file", [False, True])
def test_a_changed_or_new_test_counts(project, new_file):
    node, test = _reopened(project)
    locator = "tests/test_half_cent.py" if new_file else TEST_FILE
    (project / locator).write_text("def test_half_cent(): ...\n", encoding="utf-8")

    _record_after(project, node, test, locator)

    records = load_evidence_ledger(_ledger(project)).records
    assert records[-1].locator == locator


def test_other_evidence_waits_for_the_test_and_may_be_unchanged(project):
    node, test = _reopened(project)
    other = f"reconciliation:intent:{node.id}"

    with pytest.raises(EvidenceError, match="can't close AC1 yet"):
        _record_after(project, node, other, SCHEMA_FILE, "structural")

    (project / TEST_FILE).write_text("def test_half_cent(): ...\n", encoding="utf-8")
    _record_after(project, node, test, TEST_FILE)
    _record_after(project, node, other, SCHEMA_FILE, "structural")

    assert _plan(node, load_evidence_ledger(_ledger(project)))["nodes"] == {}


def test_a_disposition_recorded_before_these_fields_keeps_its_digest():
    old = QADisposition(
        source="agentic-qa-kit:session=s;finding=f",
        session_id="s",
        finding_id="f",
        findings_digest="sha256:" + "0" * 64,
        title="Old",
        disposition="revert-node",
        proposed_disposition="revert-node",
        intent_id=MAPPED_GUID,
        criterion_id="AC1",
        reason="Inside intent.",
        recorded_by="qa",
        recorded_at=BEFORE,
        approved_by="Owner",
    )
    payload = EvidenceLedger(qa_dispositions=[old]).digest_payload()

    assert not {"defect", "superseded_evidence"} & set(payload["qa_dispositions"][0])
    assert "null" not in json.dumps(payload)
