"""A separate agent tries to break each build before a person sees it."""

import json
from pathlib import Path

import pytest

from aio_agentic_sdlc import cli, core, orchestrator_loop, qa_step
from aio_agentic_sdlc.agent_runtime import AgentRuntimeError
from aio_agentic_sdlc.closed_loop_demo import DEMO_INTENT_ID
from aio_agentic_sdlc.config import load_config, save_config
from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.evidence import EVIDENCE_LEDGER_FILE
from aio_agentic_sdlc.orchestrator_loop import AWAITING_EVIDENCE
from aio_agentic_sdlc.qa_step import ADDED_APPROVALS, QA_BLOCKERS, QA_INSTRUCTIONS
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE

from .accepted_project import git
from .test_closed_loop_demo import _project_with_node

TASK = "Investigate implementation for Component 'Token Verifier'"
REPRODUCTION = "verify_token('a', 'a\\n') returns True. It should return False."
FAILURE = f"I tried a newline.\n\nQA FAILED\n{REPRODUCTION}"

RECEIPT_MARK = "# aio-sdlc-mapping-" + "approval:"


class Agents:
    """Stands in for the runtime and answers builder and QA sessions in turn."""

    def __init__(self, checks, build=None):
        self.checks = list(checks)
        self.build = build
        self.builder_orders = []
        self.qa_orders = []

    async def __call__(self, instructions, order):
        if instructions == QA_INSTRUCTIONS:
            self.qa_orders.append(order)
            answer = self.checks.pop(0)
            return answer() if callable(answer) else answer
        self.builder_orders.append(order)
        if self.build is None or len(self.builder_orders) == 1:
            Path("src/tokens.py").write_text(
                f"BUILD = {len(self.builder_orders)}\n", encoding="utf-8"
            )
        return self.build or "I built it."


@pytest.fixture
def apply(tmp_path, monkeypatch, capsys):
    _project_with_node(tmp_path, approve=True)
    monkeypatch.chdir(tmp_path)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "init")
    core.add_item(TASK, 3, 2, "Reconciliation", "Build it.")
    backlog = core.load_backlog()
    backlog["nodes"][TASK].update(
        action="investigate_intent",
        canonical_intent_id=DEMO_INTENT_ID,
        implementation_authorized=True,
    )
    core.save_backlog(backlog)
    monkeypatch.setattr(orchestrator_loop, "ingest_diff", lambda _decisions: None)

    def run(*checks, build=None):
        agents = Agents(checks, build)
        monkeypatch.setattr(orchestrator_loop, "run_agent", agents)
        cli.apply_cmd(None)
        return agents, core.load_backlog()["nodes"][TASK], capsys.readouterr().out

    return run


def test_apply_gives_the_requirement_and_the_change_to_another_agent(apply):
    agents, item, output = apply("QA PASSED\nI tried newlines and accents.")

    (order,) = agents.qa_orders
    assert "Requirement: Token Verifier" in order
    assert "TOKEN-AC1" in order
    assert "+++ b/src/tokens.py" in order and "+BUILD = 1" in order
    assert "I built it." in order
    # The builder's rules are not the QA agent's.
    assert "Change source code and tests only" not in order
    assert item["blockers"] == [AWAITING_EVIDENCE]
    assert item["qa"]["verdict"] == "passed"
    assert "looked for a failure and found none" in output


def test_the_change_includes_edits_and_work_the_builder_committed(apply):
    Path("src/app.py").write_text("OLD = 1\n", encoding="utf-8")
    git(".", "add", "-A")
    git(".", "commit", "-qm", "app")
    base = qa_step.snapshot()
    Path("src/app.py").write_text("NEW = 1\n", encoding="utf-8")
    git(".", "commit", "-qam", "built")

    change = qa_step.describe_change(base)
    assert "-OLD = 1" in change and "+NEW = 1" in change


