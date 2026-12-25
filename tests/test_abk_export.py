"""ROADMAP M5, Seam A forward: authorized work projects into an ABK manifest.

`tests/fixtures/seam-a/work.json` is byte-identical to the copy in
agentic-backlog-kit, whose test validates its manifest with the kit's own
engine. If this test fails, the seam moved: update both fixtures together and
say so in the change.
"""

import copy
import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc.abk_export import (
    CONTRACT,
    CONTRACT_VERSION,
    AbkExportError,
    _card,
    export_abk_manifest,
    framework_scores,
    newly_finished,
)
from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_models import Edge, EdgeType
from aio_agentic_sdlc.diffing_engine import DiffingEngine
from aio_agentic_sdlc.drift_triage import (
    DriftTriageEngine,
    TriageDecision,
    TriageDecisionSet,
)
from aio_agentic_sdlc.evidence import (
    AcceptanceRefusal,
    EvidenceEvaluator,
    EvidenceLedger,
    load_evidence_ledger,
    record_evidence,
)
from aio_agentic_sdlc.intent_ir import ApprovalState
from tests.test_evidence import _manager, _node, _record
from tests.test_seam_b_findings import BEFORE, MAPPED_GUID, _revert

FIXTURE = Path(__file__).parent / "fixtures" / "seam-a" / "work.json"
GUID = "3f2b8c1e-6d4a-4b7e-9c2f-8a1d5e6f7a90"
UNAPPROVED = "9d0e1f2a-3b4c-4d5e-8f60-718293a4b5c6"


def _fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _scenario(*, recorded=False):
    approved = _node(GUID)
    unapproved = _node(UNAPPROVED)
    unapproved.intent.approval.state = ApprovalState.REVIEW_REQUIRED
    unapproved.intent.approval.approved_by = None
    unapproved.intent.approval.approved_at = None
    intention = _manager(approved, unapproved)
    reality = _manager(_node(GUID), _node(UNAPPROVED))
    ledger = EvidenceLedger(records=[_record(approved)] if recorded else [])
    return intention, reality, EvidenceEvaluator(ledger)


def test_fixture_pins_the_contract():
    fixture = _fixture()

    assert fixture["contract"] == CONTRACT
    assert fixture["contract_version"] == CONTRACT_VERSION


def test_authorized_work_exports_exactly_the_pinned_manifest():
    fixture = _fixture()
    intention, reality, evidence = _scenario()

    manifest = export_abk_manifest(
        intention, reality, fixture["base_manifest"], evidence=evidence
    )

    assert manifest == fixture["manifest"]
    guid_items = [item for item in manifest["items"] if item.get("guid")]
    assert [item["guid"] for item in guid_items] == [GUID]
    assert UNAPPROVED not in json.dumps(manifest)


def _exported(intention, reality, **options):
    base = _fixture()["base_manifest"]
    manifest = export_abk_manifest(intention, reality, base, **options)
    return next(item for item in manifest["items"] if item.get("guid"))


def _assert_readable(item):
    text = f"{item['title']}\n{item['description']}"
    assert item["guid"] not in text
    for jargon in ("canonical", "GUID", "deterministic", "dag-tool", "mapping"):
        assert jargon not in text


def test_a_card_for_unbuilt_work_says_what_to_build():
    node = _node(GUID)
    node.description = "Shows one number on the dashboard."
    intention, reality = _manager(node), _manager()
    key = f"intent:{GUID}"
    decision = TriageDecision(
        subject_key=key,
        classification="missing_implementation",
        rationale="No code yet.",
        evidence=["src"],
        decided_by="Owner",
        decided_at="2026-12-24T00:00:00+00:00",
        subject_digest=DriftTriageEngine(intention, reality).subject_digest(
            key, "investigate_intent", [GUID]
        ),
    )

    item = _exported(
        intention,
        reality,
        decisions=TriageDecisionSet(schema_version=2, decisions=[decision]),
    )

    assert item["title"] == "Build Widget"
    assert item["description"] == (
        "Shows one number on the dashboard.\n\n"
        "This is approved, and no code is recorded for it yet."
    )
    _assert_readable(item)


def test_a_card_for_unproven_work_lists_what_is_not_proven():
    intention, reality, evidence = _scenario()

    item = _exported(intention, reality, evidence=evidence)

    assert item["title"] == "Finish and verify Widget"
    assert "- The widget renders." in item["description"]
    _assert_readable(item)


