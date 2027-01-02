"""One yes turns a finished build into proven work, or records nothing."""

import json
import sys
from pathlib import Path

import pytest

from aio_agentic_sdlc import core, project_view
from aio_agentic_sdlc.built_work import (
    builder_words,
    built_report,
    built_rule,
    merged_report,
)
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.evidence import EVIDENCE_LEDGER_FILE
from aio_agentic_sdlc.mapping import MappingEngine
from aio_agentic_sdlc.orchestrator_loop import NO_CHANGES
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE
from tests.accepted_project import git, run
from tests.seen import seen

DOUBLE = "11111111-0000-4000-8000-000000000000"
HALVE = "22222222-0000-4000-8000-000000000000"
WHO = {"person": "Sam", "reason": "Go ahead."}

# Builds whichever requirement the work order names, all in one file.
AGENT = """
import pathlib, sys
order = sys.stdin.read()
name, op = ("halve", "/ 2") if "Halve a recipe" in order else ("double", "* 2")
code, tests = pathlib.Path("recipes.py"), pathlib.Path("tests/test_recipes.py")
tests.parent.mkdir(exist_ok=True)
old = code.read_text() if code.exists() else ""
if f"def {name}" not in old:
    code.write_text(old + f"def {name}(amount):\\n    return amount {op}\\n\\n\\n")
with tests.open("a") as out:
    out.write(f"def test_{name}():\\n    import sys; sys.path.insert(0, '.')\\n")
    out.write(f"    from recipes import {name}\\n    assert {name}(4) == 4 {op}\\n\\n\\n")
print("Done.\\n")
print(pathlib.Path("report.txt").read_text().replace("NAME", name))
"""
REPORT = """**BUILT**
code -> `recipes.py::NAME`
- test:NAME -> tests/test_recipes.py::test_NAME
"""


def _payload(name):
    return {
        "provenance": [
            {"source_type": "human_statement", "reference": "chat", "statement": name}
        ],
        "confidence": 0.9,
        "acceptance_criteria": [
            {
                "id": f"{name.upper()}-AC1",
                "statement": f"It can {name} an amount.",
                "required_evidence": [f"test:{name}"],
            }
        ],
        "revision_history": [
            {
                "revision": 1,
                "recorded_at": "2026-12-31T12:00:00Z",
                "actor": "sdlc_intake",
                "generator_version": "1",
                "summary": "Drafted.",
            }
        ],
        "responsible_agent": "sdlc_intake",
        "generator_version": "1",
        "approval": {"state": "review_required"},
    }


def _want(root, guid, name):
    Path("payload.json").write_text(json.dumps(_payload(name)), encoding="utf-8")
    run(
        root,
        *("intent", "create-node", "--file", INTENTION_DAG_FILE, "--node-id", guid),
        *("--type", "component", "--name", f"{name.title()} a recipe"),
        *("--payload-file", "payload.json"),
        module="dag_cli",
    )
    run(
        root,
        *("intent", "decide", "--file", INTENTION_DAG_FILE, "--node-id", guid),
        *("--state", "approved", "--decided-by", "Sam", "--rationale", "Yes."),
        *("--expected-revision", "1", "--not-built"),
        *seen(root / INTENTION_DAG_FILE, guid),
        module="dag_cli",
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "recipes"
    root.mkdir()
    monkeypatch.chdir(root)
    run(root, "init", "--yes", "--empty")
    Path("agent.py").write_text(AGENT, encoding="utf-8")
    Path("report.txt").write_text(REPORT, encoding="utf-8")
    _configure(runtime="command", runtime_command=[sys.executable, "agent.py"])
    _configure(qa_step="off")
    _want(root, DOUBLE, "double")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "start")
    return root


def _configure(**settings):
    path = Path(".aio-agentic-sdlc/config.json")
    config = json.loads(path.read_text(encoding="utf-8")) | settings
    path.write_text(json.dumps(config), encoding="utf-8")


def _found(guid=DOUBLE):
    view = project_view.project_view(".")
    return next(r for r in view["requirements"] if r["id"] == guid)


def _confirm(root, guid=DOUBLE, expect=0):
    action = next(a for a in _found(guid)["actions"] if a["id"] == "confirm_built")
    assert sorted(action["needs"]) == ["person", "reason"]
    command = [WHO.get(part.strip("{}"), part) for part in action["command"]]
    return run(root, *command[1:], expect=expect)