def test_the_change_leaves_out_earlier_work_that_nobody_committed(apply):
    Path("src/app.py").write_text("OLD = 1\n", encoding="utf-8")
    git(".", "add", "-A")
    git(".", "commit", "-qm", "app")
    Path("src/app.py").write_text("OLD = 1\nEARLIER = 1\n", encoding="utf-8")
    Path("src/earlier.py").write_text("ALSO_EARLIER = 1\n", encoding="utf-8")
    status = git(".", "status", "--porcelain")

    base = qa_step.snapshot()
    assert git(".", "status", "--porcelain") == status
    Path("src/app.py").write_text("OLD = 1\nEARLIER = 1\nNEW = 1\n", "utf-8")
    Path("src/new.py").write_text("ALSO_NEW = 1\n", encoding="utf-8")

    change = qa_step.describe_change(base)
    assert "+NEW = 1" in change and "+ALSO_NEW = 1" in change
    assert "+EARLIER" not in change and "ALSO_EARLIER" not in change


def test_a_failure_returns_to_the_builder_with_its_reproduction(apply):
    agents, item, output = apply(FAILURE, "QA PASSED\nThe newline is rejected.")

    first, second = agents.builder_orders
    assert REPRODUCTION not in first
    assert REPRODUCTION in second and "Requirement: Token Verifier" in second
    assert "BUILD = 2" in agents.qa_orders[1]
    assert item["blockers"] == [AWAITING_EVIDENCE]
    assert item["qa"]["returned_to_builder"] == 1
    assert "went back to the builder once" in output


def test_after_two_returns_a_person_is_asked(apply):
    agents, item, output = apply(FAILURE, FAILURE, FAILURE)

    assert len(agents.builder_orders) == 3
    assert item["blockers"] == [QA_BLOCKERS["failed"]]
    assert "a person must look at it" in output and REPRODUCTION in output
    core.remove_blocker(TASK, "QA failed")
    assert core.load_backlog()["nodes"][TASK]["status"] == "New"


def test_a_builder_that_stands_by_its_work_goes_to_a_person(apply):
    reply = "The report is wrong: a newline is not a token character."
    agents, item, output = apply(FAILURE, build=reply)

    assert len(agents.builder_orders) == 2 and len(agents.qa_orders) == 1
    assert item["blockers"] == [QA_BLOCKERS["failed"]]
    assert REPRODUCTION in output and reply in output


def _crash():
    raise AgentRuntimeError("the command exited with 1")


@pytest.mark.parametrize(
    "answer", ["Looks fine to me.", "", "QA FAILED\n", _crash], ids=str
)
def test_no_usable_verdict_is_not_a_pass(apply, answer):
    agents, item, _ = apply(answer)

    assert len(agents.builder_orders) == 1
    assert item["blockers"] == [QA_BLOCKERS["unclear"]]


def _record_evidence():
    Path(".aio-agentic-sdlc/evidence.json").write_text(
        json.dumps({"schema_version": 1, "records": []}), encoding="utf-8"
    )
    return "QA PASSED\nAnd I recorded it."


def _approve_mapping():
    Path("src/tokens.py").write_text(
        f"# aio-sdlc-node: {DEMO_INTENT_ID}\nBUILD = 1\n", encoding="utf-8"
    )
    return "QA PASSED\nAnd I mapped it."


@pytest.mark.parametrize("overstep", [_record_evidence, _approve_mapping])
def test_the_qa_agent_never_accepts_the_work(apply, overstep):
    agents, item, output = apply(overstep)

    assert "do not record evidence" in agents.qa_orders[0]
    assert item["blockers"] == [QA_BLOCKERS["overstepped"]]
    assert "Review that change before anything else" in output


def test_a_pass_records_no_evidence_and_no_approval(apply):
    _, item, _ = apply("QA PASSED\nFine.")

    assert not Path(".aio-agentic-sdlc/evidence.json").exists()
    assert item["status"] == "Blocked" and "approval" not in item


def test_the_report_says_whether_an_evidence_ledger_was_kept(apply):
    def with_the_kit():
        session = Path(".agentic-qa/sessions/one")
        session.mkdir(parents=True)
        (session / "attempt.json").write_text("{}", encoding="utf-8")
        return "QA PASSED\nFine."

    _, item, output = apply("QA PASSED\nFine.")
    assert item["qa"]["evidence_ledger"] is None
    assert "No evidence ledger was kept" in output

    core.remove_blocker(TASK, "Awaiting evidence")
    Path("src/tokens.py").unlink()
    _, item, output = apply(with_the_kit, build=None)
    assert item["qa"]["evidence_ledger"] == ".agentic-qa"
    assert "evidence ledger is in .agentic-qa/" in output