def test_a_card_for_reopened_work_names_the_defect_but_not_its_details(tmp_path):
    node = _node(MAPPED_GUID)
    intention = _manager(node)
    ledger_path = tmp_path / "evidence.json"
    test = next(
        r
        for r in node.intent.acceptance_criteria[0].required_evidence
        if r.startswith("test:")
    )
    record_evidence(
        ledger_path, intention, _record(node, reference=test, recorded_at=BEFORE)
    )
    _revert(ledger_path, intention)
    ledger = load_evidence_ledger(ledger_path)
    (finding,) = ledger.qa_dispositions

    item = _exported(
        intention, _manager(_node(MAPPED_GUID)), evidence=EvidenceEvaluator(ledger)
    )

    assert item["title"] == "Fix Widget: QA found a defect"
    assert f"- {finding.title}" in item["description"]
    for step in finding.defect.steps:
        assert step not in item["description"]
    _assert_readable(item)


def test_a_card_for_refused_work_leaves_out_what_the_person_said():
    node = _node(GUID)
    criterion = node.intent.acceptance_criteria[0]
    refusal = AcceptanceRefusal(
        intent_id=GUID,
        criterion_id=criterion.id,
        task="Verify acceptance",
        reason="The Acme account is broken.",
        refused_by="Test Reviewer",
        recorded_at="2026-12-24T12:00:00+00:00",
    )
    item = _exported(
        _manager(node),
        _manager(_node(GUID)),
        evidence=EvidenceEvaluator(EvidenceLedger(refusals=[refusal])),
    )

    assert item["title"] == f"Fix {node.name}: sent back at acceptance"
    assert criterion.statement in item["description"]
    for private in ("Acme", "Test Reviewer", "QA"):
        assert private not in item["title"] + item["description"]
    _assert_readable(item)


def test_a_card_for_drifted_work_says_what_differs():
    node = _node(GUID)
    node.domain = "web"
    observed = _node(GUID)
    observed.domain = "data"
    task = DiffingEngine(_manager(node), _manager(observed)).calculate_diff()
    (task,) = task["nodes"].values()

    title, description = _card(node, task, None)

    assert title == "Update Widget to match its design"
    assert description.endswith("- Domain drift: intention 'web', reality 'data'")


def test_manual_items_and_team_execution_state_survive_a_reexport():
    fixture = _fixture()
    intention, reality, evidence = _scenario()
    base = copy.deepcopy(fixture["manifest"])
    exported = next(item for item in base["items"] if item.get("guid"))
    exported["status"] = "In Progress"
    exported["sprint"] = "Sprint 4"

    again = export_abk_manifest(intention, reality, base, evidence=evidence)

    assert again["items"][0] == fixture["base_manifest"]["items"][0]
    item = next(item for item in again["items"] if item.get("guid"))
    assert (item["id"], item["status"], item["sprint"]) == (
        exported["id"],
        "In Progress",
        "Sprint 4",
    )


def test_finished_work_stays_done_until_its_issue_is_observed_closed():
    fixture = _fixture()
    intention, reality, evidence = _scenario(recorded=True)

    kept = export_abk_manifest(
        intention, reality, fixture["manifest"], evidence=evidence
    )
    item = next(item for item in kept["items"] if item.get("guid"))
    assert item["status"] == "Done"
    assert newly_finished(fixture["manifest"], kept) == [item["id"]]
    assert newly_finished(kept, kept) == []

    observed = {"items": [{"guid": GUID, "state": "closed"}]}
    dropped = export_abk_manifest(
        intention,
        reality,
        fixture["manifest"],
        evidence=evidence,
        observed_state=observed,
    )
    assert [item for item in dropped["items"] if item.get("guid")] == []


def _dependent():
    """Two authorized requirements, where the first depends on the second."""

    second = "7a6b5c4d-3e2f-4a1b-8c9d-0e1f2a3b4c5d"
    nodes = [_node(GUID), _node(second)]
    intention = _manager(*nodes)
    intention.edges.append(
        Edge(source=GUID, target=second, type=EdgeType.DEPENDS_ON, description="x")
    )
    return intention, _manager(*nodes), second


def test_the_board_shows_what_a_requirement_depends_on():
    intention, reality, second = _dependent()
    base = _fixture()["base_manifest"]
    evidence = EvidenceEvaluator(EvidenceLedger())

    manifest = export_abk_manifest(intention, reality, base, evidence=evidence)

    items = {i["guid"]: i for i in manifest["items"] if i.get("guid")}
    assert items[GUID]["depends_on"] == [items[second]["id"]]
    assert items[second]["depends_on"] == []

    # The link stays when the work is finished, and goes with its closed item.
    done = EvidenceEvaluator(EvidenceLedger(records=[_record(_node(second))]))
    again = export_abk_manifest(intention, reality, manifest, evidence=done)
    by_guid = {i["guid"]: i for i in again["items"] if i.get("guid")}
    assert by_guid[second]["status"] == "Done"
    assert by_guid[GUID]["depends_on"] == [items[second]["id"]]
    closed = {"items": [{"guid": second, "state": "closed"}]}
    last = export_abk_manifest(
        intention, reality, again, evidence=done, observed_state=closed
    )
    (only,) = [i for i in last["items"] if i.get("guid")]
    assert (only["guid"], only["depends_on"]) == (GUID, [])