def _records():
    path = Path(EVIDENCE_LEDGER_FILE)
    return json.loads(path.read_text("utf-8"))["records"] if path.exists() else []


def test_one_yes_proves_the_build_and_leaves_acceptance_to_the_person(project):
    run(project, "apply")

    built = _found()
    assert built["ask"] == project_view.ASK_CONFIRM
    assert built["built"] == {
        "code": "recipes.py::double",
        "tests": [
            {"check": "DOUBLE-AC1", "test": "tests/test_recipes.py::test_double"}
        ],
        "missing": [],
        "said": "Done.",
        "qa": None,
    }

    said = _confirm(project)

    assert "recipes.py::double" in said and "waits to be accepted" in said
    assert f"aio-sdlc-node: {DOUBLE}" in Path("recipes.py").read_text("utf-8")
    (record,) = _records()
    assert record["level"] == "tested" and "Sam" in record["summary"]
    assert record["locator"] == "tests/test_recipes.py::test_double"
    done = _found()
    assert done["state"] == "to_accept" and done["checks"][0]["satisfied"] is True


def test_two_requirements_can_be_met_in_one_file(project):
    _want(project, HALVE, "halve")
    for guid in (DOUBLE, HALVE):
        run(project, "apply")
        built = next(g for g in (DOUBLE, HALVE) if _found(g)["state"] == "on_hold")
        _confirm(project, built)
    assert {_found(g)["state"] for g in (DOUBLE, HALVE)} == {"to_accept"}
    receipts = MappingEngine(Path("."), Path(INTENTION_DAG_FILE)).check_receipts()
    assert receipts["summary"]["fresh"] == 2 and len(receipts["receipts"]) == 2


@pytest.mark.parametrize(
    "broken, complaint",
    [
        ("def test_double():\n    assert False\n", "test_double failed"),
        ("def test_other(): pass\n", "test_double failed"),
        (
            "import pytest\n@pytest.mark.skip\ndef test_double(): pass\n",
            "was not run",
        ),
        (None, "does not exist"),
    ],
)
def test_nothing_is_recorded_unless_every_test_passes(project, broken, complaint):
    run(project, "apply")
    tests = Path("tests/test_recipes.py")
    if broken is None:
        tests.unlink()
    else:
        tests.write_text(broken, encoding="utf-8")
    source = Path("recipes.py").read_bytes()

    said = _confirm(project, expect=1)

    assert complaint in said
    assert Path("recipes.py").read_bytes() == source and _records() == []
    assert _found()["state"] == "on_hold"


def test_apply_and_status_say_how_to_confirm_a_build(project):
    """The long way, step by step, is only for a build without a full report."""

    applied = run(project, "apply")
    status = run(project, "status")

    for said in (applied, status):
        assert f"aio-sdlc confirm {DOUBLE} --confirmed-by" in said
        assert "mapping review" not in said


def test_an_incomplete_report_offers_no_confirmation(project):
    Path("report.txt").write_text("BUILT\ncode -> recipes.py::NAME\n", "utf-8")
    run(project, "apply")

    found = _found()

    assert found["built"]["missing"] == ["a test for DOUBLE-AC1 (test:double)"]
    assert "confirm_built" not in [a["id"] for a in found["actions"]]
    assert found["ask"] == project_view.ASK_EVIDENCE
    yes = ("--confirmed-by", "Sam", "--reason", "Yes.")
    assert "did not name a test" in run(project, "confirm", DOUBLE, *yes, expect=1)


def _only_reply(root, reply):
    """Have the next agent change no file, and keep its work order."""

    Path("agent.py").write_text(
        "import pathlib, sys\n"
        "order = pathlib.Path('.aio-agentic-sdlc/order.txt')\n"
        "order.write_text(sys.stdin.read(), 'utf-8')\n"
        f"print({reply!r})\n",
        "utf-8",
    )
    git(root, "add", "-A")
    git(root, "commit", "-qm", "the last round")


def _order():
    return Path(".aio-agentic-sdlc/order.txt").read_text("utf-8")


def _blockers():
    (task,) = core.load_backlog()["nodes"].values()
    return task["blockers"]


def _build_again(root):
    action = next(a for a in _found()["actions"] if a["id"] == "build_again")
    run(root, *action["command"][1:])
    assert _found()["state"] == "queued"
    run(root, "apply")


