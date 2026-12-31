"""Seam C: a playbook brief proposes requirements and approves nothing."""

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.intent_store import answer_question_file, decide_intent_file
from aio_agentic_sdlc.playbook_brief import (
    BRIEF_FILE,
    BriefError,
    decision_node_id,
    parse_brief,
    propose_from_brief,
)
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, ensure_workspace

FIXTURE = Path(__file__).parent / "fixtures" / "seam-c" / "brief.md"
# The playbook holds the same file. Change both, in step, or neither.
FIXTURE_SHA256 = "0fe66c16f0c73ea07ff11f05645e0dc24c8ac38ce07c88918067896b9b9da0da"
TEXT = FIXTURE.read_bytes().decode("utf-8")
SOURCE = "agentic-product-playbook:project=release-notes-helper;decision="
NOW = datetime(2026, 12, 29, tzinfo=UTC)
WORKFLOW, ARCHITECTURE = (decision_node_id(SOURCE + n) for n in ("0006", "0007"))


@pytest.fixture
def project(tmp_path):
    ensure_workspace(tmp_path)
    return tmp_path


def _propose(root, text=TEXT, ids=None, write=True):
    report = propose_from_brief(
        root, parse_brief(text), decision_ids=ids, write=write, at=NOW
    )
    return {item["id"]: item["result"] for item in report["decisions"]}, report["notes"]


def _dag(root):
    return DAGManager.load(str(root / INTENTION_DAG_FILE))


def _decide(root, node_id, state):
    (question,) = _dag(root).nodes[node_id].intent.ambiguities
    answer_question_file(
        root / INTENTION_DAG_FILE,
        node_id,
        question=question.question,
        answer="It is tested.",
        answered_by="T",
        answered_at=NOW,
        expected_revision=1,
        generator_version="t",
    )
    decide_intent_file(
        root / INTENTION_DAG_FILE,
        node_id,
        state=state,
        decided_by="T",
        decided_at=NOW,
        rationale="ok",
        expected_revision=2,
        generator_version="t",
    )


def test_the_fixture_is_the_playbooks_file():
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == FIXTURE_SHA256
    assert len(parse_brief(TEXT).decisions) == 6


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("product-playbook-brief/v1", "product-playbook-brief/v2"),
        ("profile: internal-tool", "profile: internal-tool\nowner: me"),
        ("profile: internal-tool\n", ""),
        ("stage: mvp\nprofile", "stage: beta\nprofile"),
        ("    evidence: strong", "    evidence: certain"),
        ('generated: "2026-12-25"', "generated: 2026-12-25"),
        ("  result: go", "  result: null"),
        ('depends_on: ["0006"]', 'depends_on: ["0005"]'),
        ('depends_on: ["0003"]', 'depends_on: ["0007"]'),
        ('- id: "0002"', '- id: "0001"'),
        ("decision=0004", "decision=0009"),
        ("stage: mvp\nprofile", "stage: mvp\nstage: poc\nprofile"),
        ("\n---\n", "\n"),
        ('title: "Architecture"', 'title: "Architecture'),
    ],
)
def test_a_malformed_brief_is_refused(old, new):
    assert old in TEXT
    with pytest.raises(BriefError):
        parse_brief(TEXT.replace(old, new, 1))


def test_each_decision_becomes_one_requirement_that_waits_for_approval(project):
    results, notes = _propose(project)

    assert set(results.values()) == {"new"} and not notes
    dag = _dag(project)
    assert len(dag.nodes) == 6
    kinds = {}
    for node in dag.nodes.values():
        assert node.intent.approval.state == ApprovalState.REVIEW_REQUIRED
        assert node.intent.ambiguities[0].status == "open"
        kinds[node.name] = node.intent.provenance[0].source_type.value
    assert kinds["Core workflow and not-now list"] == "human_statement"
    assert kinds["Architecture"] == "conversation"
    order = {(edge.source, edge.type.value, edge.target) for edge in dag.edges}
    assert (ARCHITECTURE, "depends_on", WORKFLOW) in order and len(order) == 4


def test_a_preview_writes_nothing_and_a_person_can_pick(project):
    _propose(project, write=False)
    assert not (project / INTENTION_DAG_FILE).exists()

    results, notes = _propose(project, ids=["0006"])
    assert results == {"0006": "new"}
    assert list(_dag(project).nodes) == [WORKFLOW]
    assert notes == ["0006 builds on 0003, which is not a requirement here."]
    with pytest.raises(BriefError, match="0099"):
        _propose(project, ids=["0099"])


def test_a_later_brief_revises_what_waits_and_repeats_nothing(project):
    _propose(project)
    assert set(_propose(project)[0].values()) == {"unchanged"}

    later = TEXT.replace(
        'status: proposed\n    statement: "One',
        'status: accepted\n    statement: "Just one',
    )
    results, _ = _propose(project, later)

    assert results.pop("0007") == "revised" and set(results.values()) == {"unchanged"}
    node = _dag(project).nodes[ARCHITECTURE]
    assert node.intent.provenance[0].source_type.value == "human_statement"
    assert node.description.startswith("Just one")
    assert node.intent.acceptance_criteria[0].statement == node.description
    assert [r.revision for r in node.intent.revision_history] == [1, 2]
    assert len(_dag(project).nodes) == 6


@pytest.mark.parametrize("state", [ApprovalState.APPROVED, ApprovalState.REJECTED])
def test_what_a_person_decided_is_never_changed(project, state):
    _propose(project, ids=["0006"])
    _decide(project, WORKFLOW, state)
    before = _dag(project).nodes[WORKFLOW]

    results, notes = _propose(project, TEXT.replace("Core workflow: draft", "Send"))

    assert results["0006"] == "decided"
    assert _dag(project).nodes[WORKFLOW] == before
    frozen = [
        note for note in notes if "approved requirement takes no new link" in note
    ]
    assert len(frozen) == (2 if state == ApprovalState.APPROVED else 0)


def test_a_superseded_decision_is_named(project):
    _propose(project)
    start = TEXT.index('  - id: "0007"')
    _, notes = _propose(project, TEXT[:start] + TEXT[TEXT.index("---\n\n# Product") :])
    assert len(notes) == 1 and "'Architecture' comes from decision 0007" in notes[0]


def test_the_command_reads_the_projects_brief(project):
    (project / BRIEF_FILE).parent.mkdir()
    (project / BRIEF_FILE).write_bytes(FIXTURE.read_bytes())
    command = ["propose-brief", "--project-path", str(project), "--decision", "0007"]

    shown = CliRunner().invoke(cli, command)
    assert shown.exit_code == 0 and "Nothing was written." in shown.output
    written = CliRunner().invoke(cli, [*command, "--write"])
    assert written.exit_code == 0 and "Nothing is approved." in written.output
    assert list(_dag(project).nodes) == [ARCHITECTURE]
