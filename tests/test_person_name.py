"""An approval carries a name, never an address, and only for a settled requirement."""

import json

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc import cli, dag_cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.person_name import PersonNameError, person_name
from tests.seen import seen
from tests.test_built_work import _payload

GUID = "11111111-0000-4000-8000-000000000000"
QUESTION = "Halve the salt too?"


@pytest.mark.parametrize("name", ["Sam", "@sam", "Sam O'Neil (owner)", "agent@2.1.0"])
def test_a_name_is_kept(name):
    assert person_name(name) == name


@pytest.mark.parametrize(
    "name", ["sam@example.com", "Sam <sam.o+x@mail.example.org>", "x sam@example.com"]
)
def test_an_email_address_is_refused_without_repeating_it(name):
    with pytest.raises(PersonNameError) as refused:
        person_name(name)
    assert "example" not in str(refused.value)


def test_every_option_that_takes_a_name_checks_it():
    def click_options(command, path=()):
        for option in getattr(command, "params", []):
            if any(o.startswith("--") and o.endswith("-by") for o in option.opts):
                yield (*path, option.opts[0]), option.callback
        for name, child in getattr(command, "commands", {}).items():
            yield from click_options(child, (*path, name))

    found = dict(click_options(dag_cli.cli))
    assert len(found) >= 10
    assert [path for path, check in found.items() if check is None] == []


def test_the_backlog_commands_refuse_an_address(monkeypatch, capsys):
    for command in (
        ["approve", "x", "--approved-by", "sam@example.com", "--rationale", "Yes."],
        ["confirm", GUID, "--confirmed-by", "sam@example.com", "--reason", "Yes."],
    ):
        monkeypatch.setattr("sys.argv", ["aio-sdlc", *command])
        with pytest.raises(SystemExit) as stopped:
            cli.main()
        assert stopped.value.code == 2
        assert "email address" in capsys.readouterr().err


def _dag_tool(*args):
    return CliRunner().invoke(dag_cli.cli, [str(arg) for arg in args])


def test_an_open_question_is_answered_before_the_approval(tmp_path):
    dag, payload = tmp_path / "intention-dag.yaml", tmp_path / "payload.json"
    intent = _payload("double") | {
        "ambiguities": [{"question": QUESTION, "status": "open"}]
    }
    payload.write_text(json.dumps(intent), encoding="utf-8")
    where = ("--file", dag, "--node-id", GUID)
    made = _dag_tool(
        *("intent", "create-node", *where, "--type", "component"),
        *("--name", "Double a recipe", "--payload-file", payload),
    )
    assert made.exit_code == 0, made.output
    decide = ("intent", "decide", *where, "--rationale", "Yes.")
    before = dag.read_bytes()

    refused = _dag_tool(
        *decide,
        *("--state", "approved", "--decided-by", "Sam"),
        "--expected-revision=1",
    )
    assert refused.exit_code == 1
    assert QUESTION in refused.output and "Double a recipe" in refused.output
    address = _dag_tool(
        *decide,
        *("--state", "rejected", "--decided-by", "sam@example.com"),
        "--expected-revision=1",
    )
    assert address.exit_code == 2 and "email address" in address.output
    assert dag.read_bytes() == before

    answered = _dag_tool(
        *("intent", "answer", *where, "--question", QUESTION, "--answer", "No."),
        *("--answered-by", "Sam", "--expected-revision=1"),
    )
    assert answered.exit_code == 0, answered.output
    approved = _dag_tool(
        *decide,
        *("--state", "approved", "--decided-by", "Sam"),
        "--expected-revision=2",
        *seen(dag, GUID),
    )
    assert approved.exit_code == 0, approved.output
    assert DAGManager.load(str(dag)).get_node(GUID).intent.approval.approved_by == "Sam"
