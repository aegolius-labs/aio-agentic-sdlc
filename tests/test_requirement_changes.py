"""A changed requirement needs a new decision and new evidence."""

import json

import pytest

from aio_agentic_sdlc import core
from aio_agentic_sdlc.dag_manager import DAGManager, DAGValidationError
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Metadata, Node, NodeType
from aio_agentic_sdlc.evidence import (
    EvidenceError,
    EvidenceEvaluator,
    EvidenceLedger,
    EvidenceRecord,
    load_evidence_ledger,
    record_evidence,
)
from aio_agentic_sdlc.intent_ir import IntentIR
from aio_agentic_sdlc.intent_store import (
    IntentStoreError,
    create_intent_node_file,
    decide_intent_file,
    update_intent_file,
)

NODE_ID = "11111111-1111-4111-8111-11111111111a"
OTHER_ID = "22222222-2222-4222-8222-222222222222"
WHEN = "2026-12-24T10:00:00+00:00"
REFERENCE = "test:limiter"


def _intent(statement="Ten calls a minute are allowed.", state="review_required"):
    return IntentIR.model_validate(
        {
            "provenance": [
                {
                    "source_type": "human_statement",
                    "reference": "chat",
                    "statement": "Limit the calls.",
                }
            ],
            "confidence": 0.9,
            "acceptance_criteria": [
                {
                    "id": "AC1",
                    "statement": statement,
                    "required_evidence": [REFERENCE],
                }
            ],
            "revision_history": [
                {
                    "revision": 1,
                    "recorded_at": WHEN,
                    "actor": "sdlc_intake",
                    "generator_version": "t",
                    "summary": "First version.",
                }
            ],
            "responsible_agent": "sdlc_intake",
            "generator_version": "t",
            "approval": {"state": state}
            | (
                {"approved_by": "An agent", "approved_at": WHEN}
                if state == "approved"
                else {}
            ),
        }
    )


def _node(**intent):
    return Node(
        id=NODE_ID, type=NodeType.COMPONENT, name="Limiter", intent=_intent(**intent)
    )


def _manager(*nodes):
    return DAGManager(Metadata(name="Test", version="1.0"), list(nodes), [])


@pytest.fixture
def dag(tmp_path):
    path = tmp_path / "intention-dag.yaml"
    _manager().save(str(path))
    create_intent_node_file(path, _node())
    return path


def _revised(current, state, statement=None):
    payload = current.model_dump(mode="json", exclude_none=True)
    history = payload["revision_history"]
    history.append({**history[-1], "revision": len(history) + 1})
    if statement:
        payload["acceptance_criteria"][0]["statement"] = statement
    if state != payload["approval"]["state"]:
        payload["approval"] = {
            "state": state,
            "approved_by": "Test Reviewer",
            "approved_at": WHEN,
        }
    return IntentIR.model_validate(payload)


def _current(path):
    return DAGManager.load(str(path)).get_node(NODE_ID).intent


@pytest.mark.parametrize("state", ["approved", "rejected"])
def test_a_revision_can_not_decide_on_itself(dag, state):
    before = dag.read_bytes()

    with pytest.raises(IntentStoreError, match="needs a new decision"):
        update_intent_file(
            dag, NODE_ID, _revised(_current(dag), state), expected_revision=1
        )

    assert dag.read_bytes() == before


def test_an_approval_does_not_carry_over_to_changed_criteria(dag):
    decide_intent_file(
        dag,
        NODE_ID,
        state="approved",
        decided_by="Test Reviewer",
        decided_at=_current(dag).revision_history[-1].recorded_at,
        rationale="Wanted.",
        expected_revision=1,
        generator_version="t",
    )
    changed = _revised(_current(dag), "approved", "Every call is allowed.")

    with pytest.raises(IntentStoreError, match="can't be saved as approved"):
        update_intent_file(dag, NODE_ID, changed, expected_revision=2)