def test_the_report_says_when_the_check_changed_project_files(apply):
    def fix_it():
        Path("src/tokens.py").write_text("FIXED = 1\n", encoding="utf-8")
        return "QA PASSED\nI fixed it."

    _, _, output = apply(fix_it)
    assert "Project files changed while it ran" in output


def test_the_step_can_be_turned_off(apply):
    save_config({**load_config(), "qa_step": "off"})
    agents, item, _ = apply()

    assert not agents.qa_orders
    assert item["blockers"] == [AWAITING_EVIDENCE] and "qa" not in item


def test_an_unknown_setting_fails_before_anything_is_built(apply, monkeypatch):
    save_config({**load_config(), "qa_step": "sometimes"})
    with pytest.raises(BacklogOperationError, match="on, off"):
        qa_step.qa_step_enabled()
    with pytest.raises(SystemExit):
        apply()
    assert not Path("src/tokens.py").exists()


@pytest.mark.parametrize(
    "said, shown",
    [
        ("CODE RUN: YES\n", "It says it ran the code or its tests."),
        ("**CODE RUN: NO**\n", "It only read the code and ran nothing."),
        ("", "It did not say whether it ran the code."),
    ],
)
def test_a_pass_says_whether_the_code_was_run(apply, said, shown):
    _, item, output = apply(f"{said}QA PASSED\nFine.")

    assert item["qa"]["verdict"] == "passed"
    assert shown in output


@pytest.mark.parametrize(
    "reply",
    [
        f"QA FAILED\n{REPRODUCTION}\nQA FAILED",
        f"{REPRODUCTION}\n\nCODE RUN: NO\n**QA FAILED**",
        f"QA FAILED\n{REPRODUCTION}",
    ],
)
def test_the_reproduction_counts_wherever_the_verdict_is(reply):
    assert qa_step.read_verdict(reply) == (qa_step.FAILED, REPRODUCTION)


def test_a_pass_keeps_what_was_and_was_not_checked(apply):
    checked = "I tried accents. I could not check timing."
    _, item, output = apply(f"{checked}\nCODE RUN: YES\nQA PASSED")

    assert item["qa"]["report"] == checked
    assert checked in output


def test_work_let_go_on_after_a_failure_carries_the_reproduction(apply):
    apply(FAILURE, FAILURE, FAILURE)
    core.remove_blocker(TASK, QA_BLOCKERS["failed"])

    agents, _, _ = apply("QA PASSED\nFine.")

    assert REPRODUCTION in agents.builder_orders[0]


def test_a_missing_verdict_is_asked_for_again_on_the_same_build(apply):
    apply(FAILURE, _crash)
    core.remove_blocker(TASK, "QA gave no verdict")

    agents, item, output = apply(FAILURE, "QA PASSED\nFixed.")

    assert "+BUILD = 2" in agents.qa_orders[0]
    (order,) = agents.builder_orders  # only because this check found a failure
    assert REPRODUCTION in order
    assert item["qa"]["verdict"] == "passed"
    assert item["qa"]["returned_to_builder"] == 1


def test_a_missing_verdict_after_unblocking_still_needs_a_person(apply):
    _, _, output = apply(_crash)
    assert "To have an agent check it again" in output
    core.remove_blocker(TASK, "QA gave no verdict")

    agents, item, _ = apply(_crash)

    assert agents.builder_orders == []
    assert item["blockers"] == [QA_BLOCKERS["unclear"]]


def test_the_check_covers_a_build_that_was_committed_meanwhile(apply):
    apply(_crash)
    git(".", "add", "-A")
    git(".", "commit", "-qm", "the build")
    core.remove_blocker(TASK, "QA gave no verdict")

    agents, _, _ = apply("QA PASSED\nFine.")

    assert "+BUILD = 1" in agents.qa_orders[0]


