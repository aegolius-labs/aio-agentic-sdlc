"""Impact and effort come from the approved requirement."""

import json

import pytest
from pydantic import ValidationError

from aio_agentic_sdlc import core
from aio_agentic_sdlc.closed_loop_demo import _now, intake_payload
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node
from aio_agentic_sdlc.diffing_engine import DiffingEngine
from aio_agentic_sdlc.intent_ir import IntentIR
from aio_agentic_sdlc.intent_store import (
    IntentStoreError,
    create_intent_node_file,
    decide_intent_file,
    update_intent_file,
)

FIRST = "11111111-1111-4111-8111-111111111111"
SECOND = "22222222-2222-4222-8222-222222222222"


def _payload(scoring=None):
    payload = intake_payload()
    if scoring is not None:
        payload["scoring"] = scoring
    return payload


def _node(node_id, name, scoring=None):
    return Node(
        id=node_id,
        type="component",
        name=name,
        intent=IntentIR.model_validate(_payload(scoring)),
    )


def _diff(*nodes):
    metadata = Metadata(name="t", version="1.0.0")
    return DiffingEngine(
        DAGManager(metadata=metadata, nodes=list(nodes), edges=[]),
        DAGManager(metadata=metadata, nodes=[], edges=[]),
    ).calculate_diff()


@pytest.mark.parametrize(
    "scoring",
    [
        {"impact": 0, "effort": 1},
        {"impact": 6, "effort": 1},
        {"impact": 3},
        {"impact": 3, "effort": "2"},
        {"impact": 3, "effort": 2, "urgency": 1},
    ],
)
def test_the_numbers_are_complete_and_from_1_to_5(scoring):
    with pytest.raises(ValidationError):
        IntentIR.model_validate(_payload(scoring))


def test_changing_a_number_needs_a_new_approval(tmp_path):
    path = tmp_path / "intention-dag.yaml"
    create_intent_node_file(
        path,
        _node(FIRST, "One", {"impact": 5, "effort": 1}),
        create_with=Metadata(name="t", version="1.0.0"),
    )

    def decide(revision):
        node = DAGManager.load(str(path)).get_node(FIRST)
        when = node.intent.revision_history[-1].recorded_at
        decide_intent_file(
            path, FIRST, state="approved", decided_by="Test Reviewer",
            decided_at=when, rationale="Wanted.", expected_revision=revision,
            generator_version="t",
        )  # fmt: skip
        return DAGManager.load(str(path)).get_node(FIRST).intent

    approved = decide(1)
    assert approved.scoring.impact == 5

    payload = approved.model_dump(mode="json", exclude_none=True)
    payload["scoring"]["impact"] = 1
    payload["revision_history"].append(
        {**payload["revision_history"][-1], "revision": 3, "recorded_at": _now()}
    )
    with pytest.raises(IntentStoreError, match="needs a new approval"):
        update_intent_file(
            path, FIRST, IntentIR.model_validate(payload), expected_revision=2
        )
    payload["approval"] = {"state": "review_required"}
    update_intent_file(
        path, FIRST, IntentIR.model_validate(payload), expected_revision=2
    )
    assert decide(3).scoring.impact == 1


def test_the_diff_uses_the_numbers_and_the_higher_score_comes_first(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    core.add_item("seed", 1, 1, "Feature", "creates the workspace")
    core.remove_item("seed")

    def first_offered(one, two):
        nodes = _diff(_node(FIRST, "One", one), _node(SECOND, "Two", two))["nodes"]
        core.save_backlog({**core.load_backlog(), "nodes": nodes})
        core.prioritize_items()
        return core.get_next_item()[0]["name"]

    high, low = {"impact": 5, "effort": 1}, {"impact": 1, "effort": 5}
    assert "'One'" in first_offered(high, low)
    assert "'Two'" in first_offered(low, high)

    (task,) = _diff(_node(FIRST, "One", high))["nodes"].values()
    assert (task["impact"], task["effort"]) == (5, 1)


def test_a_requirement_without_the_numbers_stays_valid_and_review_says_so():
    node = _node(FIRST, "One")
    (task,) = _diff(node)["nodes"].values()
    assert (task["impact"], task["effort"]) == (3, 2)
    # Nothing is written for it, so existing projects keep their files.
    assert "scoring" not in json.dumps(node.model_dump(mode="json", exclude_none=True))

    def review(*nodes):
        return DAGManager(
            metadata=Metadata(name="t", version="1.0.0"), nodes=list(nodes), edges=[]
        ).render_intent_summary()

    assert "Scoring: missing." in review(node)
    scored = review(_node(FIRST, "One", {"impact": 4, "effort": 2}))
    assert "Scoring: impact 4, effort 2" in scored
