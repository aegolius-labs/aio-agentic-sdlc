"""A requirement that can't be built stops, says why, and waits for a decision."""

import json

import pytest

from aio_agentic_sdlc import agent_runtime
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.document_intake import VARIANCE_INSTRUCTIONS
from aio_agentic_sdlc.orchestrator_loop import work_order
from aio_agentic_sdlc.qa_step import QA_INSTRUCTIONS
from aio_agentic_sdlc.variance import VARIANCE_BLOCKER, variance_report
from tests.seen import seen

from .test_agent_runtime import _fake_cli
from .test_two_runtime_state import (
    DECISIONS,
    INTENTION,
    REALITY,
    REQUIREMENTS,
    STATE,
    Project,
    _now,
)

OBJECTING_AGENT = """\
import json, pathlib, sys

order = sys.stdin.read()
if {qa!r} in order:
    print("QA PASSED\\nThe stand-in checked nothing.")
    raise SystemExit
log = pathlib.Path({log!r})
seen = log.read_text(encoding="utf-8") if log.exists() else ""
with log.open("a", encoding="utf-8") as calls:
    calls.write(json.dumps({{"work_order": order}}) + "\\n")
print("I read the requirement.")
if not seen:
    print("\\n**VARIANCE REPORT**\\n\\nTokens can't be verified without a key. Which key?")
"""


@pytest.fixture
def project(tmp_path):
    made = Project(tmp_path)
    _fake_cli(
        tmp_path,
        "claude",
        OBJECTING_AGENT.format(log=str(made.log), qa=QA_INSTRUCTIONS),
    )
    return made


def _nodes(project):
    path = project.root / STATE / "backlog.json"
    return json.loads(path.read_text(encoding="utf-8"))["nodes"]


def _revise_and_approve(project, node_id):
    dag = DAGManager.load(str(project.root / INTENTION))
    payload = dag.get_node(node_id).intent.model_dump(mode="json", exclude_none=True)
    payload["approval"] = {"state": "review_required"}
    payload["revision_history"].append(
        {**payload["revision_history"][-1], "revision": 3, "recorded_at": _now()}
    )
    (project.root / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    project.run(
        "dag_cli", "intent", "set", "--file", INTENTION, "--node-id", node_id,
        "--payload-file", "payload.json", "--expected-revision", "2",
    )  # fmt: skip
    project.run(
        "dag_cli", "intent", "decide", "--file", INTENTION, "--node-id", node_id,
        "--state", "approved", "--decided-by", "Test Reviewer",
        "--decided-at", _now(), "--rationale", "Clear now.",
        "--expected-revision", "3", *seen(project.root / INTENTION, node_id),
    )  # fmt: skip
    project.run(
        "dag_cli", "triage-decide", "--intention", INTENTION, "--reality", REALITY,
        "--decisions", DECISIONS, "--subject-key", f"intent:{node_id}",
        "--classification", "missing_implementation", "--rationale", "Still missing.",
        "--evidence", "src", "--decided-by", "Test Reviewer", "--decided-at", _now(),
    )  # fmt: skip


def test_a_variance_report_holds_the_task_until_the_intent_is_revised(project):
    output = project.apply("claude")

    ((name, held),) = [i for i in _nodes(project).items() if i[1].get("variance")]
    node_id = held["canonical_intent_id"]
    assert held["status"] == "Blocked"
    assert held["blockers"] == [VARIANCE_BLOCKER]
    assert "Apply stopped at" in output
    assert "Tokens can't be verified without a key. Which key?" in output
    document = project.root / held["variance"]["document"]
    assert document.parent == project.root / STATE / "inbox"
    text = document.read_text(encoding="utf-8")
    assert text.startswith(f"# Variance report: {REQUIREMENTS[node_id]}\n")
    assert node_id in text and "Which key?" in text

    # The next apply takes the other requirement and keeps this one held.
    project.apply("claude")
    assert _nodes(project)[name]["blockers"] == [VARIANCE_BLOCKER]
    other = next(n for i, n in REQUIREMENTS.items() if i != node_id)
    assert f"Requirement: {other}" in project.calls()[1]["work_order"]
    assert "no triage-authorized work" in project.apply("claude")

    _revise_and_approve(project, node_id)
    project.apply("claude")
    released = _nodes(project)[name]
    assert f"Requirement: {REQUIREMENTS[node_id]}" in project.calls()[2]["work_order"]
    assert "variance" not in released
    assert VARIANCE_BLOCKER not in released["blockers"]


def test_a_person_can_release_a_task_when_the_report_is_wrong(project):
    project.apply("claude")
    name = next(n for n, i in _nodes(project).items() if i.get("variance"))

    project.run("cli", "unblock", name, VARIANCE_BLOCKER)
    output = project.apply("claude")

    assert "Apply executed" in output
    assert not [i for i in _nodes(project).values() if i.get("variance")]


@pytest.mark.parametrize(
    ("reply", "report"),
    [
        ("Done.\nVARIANCE REPORT\nNo key.", "No key."),
        ("## Variance report:\n\nNo key.\n", "No key."),
        ("VARIANCE REPORT\n", "The agent gave no details."),
        ("There is no variance report, all tests pass.", None),
        ("", None),
        (None, None),
    ],
)
def test_only_a_heading_of_its_own_starts_a_report(reply, report):
    assert variance_report(reply) == report


def test_agents_are_told_how_to_report_and_what_to_do_with_a_report():
    order = work_order({"description": "Add a command"})

    assert "a line that says only VARIANCE REPORT" in order
    # An agent that repeats its work order has not reported a variance.
    assert variance_report(order) is None
    assert "can't be built as written" in " ".join(VARIANCE_INSTRUCTIONS.split())


@pytest.mark.asyncio
async def test_the_command_runtime_shows_and_returns_the_reply(tmp_path, capsys):
    import sys

    script = "import sys; sys.stdin.read(); print('caf\\u00e9'); print('x' * 200000)"
    runtime = agent_runtime.CommandRuntime([sys.executable, "-X", "utf8", "-c", script])

    reply = await runtime.run("s", "p" * 200000)

    assert reply.replace("\r\n", "\n") == "caf\u00e9\n" + "x" * 200000 + "\n"
    assert "x" * 200000 in capsys.readouterr().out
