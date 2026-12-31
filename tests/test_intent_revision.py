"""An agent says only what changes; the framework writes the rest of the revision."""

import pytest

from aio_agentic_sdlc.intent_ir import ApprovalState
from tests.test_seen_requirement import GUID, _code, _decide, _node, _run, dag

assert dag  # the fixture of the other module

RULE = "Only signed-in people see the amounts."


def _revise(dag, *change, revision=2):
    where = ("--file", dag, "--node-id", GUID, "--expected-revision", revision)
    return _run("intent", "revise", *where, "--summary", "Took it in.", *change)


def test_one_check_is_added_and_the_rest_stays(dag):
    before = _node(dag)

    saved = _revise(dag, "--add-check", RULE, "--words", "Add the sign-in rule.")

    assert saved.exit_code == 0 and "revision 3" in saved.output, saved.output
    after = _node(dag)
    old, new = before.intent, after.intent
    assert new.acceptance_criteria[:-1] == old.acceptance_criteria
    added = new.acceptance_criteria[-1]
    assert (added.id, added.statement) == ("R3-AC1", RULE)
    assert added.required_evidence == ["test:r3-ac1"]
    assert new.revision_history[:-1] == old.revision_history
    assert new.provenance[-1].statement == "Add the sign-in rule."
    assert after.description == before.description
    assert (new.assumptions, new.ambiguities) == (old.assumptions, old.ambiguities)
    shown = _decide(dag, revision=3).output
    assert RULE in shown and "Answered after" not in shown


def test_a_new_version_takes_the_approval_back(dag):
    seen = ("--seen", _code(_decide(dag).output))
    assert _decide(dag, *seen).exit_code == 0
    first = _node(dag).intent.acceptance_criteria[0].id

    saved = _revise(dag, "--change-check", first, RULE, revision=3)

    assert saved.exit_code == 0, saved.output
    intent = _node(dag).intent
    assert intent.approval.state == ApprovalState.REVIEW_REQUIRED
    # Evidence for the old text must not count for the new one.
    assert [c.id for c in intent.acceptance_criteria] == ["R4-AC1"]
    assert "is not the code" in _decide(dag, *seen, revision=4).output


def test_the_other_texts_change_too(dag):
    first = _node(dag).intent.acceptance_criteria[0].id
    saved = _revise(
        *(dag, "--remove-check", first, "--add-check", RULE),
        *("--remove-assumption", "Amounts are numbers."),
        *("--add-assumption", "Fractions are allowed.", "--description", "Doubles."),
    )
    assert saved.exit_code == 0, saved.output
    node = _node(dag)
    assert [c.statement for c in node.intent.acceptance_criteria] == [RULE]
    assert node.intent.assumptions == ["Fractions are allowed."]
    assert node.description == "Doubles."


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ((), "say what changes"),
        (("--remove-check", "NONE"), "no check 'NONE'. There is: '"),
        (("--change-check", "NONE", RULE), "no check 'NONE'"),
        (("--remove-assumption", "None."), "There is: 'Amounts are numbers.'"),
        (("--remove-check", "FIRST"), "needs at least one check"),
        (("--remove-check", "FIRST", "--change-check", "FIRST", RULE), "both changed"),
    ],
)
def test_a_change_that_does_not_fit_saves_nothing(dag, change, why):
    first = _node(dag).intent.acceptance_criteria[0].id
    before = dag.read_bytes()
    refused = _revise(dag, *(first if part == "FIRST" else part for part in change))
    assert refused.exit_code and why in refused.output, refused.output
    assert "stale" in _revise(dag, "--add-check", RULE, revision=1).output
    assert dag.read_bytes() == before
