"""`aio-sdlc propose` and `revise`: a person's words become a plan that waits for them."""

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from aio_agentic_sdlc import idea_intake
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.idea_intake import (
    IntakeError,
    propose_requirement,
    revise_requested,
)
from aio_agentic_sdlc.intent_store import answer_question_file, request_change_file
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, WORKSPACE_DIR

DRAFT = {
    "name": "Guest list",
    "description": "Remembers who comes to dinner.",
    "checks": ["You can add a guest", "You can remove a guest"],
    "assumptions": ["One list for every dinner"],
    "questions": ["Does a guest have a phone number?"],
    "impact": 4,
    "effort": 2,
}


@pytest.fixture
def replies(tmp_path, monkeypatch):
    """Answer each agent run with the next reply, and keep what it was asked."""

    monkeypatch.chdir(tmp_path)
    Path(WORKSPACE_DIR).mkdir()
    waiting, asked = [], []

    async def run_agent(instructions, prompt):
        asked.append(prompt)
        reply = waiting.pop(0)
        return reply if isinstance(reply, str) else json.dumps(reply)

    monkeypatch.setattr(idea_intake, "run_agent", run_agent)
    return waiting, asked


def _propose(words="Remember my guests"):
    return asyncio.run(propose_requirement(words))


def _nodes():
    return {n.name: n for n in DAGManager.load(INTENTION_DAG_FILE).nodes.values()}


def test_the_words_become_a_requirement_nobody_approved(replies):
    waiting, _ = replies
    waiting.append(f"Here it is:\n```json\n{json.dumps(DRAFT)}\n```")

    found = _propose("  Remember my guests\n")

    node = _nodes()["Guest list"]
    assert found == {"id": node.id, "name": "Guest list", "created": True}
    intent = node.intent
    assert intent.approval.state.value == "review_required"
    assert intent.approval.approved_by is None
    assert [p.statement for p in intent.provenance] == ["Remember my guests"]
    assert [c.statement for c in intent.acceptance_criteria] == DRAFT["checks"]
    assert [c.id for c in intent.acceptance_criteria] == [
        "GUEST-LIST-AC1",
        "GUEST-LIST-AC2",
    ]
    assert [a.question for a in intent.ambiguities] == DRAFT["questions"]
    assert (intent.scoring.impact, intent.scoring.effort) == (4, 2)


def test_words_that_are_covered_add_nothing(replies):
    waiting, asked = replies
    waiting += [DRAFT, {"already": "guest list"}]
    first = _propose()

    second = _propose("Keep a list of guests")

    assert second == {**first, "created": False}
    assert "Guest list (review_required)" in asked[1]
    assert len(_nodes()) == 1


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        ("I need more time.", "no JSON object"),
        ({**DRAFT, "checks": []}, "checks"),
        ({**DRAFT, "impact": 9}, "impact"),
        ({"already": "Something else"}, "Something else"),
    ],
)
def test_a_reply_that_cannot_be_used_is_asked_again_once(replies, bad, why):
    waiting, asked = replies
    waiting += [bad, DRAFT]
    assert _propose()["created"] is True
    assert why in asked[1]

    waiting += [bad, bad]
    with pytest.raises(IntakeError, match="no usable draft"):
        _propose("Another thing")
    assert len(_nodes()) == 1


def test_a_second_requirement_never_takes_a_name(replies):
    waiting, asked = replies
    waiting += [DRAFT, DRAFT, {**DRAFT, "name": "Guest phone numbers"}]
    _propose()

    assert _propose("Call my guests")["name"] == "Guest phone numbers"
    assert "exists already" in asked[2]


def test_an_agent_that_changes_files_gets_nothing_proposed(replies, monkeypatch):
    waiting, _ = replies
    waiting.append(DRAFT)
    prints = iter(["before", "after"])
    monkeypatch.setattr(idea_intake, "project_fingerprint", lambda: next(prints))

    with pytest.raises(IntakeError, match="changed the project's files"):
        _propose()
    assert not Path(INTENTION_DAG_FILE).exists()


@pytest.mark.parametrize("words", ["", "  \n", "x" * 5_000])
def test_words_must_be_there_and_fit(replies, words):
    with pytest.raises(IntakeError):
        _propose(words)
    assert not replies[1]


