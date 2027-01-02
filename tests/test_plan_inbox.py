"""`aio-sdlc plan` turns inbox documents into requirements that wait for a person.

The agent only replies with data: a headless one may not run `dag-tool`.
"""

import argparse
import json
from datetime import datetime, timezone

import pytest

from aio_agentic_sdlc import cli, idea_intake
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata
from aio_agentic_sdlc.intent_store import decide_intent_file
from aio_agentic_sdlc.variance import hold_for_variance
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE

DOCUMENT = """# Invoices

- The shop **exports invoices**
  as CSV, at most 500 at once.
- It mails each invoice to the customer.
"""
EXPORT = {
    "name": "Invoice export",
    "quote": "The shop exports invoices as CSV, at most 500 at once.",
    "description": "Saves invoices in a file.",
    "checks": ["A CSV file holds the invoices", "More than 500 are refused"],
    "assumptions": ["One file for all of them"],
    "questions": ["Which columns does the file need?"],
    "impact": 4,
    "effort": 2,
}
MAIL = {
    "name": "Invoice mail",
    "quote": "It mails each invoice to the customer.",
    "description": "Sends the customer the invoice.",
    "checks": ["The customer gets the invoice by mail"],
    "impact": 3,
    "effort": 3,
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project whose agent answers with the next reply, and keeps what it was asked."""

    monkeypatch.chdir(tmp_path)
    state = tmp_path / ".aio-agentic-sdlc"
    (state / "inbox").mkdir(parents=True)
    DAGManager(Metadata(name="Shop", version="1.0"), [], []).save(
        str(state / "reality-dag.yaml")
    )
    waiting, asked = [], []

    async def run_agent(instructions, prompt):
        asked.append((instructions, prompt))
        return json.dumps(waiting.pop(0))

    monkeypatch.setattr(idea_intake, "run_agent", run_agent)
    return state, waiting, asked


def _plan():
    cli.plan_cmd(argparse.Namespace())


def _nodes():
    return {n.name: n for n in DAGManager.load(INTENTION_DAG_FILE).nodes.values()}


def _names(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def _put(state, name="invoices.md", text=DOCUMENT):
    (state / "inbox" / name).write_text(text, encoding="utf-8")


def test_plan_instructs_the_architect_and_archives_what_it_covered(project, capsys):
    state, waiting, asked = project
    _put(state)
    _put(state, "notes.md", "The shop has a nice logo.")
    useless = {"requirements": []}
    waiting += [{"requirements": [EXPORT, MAIL]}, useless, useless]

    _plan()

    instructions, prompt = asked[0]
    assert "dag-tool" not in instructions  # it may not run it
    assert DOCUMENT.strip() in prompt
    assert _names(state / "archive") == ["invoices.md"]
    assert _names(state / "inbox") == ["notes.md"]
    printed = capsys.readouterr()
    planned = " ".join(json.loads(printed.out)["nodes"])
    assert "Invoice export" in planned and "Invoice mail" in planned
    assert "nothing was planned from .aio-agentic-sdlc/inbox/notes.md" in printed.err
    intent = _nodes()["Invoice export"].intent
    assert intent.approval.state.value == "review_required"
    (source,) = intent.provenance
    assert source.source_type.value == "document"
    assert source.reference == ".aio-agentic-sdlc/inbox/invoices.md"
    assert source.statement == EXPORT["quote"]
    assert [c.statement for c in intent.acceptance_criteria] == EXPORT["checks"]
    assert [a.question for a in intent.ambiguities] == EXPORT["questions"]


def test_a_part_that_exists_already_is_not_added_again(project, capsys):
    state, waiting, asked = project
    _put(state)
    waiting.append({"requirements": [EXPORT]})
    _plan()
    _put(state, "more.md")
    waiting.append({"requirements": [MAIL], "already": ["invoice export"]})

    _plan()

    assert "- Invoice export: Saves invoices in a file." in asked[1][1]
    assert sorted(_nodes()) == ["Invoice export", "Invoice mail"]
    assert "Already covered" in capsys.readouterr().err
    assert _names(state / "inbox") == []


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        ({"requirements": [EXPORT | {"quote": "Make it blue."}]}, "isn't in the"),
        ({"requirements": [EXPORT, EXPORT]}, "exists already"),
        ({"already": ["Dark mode"]}, "no requirement is named"),
        ({"requirements": [MAIL, EXPORT | {"checks": []}]}, "requirements.1.checks"),
    ],
)
def test_a_reply_that_cannot_be_used_adds_nothing(project, capsys, bad, why):
    state, waiting, asked = project
    _put(state)
    waiting += [bad, bad]

    with pytest.raises(SystemExit):  # the project still has no requirement
        _plan()

    assert why in asked[1][1]
    assert why in capsys.readouterr().err
    assert not (state / "intention-dag.yaml").exists()
    assert _names(state / "inbox") == ["invoices.md"]


def _report(state, waiting, monkeypatch):
    """An approved requirement whose builder reported that it can't be built."""

    _put(state)
    waiting.append({"requirements": [MAIL]})
    _plan()
    node = _nodes()["Invoice mail"]
    decide_intent_file(
        INTENTION_DAG_FILE,
        node.id,
        state="approved",
        decided_by="Ada",
        decided_at=datetime.now(timezone.utc),
        generator_version="test/1",
        rationale="Yes.",
        expected_revision=1,
    )
    monkeypatch.setattr("aio_agentic_sdlc.variance.mutate_backlog", lambda *a, **k: 0)
    node = _nodes()["Invoice mail"]
    return hold_for_variance(node.name, "There is no mail server.", node), node


def test_a_variance_report_revises_the_requirement_it_names(project, monkeypatch):
    state, waiting, asked = project
    document, before = _report(state, waiting, monkeypatch)
    waiting.append(
        {
            "description": "Offers the customer the invoice.",
            "checks": ["The customer can download the invoice"],
            "questions": ["Is a download enough?"],
        }
    )

    _plan()

    assert "There is no mail server." in asked[-1][1]
    (node,) = _nodes().values()
    intent = node.intent
    assert node.id == before.id
    assert node.description == "Offers the customer the invoice."
    assert intent.approval.state.value == "review_required"
    assert len(intent.revision_history) == len(before.intent.revision_history) + 1
    (check,) = intent.acceptance_criteria
    assert check.statement == "The customer can download the invoice"
    assert check.id != before.intent.acceptance_criteria[0].id
    assert [a.question for a in intent.ambiguities] == ["Is a download enough?"]
    assert intent.provenance[-1].reference == document
    assert _names(state / "inbox") == []


def test_an_old_or_nameless_report_changes_nothing(project, monkeypatch, capsys):
    state, waiting, asked = project
    document, before = _report(state, waiting, monkeypatch)
    path = state.parent / document
    revision = before.intent.revision_history[-1].revision
    old = path.read_text("utf-8").replace(f"revision {revision}", "revision 99")
    path.write_text(old, encoding="utf-8")
    _put(state, "variance-task.md", "# Variance report: Tidy up\n\nNo such file.\n")
    runs = len(asked)

    _plan()

    assert len(asked) == runs
    assert _nodes()["Invoice mail"] == before
    warned = capsys.readouterr().err
    assert "has changed since the report" in warned
    assert "names no requirement" in warned
    assert len(_names(state / "inbox")) == 2


def test_a_first_plan_needs_no_reading_of_the_code(project, capsys):
    state, waiting, _ = project
    (state / "reality-dag.yaml").unlink()
    _put(state)
    waiting.append({"requirements": [EXPORT]})

    _plan()

    printed = capsys.readouterr()
    assert "aio-sdlc status" in printed.out
    assert "Error" not in printed.err
