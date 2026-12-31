"""An approval is recorded only for a text that was printed to be shown first."""

import json
import re

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.seen_requirement import late_answers
from tests.test_built_work import _payload

GUID = "11111111-0000-4000-8000-000000000000"
QUESTION = "Who may see it?"
ANSWER = "Only people who are signed in."


def _run(*args):
    return CliRunner().invoke(cli, [str(arg) for arg in args])


@pytest.fixture
def dag(tmp_path):
    file, payload = tmp_path / "intention-dag.yaml", tmp_path / "payload.json"
    intent = _payload("double") | {
        "assumptions": ["Amounts are numbers."],
        "ambiguities": [{"question": QUESTION, "status": "open"}],
    }
    payload.write_text(json.dumps(intent), encoding="utf-8")
    made = _run(
        *("intent", "create-node", "--file", file, "--node-id", GUID),
        *("--type", "component", "--name", "Double a recipe"),
        *("--description", "Doubles every amount.", "--payload-file", payload),
    )
    assert made.exit_code == 0, made.output
    answered = _run(
        *("intent", "answer", "--file", file, "--node-id", GUID),
        *("--question", QUESTION, "--answer", ANSWER, "--answered-by", "Sam"),
        "--expected-revision=1",
    )
    assert answered.exit_code == 0, answered.output
    return file


def _node(dag):
    return DAGManager.load(str(dag)).get_node(GUID)


def _decide(dag, *extra, state="approved", revision=2):
    return _run(
        *("intent", "decide", "--file", dag, "--node-id", GUID, "--state", state),
        *("--decided-by", "Sam", "--rationale", "Yes."),
        *("--expected-revision", revision, *extra),
    )


def _code(output):
    return re.search(r"--seen (\w{8})$", output.strip()).group(1)


def test_the_first_call_shows_the_requirement_and_records_nothing(dag):
    before = dag.read_bytes()

    shown = _decide(dag)

    assert shown.exit_code == 1 and dag.read_bytes() == before
    assert "Nothing was recorded" in shown.output
    for text in (
        *("Double a recipe", "Doubles every amount.", "It can double an amount."),
        *("Amounts are numbers.", f"{QUESTION} {ANSWER}"),
    ):
        assert text in shown.output
    approved = _decide(dag, "--seen", _code(shown.output))
    assert approved.exit_code == 0, approved.output
    assert _node(dag).intent.approval.state == ApprovalState.APPROVED


def test_a_code_covers_only_the_text_it_was_printed_with(dag):
    code = _code(_decide(dag).output)
    manager = DAGManager.load(str(dag))
    manager.update_node(GUID, description="Doubles and rounds every amount.")
    manager.save(str(dag))

    refused = _decide(dag, "--seen", code)

    assert refused.exit_code == 1 and f"{code} is not the code" in refused.output
    assert "rounds every amount" in refused.output
    assert _code(refused.output) != code
    assert _node(dag).intent.approval.state == ApprovalState.REVIEW_REQUIRED


def test_an_answer_that_no_criterion_was_written_for_is_pointed_out(dag):
    assert late_answers(_node(dag)) == [f"{QUESTION} {ANSWER}"]
    assert "Answered after the requirement was last written" in _decide(dag).output

    payload = _node(dag).intent.model_dump(mode="json", exclude_none=True)
    payload["acceptance_criteria"][0]["statement"] += " " + ANSWER
    payload["revision_history"].append(
        payload["revision_history"][1] | {"revision": 3, "summary": "Took it in."}
    )
    payload["revision_history"][-1]["recorded_at"] = "2027-01-01T00:00:00Z"
    file = dag.parent / "payload.json"
    file.write_text(json.dumps(payload), encoding="utf-8")
    where = ("--file", dag, "--node-id", GUID, "--payload-file", file)
    revised = _run("intent", "set", *where, "--expected-revision=2")
    assert revised.exit_code == 0, revised.output

    assert late_answers(_node(dag)) == []
    assert "Answered after" not in _decide(dag, revision=3).output


def test_a_rejection_and_other_refusals_need_no_code(dag):
    assert "stale" in _decide(dag, revision=1).output
    rejected = _decide(dag, state="rejected")
    assert rejected.exit_code == 0, rejected.output


def _bare(dag, *extra, state="approved", revision=2):
    """A decision without the person's name and reason."""

    where = ("--file", dag, "--node-id", GUID, "--expected-revision", revision)
    return _run("intent", "decide", *where, "--state", state, *extra)


def test_only_recording_a_decision_needs_the_persons_name(dag):
    before = dag.read_bytes()

    shown = _bare(dag)

    assert "Nothing was recorded yet" in shown.output
    seen = ("--seen", _code(shown.output))
    for unnamed in (
        *(_bare(dag, *seen), _bare(dag, *seen, "--rationale", "Yes.")),
        _bare(dag, "--rationale", "No.", state="rejected"),
    ):
        assert unnamed.exit_code == 2 and "--decided-by" in unnamed.output
    stale = _bare(dag, *seen, revision=1)
    assert stale.exit_code == 1 and "stale" in stale.output
    assert dag.read_bytes() == before


def test_a_yes_needs_no_reason_and_a_no_does(dag):
    before = dag.read_bytes()
    sam = ("--decided-by", "Sam")
    refused = _bare(dag, *sam, state="rejected")
    assert refused.exit_code == 2 and "--rationale" in refused.output
    assert dag.read_bytes() == before

    approved = _bare(dag, *sam, "--seen", _code(_bare(dag).output))

    assert approved.exit_code == 0, approved.output
    assert _node(dag).intent.approval.rationale == "Said yes to this text."