def test_an_incomplete_report_can_be_completed_by_another_round(project):
    Path("report.txt").write_text("BUILT\ncode -> recipes.py::NAME\n", "utf-8")
    run(project, "apply")
    _only_reply(project, "BUILT\ntest:double -> tests/test_recipes.py::test_double")

    _build_again(project)

    assert "did not name test:double." in _order()
    assert _found()["built"]["missing"] == []
    _confirm(project)
    assert _found()["state"] == "to_accept"


def test_a_failed_confirmation_is_told_to_the_next_agent(project):
    run(project, "apply")
    tests = Path("tests/test_recipes.py")
    passes = tests.read_text("utf-8")
    tests.write_text("def test_double():\n    assert 'soup' == 1\n", "utf-8")
    _confirm(project, expect=1)
    _only_reply(project, "It is fine as it is.")

    _build_again(project)

    assert "could not confirm it" in _order() and "assert 'soup' == 1" in _order()
    # Nothing changed, so the failure stands.
    assert _blockers() == [NO_CHANGES]

    # The right test under another name settles it without a changed file.
    Path("tests/test_other.py").write_text(passes, "utf-8")
    _only_reply(project, "BUILT\ntest:double -> tests/test_other.py::test_double")
    core.remove_blocker(next(iter(core.load_backlog()["nodes"])), NO_CHANGES)
    run(project, "apply")
    _confirm(project)
    assert _found()["state"] == "to_accept"


def test_a_build_whose_test_fails_can_be_built_again(project):
    run(project, "apply")
    tests = Path("tests/test_recipes.py")
    tests.write_text("def test_double():\n    assert False\n", "utf-8")
    _confirm(project, expect=1)
    tests.unlink()

    _build_again(project)

    assert "unproven" not in next(iter(core.load_backlog()["nodes"].values()))
    _confirm(project)
    assert _found()["state"] == "to_accept"


def test_code_that_is_not_there_is_not_linked(project):
    Path("report.txt").write_text(
        "BUILT\ncode -> recipes.py::gone\n"
        "test:NAME -> tests/test_recipes.py::test_NAME\n",
        "utf-8",
    )
    run(project, "apply")
    assert "is not in the code" in _confirm(project, expect=1)
    assert _records() == []


def test_the_project_says_how_its_tests_run(project):
    run(project, "apply")
    script = "import sys, pathlib; pathlib.Path('ran.txt').write_text(sys.argv[1])"
    _configure(test_command=[sys.executable, "-c", script, "{file}"])
    _confirm(project)
    assert Path("ran.txt").read_text("utf-8") == "tests/test_recipes.py"


def test_work_that_was_sent_back_is_proven_again_only_by_a_changed_test(project):
    run(project, "apply")
    _confirm(project)
    task = core.load_backlog()["nodes"]
    name = next(n for n, t in task.items() if "Double" in n)
    no = ("--criterion", "DOUBLE-AC1", "--refused-by", "Sam", "--reason", "It fails.")
    run(project, "refuse", name, *no)

    run(project, "apply")  # the agent adds to the test file
    _confirm(project)

    assert _found()["state"] == "to_accept"
    assert len(_records()) == 2


def test_the_agent_can_name_only_places_in_the_project():
    reply = """
BUILT
code -> /etc/passwd
test:a -> ../outside.py; rm -rf /
test:b -> --collect-only
test:c -> tests/test_a.py::TestA::test_b
"""
    assert built_report(reply) == {
        "code": None,
        "tests": {"test:c": "tests/test_a.py::TestA::test_b"},
    }
    assert built_report("BUILT\nnothing") is None
    assert built_report(None) is None
    first = {"code": "a.py::a", "tests": {"test:a": "t.py::a"}}
    second = {"code": None, "tests": {"test:a": "t.py::b"}}
    assert merged_report(first, second) == {
        "code": "a.py::a",
        "tests": {"test:a": "t.py::b"},
    }


def test_the_work_order_asks_for_the_code_and_a_test_for_each_check(project):
    node = DAGManager.load(INTENTION_DAG_FILE).get_node(DOUBLE)
    rule = built_rule(node)
    assert "test:double -> <the test that shows it>" in rule
    assert "code -> " in rule


@pytest.mark.parametrize(
    "reply, said",
    [
        ("I added it.\n\n```\nBUILT\ncode -> a.py::b\n```", "I added it."),
        ("Nothing to report.", "Nothing to report."),
        ("BUILT\ncode -> a.py::b", None),
        (None, None),
    ],
)
def test_the_agents_own_words_come_without_the_report(reply, said):
    assert builder_words(reply) == said