def _record():
    return EvidenceRecord(
        intent_id=NODE_ID,
        criterion_id="AC1",
        reference=REFERENCE,
        level="tested",
        locator="tests/test_limiter.py",
        summary="Passed.",
        recorded_by="Test Reviewer",
        recorded_at=WHEN,
    )


def _grade(ledger, node):
    return EvidenceEvaluator(ledger).evaluate(node, mapped=True)


def test_evidence_stops_counting_when_the_criterion_says_something_else(tmp_path):
    path = tmp_path / "evidence.json"
    record_evidence(path, _manager(_node()), _record())
    changed = _node(statement="Five calls a minute are allowed.")

    assert _grade(load_evidence_ledger(path), _node())["complete"]
    grading = _grade(load_evidence_ledger(path), changed)
    assert grading["unverified_criteria"] == ["AC1"]
    assert grading["records_for_an_earlier_wording"] == 1

    with pytest.raises(EvidenceError, match="already has"):
        record_evidence(path, _manager(_node()), _record())
    record_evidence(path, _manager(changed), _record())
    assert _grade(load_evidence_ledger(path), changed)["complete"]


def test_rewrapping_a_criterion_changes_nothing(tmp_path):
    path = tmp_path / "evidence.json"
    record_evidence(path, _manager(_node()), _record())

    rewrapped = _node(statement="Ten calls\n  a minute are allowed.")
    assert _grade(load_evidence_ledger(path), rewrapped)["complete"]


def test_earlier_records_still_count_and_keep_their_digest():
    ledger = EvidenceLedger(records=[_record()])

    assert _grade(ledger, _node())["complete"]
    assert "statement_sha256" not in json.dumps(ledger.digest_payload())


def _backlog(tmp_path, monkeypatch, **authorized):
    monkeypatch.chdir(tmp_path)
    for name in authorized:
        core.add_item(name, 3, 2, "Feature", "x")
    backlog = core.load_backlog()
    for name, value in authorized.items():
        if value is not None:
            backlog["nodes"][name]["implementation_authorized"] = value
    core.save_backlog(backlog)


def test_next_never_offers_work_nobody_authorized(tmp_path, monkeypatch):
    _backlog(tmp_path, monkeypatch, undecided=False)
    item, message = core.get_next_item()
    assert item is None
    assert "wait for a person" in message and "'undecided'" in message

    # A task a person added by hand has no triage decision to wait for.
    _backlog(tmp_path, monkeypatch, by_hand=None)
    item, _ = core.get_next_item()
    assert item["name"] == "by_hand"


def test_a_guid_in_another_case_is_the_same_node():
    manager = _manager(_node())
    twin = _node().model_copy(update={"id": NODE_ID.upper()})

    with pytest.raises(DAGValidationError, match="already exists"):
        manager.add_node(twin)


def test_the_same_edge_is_not_added_twice():
    other = Node(id=OTHER_ID, type=NodeType.COMPONENT, name="Store")
    manager = _manager(_node(), other)
    edge = Edge(source=NODE_ID, target=OTHER_ID, type=EdgeType.DEPENDS_ON)
    manager.add_edge(edge)

    with pytest.raises(DAGValidationError, match="already exists"):
        manager.add_edge(edge)
    assert len(manager.edges) == 1


def test_a_node_needs_a_name():
    blank = Node(id=OTHER_ID, type=NodeType.COMPONENT, name=" ")
    with pytest.raises(DAGValidationError, match="needs a name"):
        _manager().add_node(blank)
    with pytest.raises(DAGValidationError, match="needs a name"):
        _manager(_node()).update_node(NODE_ID, name=" ")


@pytest.mark.parametrize("content", ["", "- a list\n"])
def test_an_empty_dag_file_says_what_is_wrong(tmp_path, content):
    path = tmp_path / "intention-dag.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(DAGValidationError, match="empty or is not a DAG"):
        DAGManager.load(str(path))
