"""Accepted work leaves a record of where it went."""

import json
import shutil
import sys

import pytest

from aio_agentic_sdlc import cli
from aio_agentic_sdlc.closed_loop_demo import DEMO_INTENT_ID
from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.delivery import (
    MERGE,
    RELEASE,
    delivered_when,
    suggest_delivered_when,
)
from aio_agentic_sdlc.evidence import load_evidence_ledger

from .accepted_project import build_waiting_project, git, run

STATE = ".aio-agentic-sdlc"
CONFIG = f"{STATE}/config.json"


@pytest.fixture(scope="module")
def waiting(tmp_path_factory):
    return build_waiting_project(tmp_path_factory.mktemp("delivery"))


@pytest.fixture
def project(waiting, tmp_path):
    return shutil.copytree(waiting, tmp_path / "project")


def _name(project):
    text = (project / STATE / "backlog.json").read_text(encoding="utf-8")
    return next(n for n in json.loads(text)["nodes"] if DEMO_INTENT_ID in n)


def _accept(project):
    run(
        project, "approve", _name(project), "--approved-by", "Test Reviewer",
        "--rationale", "It works.",
    )  # fmt: skip


def _set(project, **values):
    config = json.loads((project / CONFIG).read_text(encoding="utf-8"))
    config.update(values)
    config = {key: value for key, value in config.items() if value is not None}
    (project / CONFIG).write_text(json.dumps(config), encoding="utf-8")


def _deliver(project, *args, expect=0):
    return run(
        project, "deliver", _name(project), "--commit", "HEAD",
        "--recorded-by", "devops", *args, expect=expect,
    )  # fmt: skip


def _trace(project):
    report = run(
        project, "trace", "--project-path", ".", "--intent-id", DEMO_INTENT_ID,
        module="dag_cli",
    )  # fmt: skip
    return report.split("## Whether it was delivered")[1]


def test_only_accepted_work_is_delivered(project):
    ledger = project / STATE / "evidence.json"
    before = ledger.read_bytes()
    assert "is not accepted" in _deliver(project, expect=1)
    assert ledger.read_bytes() == before
    assert "No accepted work" in run(project, "deliver")

    _accept(project)
    assert run(project, "deliver").strip() == _name(project)
    assert "no commit nope" in _deliver(project, "--commit", "nope", expect=1)
    _deliver(project, "--pull-request", "#12")

    (record,) = load_evidence_ledger(ledger).deliveries
    assert record.commit == git(project, "rev-parse", "HEAD")
    assert (record.intent_id, record.pull_request) == (DEMO_INTENT_ID, "#12")
    assert "already recorded" in _deliver(project, expect=1)
    assert "No accepted work" in run(project, "deliver")


def test_work_reopened_after_acceptance_is_not_delivered(project):
    _accept(project)
    ledger = project / STATE / "evidence.json"
    data = json.loads(ledger.read_text(encoding="utf-8"))
    data["records"] = [r for r in data["records"] if r["criterion_id"] != "TOKEN-AC1"]
    ledger.write_text(json.dumps(data), encoding="utf-8")

    assert "is not accepted" in _deliver(project, expect=1)


def test_a_delivery_dated_before_the_acceptance_is_refused(project):
    _accept(project)
    ledger = project / STATE / "evidence.json"
    before = ledger.read_bytes()

    said = _deliver(project, "--recorded-at", "2020-01-01T00:00:00Z", expect=1)

    assert "was accepted at" in said
    assert ledger.read_bytes() == before
    _deliver(project)
    assert "\nDelivered.\n" in _trace(project)


def test_a_delivery_that_no_longer_counts_does_not_block_a_new_one(project):
    _accept(project)
    _deliver(project)
    ledger = project / STATE / "evidence.json"
    data = json.loads(ledger.read_text(encoding="utf-8"))
    # As if the intent was approved again after this delivery.
    data["deliveries"][0]["recorded_at"] = "2020-01-01T00:00:00Z"
    ledger.write_text(json.dumps(data), encoding="utf-8")
    assert "Accepted, but not delivered yet" in _trace(project)

    _deliver(project)

    assert "\nDelivered.\n" in _trace(project)
    assert "already recorded" in _deliver(project, expect=1)