def _change(name, words):
    node = _nodes()[name]
    request_change_file(
        INTENTION_DAG_FILE,
        node.id,
        change=words,
        requested_by="Sam",
        requested_at=datetime.now(timezone.utc),
        expected_revision=node.intent.revision_history[-1].revision,
        generator_version="test",
    )


def test_a_change_is_worked_in_and_waits_for_a_new_yes(replies):
    waiting, asked = replies
    waiting.append(DRAFT)
    _propose()
    answer_question_file(
        INTENTION_DAG_FILE,
        _nodes()["Guest list"].id,
        question=DRAFT["questions"][0],
        answer="No.",
        answered_by="Sam",
        answered_at=datetime.now(timezone.utc),
        expected_revision=1,
        generator_version="test",
    )
    _change("Guest list", "Also what they can't eat")
    before = _nodes()["Guest list"].intent
    waiting.append(
        {
            "description": "Remembers guests and what they can't eat.",
            "checks": [DRAFT["checks"][0], "A guest can have food they avoid"],
            "assumptions": [],
            "questions": [DRAFT["questions"][0], "Allergies only?"],
        }
    )

    (found,) = asyncio.run(revise_requested())

    assert found["error"] is None and "Also what they can't eat" in asked[-1]
    node = _nodes()["Guest list"]
    intent = node.intent
    assert node.description == "Remembers guests and what they can't eat."
    assert intent.approval.state.value == "review_required"
    assert intent.provenance == before.provenance
    assert intent.revision_history[:-1] == before.revision_history
    # Evidence belongs to an id, so a check with another text gets another id.
    assert [c.id for c in intent.acceptance_criteria] == ["GUEST-LIST-AC1", "R4-AC2"]
    # The answer that Sam gave stays, and isn't asked for again.
    assert [(a.question, a.resolution) for a in intent.ambiguities] == [
        (DRAFT["questions"][0], "No."),
        ("Allergies only?", None),
    ]
    assert asyncio.run(revise_requested()) == []


def _answer(question, answer, revision):
    answer_question_file(
        INTENTION_DAG_FILE,
        _nodes()["Guest list"].id,
        question=question,
        answer=answer,
        answered_by="Sam",
        answered_at=datetime.now(timezone.utc),
        expected_revision=revision,
        generator_version="test",
    )


def test_answers_are_worked_in_once_the_last_one_is_there(replies):
    waiting, asked = replies
    waiting.append({**DRAFT, "questions": ["Allergies too?", "For one dinner?"]})
    _propose()
    _answer("Allergies too?", "Yes, for each guest", 1)
    assert asyncio.run(revise_requested(answers=True)) == []
    _answer("For one dinner?", "No, for all", 2)
    # Only where it is asked for: `plan` doesn't start an agent for it.
    assert asyncio.run(revise_requested()) == []
    checks = [*DRAFT["checks"], "You can write down allergies for each guest"]
    waiting.append({"description": DRAFT["description"], "checks": checks})

    (found,) = asyncio.run(revise_requested(answers=True))

    assert found["error"] is None
    assert "The person answered:" in asked[-1]
    assert "Allergies too? Yes, for each guest" in asked[-1]
    intent = _nodes()["Guest list"].intent
    assert [c.statement for c in intent.acceptance_criteria] == checks
    assert [a.resolution for a in intent.ambiguities] == [
        "Yes, for each guest",
        "No, for all",
    ]
    assert asyncio.run(revise_requested(answers=True)) == []


def test_a_change_that_fails_waits_and_stops_no_other(replies):
    waiting, _ = replies
    other = {**DRAFT, "name": "Table plan"}
    waiting += [DRAFT, other]
    _propose()
    _propose("Seat my guests")
    _change("Guest list", "Something")
    _change("Table plan", "Round tables")
    waiting += ["Sorry.", {"checks": []}, {k: other[k] for k in ("description",)}]
    waiting.append({"description": "Seats guests.", "checks": ["Tables are round"]})

    results = asyncio.run(revise_requested())

    assert [bool(r["error"]) for r in results] == [True, False]
    states = {name: n.intent.approval.state.value for name, n in _nodes().items()}
    assert states == {"Guest list": "draft", "Table plan": "review_required"}