def test_a_failure_is_kept_when_the_builder_then_changes_nothing(apply):
    reply = "The report is wrong."
    apply(FAILURE, build=reply)
    core.remove_blocker(TASK, QA_BLOCKERS["failed"])
    # The stand-in writes the same file again, so nothing changes.
    _, item, _ = apply(build=reply)

    assert item["blockers"] == [orchestrator_loop.NO_CHANGES]
    assert item["qa"]["verdict"] == "failed"
    assert REPRODUCTION in item["qa"]["report"]


@pytest.mark.parametrize(
    "reply",
    [f"Verdict: QA FAILED\n{REPRODUCTION}", f"**QA FAILED**: {REPRODUCTION}"],
)
def test_common_ways_to_write_a_failure_count(reply):
    verdict, report = qa_step.read_verdict(reply)
    assert verdict == "failed" and REPRODUCTION in report


def test_a_pass_with_a_condition_is_not_a_pass():
    assert qa_step.read_verdict("QA PASSED: except for accents")[0] == "unclear"


def _approve_in_dag(_order):
    path = Path(INTENTION_DAG_FILE)
    text = path.read_text("utf-8")
    path.write_text(text.replace("name: Token Verifier", "name: Token Maker"), "utf-8")


def _add_receipt(_order):
    Path("src/extra.py").write_text(f"{RECEIPT_MARK} {{}}\n", encoding="utf-8")


def _add_evidence(_order):
    path = Path(EVIDENCE_LEDGER_FILE)
    path.write_text(json.dumps({"schema_version": 1, "records": [{}]}), "utf-8")


@pytest.mark.parametrize(
    ("forge", "where"),
    [
        (_approve_in_dag, "requirement 'Token Maker'"),
        (_add_receipt, "a mapping approval in the source code"),
        (_add_evidence, EVIDENCE_LEDGER_FILE),
    ],
)
def test_an_approval_that_a_build_added_holds_the_task(
    apply, monkeypatch, forge, where
):
    build = Agents.__call__

    async def building(self, instructions, order):
        if instructions != QA_INSTRUCTIONS:
            forge(order)
        return await build(self, instructions, order)

    monkeypatch.setattr(Agents, "__call__", building)

    _, item, output = apply("QA PASSED")

    (held,) = [b for b in item["blockers"] if b.startswith(ADDED_APPROVALS)]
    assert where in held and held in output
    assert item["status"] == "Blocked"


def test_code_that_moves_or_goes_with_its_receipt_holds_nothing(apply, monkeypatch):
    for name in ("old", "gone"):
        Path(f"src/{name}.py").write_text(f"{RECEIPT_MARK} {name}\n", encoding="utf-8")
    git(".", "add", "-A")
    git(".", "commit", "-qm", "mapped")
    build = Agents.__call__

    async def moving(self, instructions, order):
        if instructions != QA_INSTRUCTIONS:
            Path("src/old.py").rename("src/new.py")
            Path("src/gone.py").unlink()
        return await build(self, instructions, order)

    monkeypatch.setattr(Agents, "__call__", moving)

    _, item, _output = apply("QA PASSED")

    assert item["blockers"] == [AWAITING_EVIDENCE]


def test_work_that_left_the_diff_stays_held_after_an_added_approval(
    tmp_path, monkeypatch
):
    _project_with_node(tmp_path, approve=True)
    monkeypatch.chdir(tmp_path)
    core.add_item(TASK, 3, 2, "Reconciliation", "Build it.")
    backlog = core.load_backlog()
    backlog["nodes"][TASK].update(
        action="investigate_intent",
        canonical_intent_id="11111111-1111-4111-8111-111111111111",
        origin="diff",
        status="Blocked",
        blockers=[AWAITING_EVIDENCE, f"{ADDED_APPROVALS}: look."],
    )
    core.save_backlog(backlog)
    save_config({**load_config(), "approval_mode": "bypass"})

    orchestrator_loop.ingest_diff(None)

    item = core.load_backlog()["nodes"][TASK]
    assert (item["status"], item["blockers"]) == (
        "Blocked",
        [f"{ADDED_APPROVALS}: look."],
    )