def test_closed_work_stays_while_a_manual_item_depends_on_it():
    intention, reality, second = _dependent()
    base = _fixture()["base_manifest"]
    done = EvidenceEvaluator(EvidenceLedger(records=[_record(_node(second))]))
    first = export_abk_manifest(
        intention, reality, base, evidence=EvidenceEvaluator(EvidenceLedger())
    )
    item_id = next(i["id"] for i in first["items"] if i.get("guid") == second)
    manual = next(i for i in first["items"] if not i.get("guid"))
    manual["depends_on"] = [item_id]

    closed = {"items": [{"guid": second, "state": "closed"}]}
    manifest = export_abk_manifest(
        intention, reality, first, evidence=done, observed_state=closed
    )

    assert item_id in {i["id"] for i in manifest["items"]}


def test_abk_export_framework_score():
    # FOP-AC1: the exported score is the framework's own final score, so it
    # carries the dependency boost the backlog scoring gives an enabler.
    diff = {
        "nodes": {
            "enabler": {"impact": 2, "effort": 3, "status": "New"},
            "feature": {"impact": 4, "effort": 1, "status": "New"},
        },
        "edges": [{"from": "feature", "to": "enabler", "relation": "requires"}],
    }

    scores = framework_scores(diff)

    assert scores == {"feature": 8.0, "enabler": 8.0}
    assert diff["nodes"]["enabler"] == {"impact": 2, "effort": 3, "status": "New"}

    fixture = _fixture()
    intention, reality, evidence = _scenario()
    manifest = export_abk_manifest(
        intention, reality, fixture["base_manifest"], evidence=evidence
    )
    manual, exported = manifest["items"]
    assert "framework_score" not in manual
    assert exported["framework_score"] == 6.0


def test_finished_work_drops_its_framework_score():
    fixture = _fixture()
    intention, reality, evidence = _scenario(recorded=True)

    kept = export_abk_manifest(
        intention, reality, fixture["manifest"], evidence=evidence
    )

    item = next(item for item in kept["items"] if item.get("guid"))
    assert item["status"] == "Done"
    assert "framework_score" not in item


def test_done_work_back_in_the_diff_reopens_as_ready():
    fixture = _fixture()
    intention, reality, evidence = _scenario()
    base = copy.deepcopy(fixture["manifest"])
    next(item for item in base["items"] if item.get("guid"))["status"] = "Done"

    again = export_abk_manifest(intention, reality, base, evidence=evidence)

    assert next(i for i in again["items"] if i.get("guid"))["status"] == "Ready"


def test_unusable_base_manifests_fail_clearly():
    fixture = _fixture()
    intention, reality, evidence = _scenario()

    no_ready = copy.deepcopy(fixture["base_manifest"])
    no_ready["workflow"]["statuses"].remove("Ready")
    with pytest.raises(AbkExportError, match="'Ready' status"):
        export_abk_manifest(intention, reality, no_ready, evidence=evidence)

    fresh = copy.deepcopy(fixture["base_manifest"])
    fresh["items"][0]["id"] = "SDLC-3f2b8c1e"
    widened = export_abk_manifest(intention, reality, fresh, evidence=evidence)
    assert widened["items"][1]["id"] == "SDLC-3f2b8c1e6d4a"

    clash = copy.deepcopy(fixture["manifest"])
    clash["items"][0]["id"] = clash["items"][1]["id"]
    with pytest.raises(AbkExportError, match="already used"):
        export_abk_manifest(intention, reality, clash, evidence=evidence)


def test_cli_writes_the_manifest_and_never_touches_the_dags(tmp_path):
    fixture = _fixture()
    intention, reality, _ = _scenario()
    workspace = tmp_path / ".aio-agentic-sdlc"
    workspace.mkdir()
    intention.save(str(workspace / "intention-dag.yaml"))
    reality.save(str(workspace / "reality-dag.yaml"))
    base = tmp_path / "manifest.json"
    base.write_text(json.dumps(fixture["base_manifest"]), encoding="utf-8")
    before = (workspace / "intention-dag.yaml").read_bytes()

    result = CliRunner().invoke(
        cli,
        [
            "export-abk",
            "--intention",
            str(workspace / "intention-dag.yaml"),
            "--reality",
            str(workspace / "reality-dag.yaml"),
            "--base-manifest",
            str(base),
            "--output",
            str(base),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "Exported 1 GUID item(s)" in result.output
    assert json.loads(base.read_text(encoding="utf-8")) == fixture["manifest"]
    assert (workspace / "intention-dag.yaml").read_bytes() == before