def test_a_commit_without_the_work_is_not_its_delivery(project):
    _accept(project)
    work = git(project, "rev-parse", "HEAD")
    source = project / "src/demo_app/tokens.py"
    built = source.read_text(encoding="utf-8")
    source.write_text("OTHER = 1\n", encoding="utf-8")
    git(project, "commit", "-qam", "without the function")
    stub = git(project, "rev-parse", "HEAD")
    git(project, "rm", "-q", "--cached", "src/demo_app/tokens.py")
    git(project, "commit", "-qm", "without the file")
    source.write_text(built, encoding="utf-8")

    said = _deliver(project, expect=1)
    assert "does not contain src/demo_app/tokens.py" in said
    assert "in src/demo_app/tokens.py" in _deliver(project, "--commit", stub, expect=1)
    assert "evidence.json" in _deliver(project, "--commit", work)


def test_the_trace_shows_the_delivery_where_a_merge_counts(project):
    assert "only accepted work can be delivered" in _trace(project)
    _accept(project)
    assert "Accepted, but not delivered yet: no commit is recorded." in _trace(project)

    _deliver(project, "--pull-request", "#12")

    shown = _trace(project)
    assert "\nDelivered.\n" in shown
    assert git(project, "rev-parse", "HEAD")[:12] in shown
    assert "pull request #12" in shown


def test_the_trace_says_when_code_around_the_function_changed(project):
    def code():
        report = run(
            project, "trace", "--project-path", ".", "--intent-id", DEMO_INTENT_ID,
            module="dag_cli",
        )  # fmt: skip
        return report.split("## Where it is implemented")[1].split("##")[0]

    assert "this file is unchanged since that approval" in code()
    source = project / "src/demo_app/tokens.py"
    source.write_text(
        source.read_text(encoding="utf-8") + "\nPATTERN = None\n", encoding="utf-8"
    )
    assert "other code in the file has changed" in code()


def test_a_commit_without_the_tests_is_recorded_with_a_note(project):
    _accept(project)
    git(project, "rm", "-q", "--cached", "tests/test_tokens.py")
    git(project, "commit", "-qm", "without the tests")

    said = _deliver(project)

    assert "does not contain tests/test_tokens.py" in said


@pytest.mark.parametrize("reality_is_current", [True, False])
def test_work_that_lost_its_mapping_is_not_approved(project, reality_is_current):
    source = project / "src/demo_app/tokens.py"
    text = source.read_text(encoding="utf-8")
    source.write_text(
        "".join(
            line for line in text.splitlines(keepends=True) if "aio-sdlc-" not in line
        ),
        encoding="utf-8",
    )
    if reality_is_current:
        run(
            project, "generate-reality", "--dir", ".", "--system", "Demo",
            "--output", f"{STATE}/reality-dag.yaml", module="dag_cli",
        )  # fmt: skip

    said = run(
        project, "approve", _name(project), "--approved-by", "Test Reviewer",
        "--rationale", "It works.", expect=1,
    )  # fmt: skip
    assert "is not complete any more" in said
    assert "dag-tool mapping review --project-path . --intent-id" in said
    report = run(
        project, "trace", "--project-path", ".", "--intent-id", DEMO_INTENT_ID,
        module="dag_cli",
    )  # fmt: skip
    assert "**Status: not done yet.**" in report


def test_the_trace_says_when_the_mapped_code_itself_changed(project):
    _accept(project)
    source = project / "src/demo_app/tokens.py"
    text = source.read_text(encoding="utf-8")
    changed = text.replace("    return ", "    return not ", 1)
    assert changed != text
    source.write_text(changed, encoding="utf-8")

    report = run(
        project, "trace", "--project-path", ".", "--intent-id", DEMO_INTENT_ID,
        module="dag_cli",
    )  # fmt: skip
    assert "finished, but its code changed since" in report
    assert "Status: done" not in report


def test_the_trace_waits_for_the_release_where_a_release_counts(project):
    _set(project, delivered_when=RELEASE)
    _accept(project)

    assert "not delivered yet" in _deliver(project)
    assert "Merged, but not delivered yet" in _trace(project)

    _deliver(project, "--release", "v1.2.0")
    shown = _trace(project)
    assert "\nDelivered.\n" in shown and "release v1.2.0" in shown


