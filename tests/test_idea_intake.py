"""`aio-sdlc propose`: a person's words become one requirement that waits for them."""

import asyncio
import json
from pathlib import Path

import pytest

from aio_agentic_sdlc import idea_intake
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.idea_intake import IntakeError, propose_requirement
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
