"""A defect that no approved requirement covers waits for a person's answer."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc import cli as sdlc_cli
from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.drift_triage import DriftTriageEngine
from aio_agentic_sdlc.evidence import load_evidence_ledger
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.qa_findings import findings_digest
from tests.test_evidence import _node
from tests.test_seam_b_findings import FIXTURE, MAPPED_GUID, _workspace

OUTSIDE = "finding-export-encoding"
WORDS = "Yes, exported names must keep their accents."


@pytest.fixture
def project(tmp_path):
    _workspace(tmp_path, _node(MAPPED_GUID))
    return tmp_path


def _qa(project, command, *args, findings=FIXTURE, expect=0):
    result = CliRunner().invoke(
        cli,
        ["qa", command, "--project-path", str(project), "--findings", str(findings)]
        + list(args),
    )
    assert result.exit_code == expect, result.output
    return result.output


def _answer(project, disposition, *args, finding=OUTSIDE, person="Owner", **options):
    return _qa(
        project, "record", "--session-id", "qa-example", "--finding-id", finding,
        "--disposition", disposition, "--reason", WORDS, "--recorded-by", "sdlc_intake",
        *(["--approved-by", person] if person else []), *args, **options,
    )  # fmt: skip


def _waiting(project):
    return sorted((project / ".aio-agentic-sdlc/inbox/findings").glob("*.md"))


def _intention(project):
    return project / ".aio-agentic-sdlc/intention-dag.yaml"


def _finding():
    findings = json.loads(FIXTURE.read_text(encoding="utf-8"))["findings"]
    return next(f for f in findings if f["finding_id"] == OUTSIDE)


def test_an_outside_finding_waits_in_the_inbox_with_its_reproduction(
    project, monkeypatch
):
    before = _intention(project).read_bytes()

    said = _qa(project, "ask")

    (document,) = _waiting(project)  # the one inside approved intent isn't asked
    assert document.name in said
    text = document.read_text(encoding="utf-8")
    for step in _finding()["reproduction"]["steps"]:
        assert step in text
    assert _finding()["expected"] in text and _finding()["actual"] in text
    assert _intention(project).read_bytes() == before
    assert not (project / ".aio-agentic-sdlc/evidence.json").exists()

    # `plan` hands the inbox to the Architect, who must not draft from this one.
    asked = []

    async def architect(files):
        asked.extend(files)

    monkeypatch.chdir(project)
    monkeypatch.setattr(sdlc_cli, "_run_architect_subagent", architect)
    monkeypatch.setattr("sys.argv", ["aio-sdlc", "plan"])
    sdlc_cli.main()
    assert asked == [] and document.is_file()


def test_a_wanted_fix_becomes_a_requirement_that_still_needs_approval(project):
    _qa(project, "ask")

    said = _answer(project, "new-requirement", "--name", "Accents in exports")

    (disposition,) = load_evidence_ledger(
        project / ".aio-agentic-sdlc/evidence.json"
    ).qa_dispositions
    intention = DAGManager.load(str(_intention(project)))
    node = intention.nodes[disposition.intent_id]
    assert node.id in said and node.name == "Accents in exports"
    assert node.intent.approval.state == ApprovalState.REVIEW_REQUIRED
    quote, cited = node.intent.provenance
    assert (quote.source_type.value, quote.statement) == ("human_statement", WORDS)
    assert cited.reference == disposition.source == _finding()["source"]
    (criterion,) = node.intent.acceptance_criteria
    assert criterion.statement == _finding()["expected"]
    assert _waiting(project) == []

    reality = DAGManager.load(str(project / ".aio-agentic-sdlc/reality-dag.yaml"))
    items = DriftTriageEngine(intention, reality).analyze()["items"]
    (item,) = (i for i in items if node.id in i["audit"]["subject_key"])
    assert item["implementation_authorized"] is False


def test_a_fix_is_drafted_only_from_a_persons_words(project):
    before = _intention(project).read_bytes()

    said = _answer(project, "new-requirement", person=None, expect=1)

    assert "a person decides" in said
    assert _intention(project).read_bytes() == before


def test_a_finding_that_is_left_is_not_raised_again(project):
    _qa(project, "ask")
    before = _intention(project).read_bytes()

    _answer(project, "leave")

    (disposition,) = load_evidence_ledger(
        project / ".aio-agentic-sdlc/evidence.json"
    ).qa_dispositions
    assert (disposition.reason, disposition.approved_by) == (WORDS, "Owner")
    assert _intention(project).read_bytes() == before
    assert _waiting(project) == []
    assert "No finding needs an answer" in _qa(project, "ask")
    assert _waiting(project) == []
    assert "already has disposition leave" in _answer(
        project, "new-requirement", expect=1
    )
    assert _intention(project).read_bytes() == before


def test_an_outside_finding_is_never_handed_to_the_board(project):
    assert "Invalid value" in _answer(project, "bug-handoff", expect=2)
    for said in (_qa(project, "ask"), _answer(project, "new-requirement")):
        assert "backlog-export" not in said and "Bug" not in said


def test_a_defect_in_approved_intent_gets_no_second_requirement(project):
    said = _answer(project, "new-requirement", finding="finding-rounding", expect=1)
    assert "Use revert-node" in said


def test_a_requirement_that_waits_for_approval_is_decided_first(tmp_path):
    node = _node(MAPPED_GUID)
    node.intent.approval.state = ApprovalState.REVIEW_REQUIRED
    node.intent.approval.approved_by = None
    node.intent.approval.approved_at = None
    _workspace(tmp_path, node)

    _qa(tmp_path, "ask")

    asked = next(d for d in _waiting(tmp_path) if "Decide that first" in d.read_text())
    assert "--disposition leave" in asked.read_text()
    assert "--disposition new-requirement" not in asked.read_text()
    assert "Decide on that requirement first" in _answer(
        tmp_path, "new-requirement", finding="finding-rounding", expect=1
    )


def test_an_interrupted_answer_can_be_given_again(project, monkeypatch):
    from aio_agentic_sdlc import outside_findings

    def interrupted(*_args, **_options):
        raise OSError("disk full")

    with monkeypatch.context() as patched:
        patched.setattr(outside_findings, "record_disposition", interrupted)
        _answer(project, "new-requirement", expect=1)
    nodes = len(DAGManager.load(str(_intention(project))).nodes)

    _answer(project, "new-requirement")

    assert len(DAGManager.load(str(_intention(project))).nodes) == nodes


def test_two_findings_with_one_title_wait_in_two_documents(project):
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    twin = json.loads(json.dumps(_finding()))
    twin["finding_id"] = "finding-twin"
    twin["source"] = "agentic-qa-kit:session=qa-example;finding=finding-twin"
    document["findings"].append(twin)
    document["digest"] = findings_digest(document)
    path = Path(project) / "findings.json"
    path.write_text(json.dumps(document), encoding="utf-8")

    _qa(project, "ask", findings=path)

    assert len(_waiting(project)) == 2