def test_a_project_that_never_chose_is_asked_before_its_first_delivery(project):
    _set(project, delivered_when=None)
    _accept(project)

    assert "has not chosen what counts as delivered" in _trace(project)
    assert "has not chosen what counts as delivered" in _deliver(project, expect=1)


def test_a_delivery_is_evidence_only(project):
    _accept(project)
    kept = {
        name: (project / STATE / name).read_bytes()
        for name in ("intention-dag.yaml", "reality-dag.yaml", "backlog.json")
    }
    ledger = load_evidence_ledger(project / STATE / "evidence.json")

    _deliver(project)

    after = load_evidence_ledger(project / STATE / "evidence.json")
    assert after.records == ledger.records
    # Triage binds to this digest, so no decision goes stale either.
    assert after.digest_payload() == ledger.digest_payload()
    assert {name: (project / STATE / name).read_bytes() for name in kept} == kept


# The setup question


def _init(monkeypatch, root, *args, answers=None):
    class Stdin:
        def isatty(self):
            return answers is not None

    questions = []

    def answer(question):
        questions.append(question)
        return answers if "delivered" in question else ""

    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "stdin", Stdin())
    monkeypatch.setattr("builtins.input", answer)
    monkeypatch.setattr(sys, "argv", ["aio-sdlc", "init", "--empty", *args])
    cli.main()
    config = json.loads((root / CONFIG).read_text(encoding="utf-8"))
    return config, [q for q in questions if "delivered" in q]


@pytest.mark.parametrize(
    ("answer", "choice"), [("1", MERGE), ("2", RELEASE), ("", MERGE)]
)
def test_setup_asks_what_counts_as_delivered(tmp_path, monkeypatch, answer, choice):
    config, questions = _init(monkeypatch, tmp_path, answers=answer)

    assert len(questions) == 1
    assert "merged" in questions[0] and "released" in questions[0]
    assert config["delivered_when"] == choice


def test_setup_suggests_release_for_a_project_that_publishes(tmp_path, monkeypatch):
    assert suggest_delivered_when(tmp_path)[0] == MERGE
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "test.yml").write_text("run: pytest\n", encoding="utf-8")
    assert suggest_delivered_when(tmp_path)[0] == MERGE
    (workflows / "ship.yml").write_text("run: npm publish\n", encoding="utf-8")
    assert suggest_delivered_when(tmp_path) == (RELEASE, "ship.yml publishes releases")

    config, questions = _init(monkeypatch, tmp_path, answers="")
    assert "[2, because ship.yml publishes releases]" in questions[0]
    assert config["delivered_when"] == RELEASE


def test_a_version_tag_suggests_release(tmp_path):
    (tmp_path / "a").write_text("", encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "a")
    git(tmp_path, "commit", "-qm", "a")
    git(tmp_path, "tag", "before-rewrite")
    assert suggest_delivered_when(tmp_path)[0] == MERGE
    git(tmp_path, "tag", "v1.4.0")
    assert suggest_delivered_when(tmp_path)[0] == RELEASE


def test_setup_without_a_person_says_what_it_assumed(tmp_path, monkeypatch, capsys):
    config, questions = _init(monkeypatch, tmp_path)

    assert not questions
    assert config["delivered_when"] == MERGE
    assert "Nobody was asked what counts as delivered" in capsys.readouterr().out


def test_setup_again_keeps_the_choice_and_the_other_settings(tmp_path, monkeypatch):
    _init(monkeypatch, tmp_path, "--delivered-when", "release")
    path = tmp_path / CONFIG
    config = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**config, "runtime": "codex"}), encoding="utf-8")

    again, questions = _init(monkeypatch, tmp_path, answers="1")

    assert not questions
    assert (again["delivered_when"], again["runtime"]) == (RELEASE, "codex")
    changed, _ = _init(monkeypatch, tmp_path, "--delivered-when", "merge")
    assert changed["delivered_when"] == MERGE


def test_an_unknown_choice_fails_closed():
    with pytest.raises(BacklogOperationError, match="merge, release"):
        delivered_when({"delivered_when": "whenever"})
