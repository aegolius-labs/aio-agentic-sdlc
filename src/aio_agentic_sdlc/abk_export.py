"""Seam A forward direction: project authorized work into an ABK manifest.

``doc/authority-model.md`` makes Agentic Backlog Kit layer 4, a one-way
projection of layer 3 onto GitHub. This module writes that projection as an
ABK manifest and nothing else: it never calls GitHub, and every write the kit
then makes still goes through the kit's own plan, digest and apply contract.

The contract (``seam-a-work`` v2, fixture ``tests/fixtures/seam-a/work.json``):

- Only diff tasks that drift triage authorizes are exported, one ABK ``Task``
  per Intention node, keyed by canonical GUID. Relationship tasks have no
  single node and are not exported.
- The base manifest supplies ``github``, ``workflow`` and ``scoring``. Items
  that carry a ``guid`` belong to this export and are rewritten on each run,
  except their ``status`` and ``sprint``, which are the team's execution
  state; items without a ``guid`` are kept exactly as they are.
- A GUID item whose work has left the diff stays, with the first done status,
  because the kit never closes an issue the manifest stops listing. It is
  dropped only once observed state (``abk observe``) reports its issue closed.
  The kit sets Status only when it first projects an item, so moving an
  existing card to done takes the kit's reviewed ``--transition``;
  :func:`newly_finished` names the items that need one.
- Title and description are written for someone who sees only the board: what
  the requirement is, and why it is open. They name a QA finding by its title
  only, and leave out what a person said when sending work back, because a
  public repository shows them to everyone.
- ``depends_on`` lists the items of the requirements it depends on, so the board
  shows the build order as "blocked by" links. A requirement without an item,
  because it is not authorized or its closed item was dropped, has no link.
- Version 2 adds ``framework_score`` to every exported item: the final score
  this framework's backlog scoring (``core._compute_sorted_items``) gives its
  diff work over the whole diff, the highest when one GUID has several tasks.
  The kit shows it as Priority instead of recomputing one (owner decision,
  2026-12-11). A version 1 consumer rejects the field, which is why the
  version moved.
"""

from __future__ import annotations

import copy
from typing import Any
from uuid import UUID

from aio_agentic_sdlc.core import _compute_sorted_items
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import EdgeType, Node
from aio_agentic_sdlc.diffing_engine import DiffingEngine, DiffPolicy
from aio_agentic_sdlc.drift_triage import DriftTriageEngine, TriageDecisionSet
from aio_agentic_sdlc.evidence import (
    AcceptanceRefusal,
    EvidenceEvaluator,
    EvidenceLedger,
)
from aio_agentic_sdlc.orchestrator_loop import reopening_findings

CONTRACT = "seam-a-work"
CONTRACT_VERSION = 2
ABK_SCHEMA_VERSION = 2
ITEM_TYPE = "Task"
READY_STATUS = "Ready"
DEFAULT_DONE_STATUS = "Done"
ENABLER_VALUE = 3
ID_PREFIX = "SDLC-"


class AbkExportError(ValueError):
    """Raised when the base manifest or the derived work cannot be exported."""


def _guid(value: Any) -> str | None:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError):
        return None


def _task_guid(task: dict[str, Any]) -> str | None:
    if task.get("action") == "connect_confirmed":
        return None
    evidence = task.get("evidence") or {}
    return _guid(task.get("canonical_intent_id") or evidence.get("canonical_guid"))


def _authorized_guids(
    intention: DAGManager,
    reality: DAGManager,
    evidence: EvidenceEvaluator | None,
    decisions: TriageDecisionSet | None,
) -> set[str]:
    total = max(1, len(intention.nodes) + len(intention.edges))
    report = DriftTriageEngine(intention, reality, evidence=evidence).analyze(
        decisions=decisions, max_items=total
    )
    guids = set()
    for item in report["items"]:
        key = item["audit"]["subject_key"]
        if item["implementation_authorized"] and key.startswith("intent:"):
            guids.add(key.removeprefix("intent:"))
    return guids


def _card(
    node: Node, task: dict[str, Any], evidence: EvidenceEvaluator | None
) -> tuple[str, str]:
    """Title and description of one task, for a reader who sees only the board."""

    name = node.name
    action = task["action"]
    if action == "verify_acceptance":
        ledger = evidence.ledger if evidence else EvidenceLedger()
        findings = reopening_findings(task, node, ledger)
        if findings:
            refused = [f for f in findings if isinstance(f, AcceptanceRefusal)]
            defects = [f for f in findings if f not in refused]
            title = f"Fix {name}: " + (
                "QA found a defect" if defects else "sent back at acceptance"
            )
            why = ""
            if defects:
                why = "This was finished, and then QA found a problem:\n"
                why += "\n".join(f"- {finding.title}" for finding in defects)
            if refused:
                sent_back = {f.criterion_id for f in refused}
                why += "\n\n" if why else ""
                why += "A person sent this back. It does not meet:\n" + "\n".join(
                    f"- {criterion.statement.strip()}"
                    for criterion in node.intent.acceptance_criteria
                    if criterion.id in sent_back
                )
        else:
            title = f"Finish and verify {name}"
            why = "The code exists, but these requirements are not proven yet:\n"
            why += "\n".join(f"- {line}" for line in _unproven(node, task))
    elif action == "update_confirmed":
        title = f"Update {name} to match its design"
        differences = task["description"].splitlines()[2:]
        why = "The code differs from the approved design:\n" + "\n".join(
            f"- {line}" for line in differences
        )
    else:
        title = f"Build {name}"
        why = "This is approved, and no code is recorded for it yet."
    about = (node.description or "").strip()
    return title, f"{about}\n\n{why}" if about else why


def _unproven(node: Node, task: dict[str, Any]) -> list[str]:
    unverified = task["evidence"]["unverified_criteria"]
    return [
        criterion.statement.strip()
        for criterion in node.intent.acceptance_criteria
        if criterion.id in unverified
    ]


def _criteria(node: Node) -> list[str]:
    if node.intent is None:
        return []
    return [
        criterion.statement.strip()
        for criterion in node.intent.acceptance_criteria
        if criterion.statement.strip()
    ]


def _workflow(base: dict[str, Any]) -> tuple[str, list[str]]:
    workflow = base.get("workflow") or {}
    statuses = workflow.get("statuses")
    if statuses is not None and READY_STATUS not in statuses:
        raise AbkExportError(
            f"the base manifest workflow has no '{READY_STATUS}' status for "
            "exported work"
        )
    return READY_STATUS, list(workflow.get("done_statuses") or [DEFAULT_DONE_STATUS])


def _item_id(guid: str, taken: set[str]) -> str:
    compact = guid.replace("-", "")
    for length in (8, 12, 32):
        candidate = f"{ID_PREFIX}{compact[:length]}"
        if candidate not in taken:
            return candidate
    raise AbkExportError(f"no free ABK item id for GUID {guid}")


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-11T20:05:36+00:00","approved_by":"Felix","candidate_reality_id":"42bf9677-646d-5468-9545-ec8413ed0322","evidence_digest":"5e67d8f72e2ca4f2f82b95bda2218d1d72a3ec985e7b5c0d2f5c4a2fe90f999b","intent_id":"fbd086a7-d1c8-4744-9d66-d96b4a6ff4aa","rationale":"Felix approved this mapping on a decision card: framework_scores computes the framework's own score for exported work; claude-project:aegolius-labs-products:2026-12-11:cmsg_01H6h6R14w6V5U5ujGndShfcTf53gFDLP4uryJsRTp7DMa.","schema_version":1,"source_path":"src/aio_agentic_sdlc/abk_export.py","source_sha256":"db5996e49ce7fba7d658ebe515494ab2c30fa1896138f8eaaa12015c8851dcca","symbol_kind":"function","symbol_name":"framework_scores","symbol_sha256":"f212740f5b365c2e4dbb05d61d4933c09fb1ce5b4806443076741a2f6afd0430"}
# aio-sdlc-node: fbd086a7-d1c8-4744-9d66-d96b4a6ff4aa
def framework_scores(diff: dict[str, Any]) -> dict[str, float]:
    """Final score of every diff task, from the framework's own backlog scoring."""

    nodes = copy.deepcopy(diff.get("nodes", {}))
    edges = copy.deepcopy(diff.get("edges", []))
    if not nodes:
        return {}
    _compute_sorted_items(nodes, edges)
    return {name: float(node["scores"]["final"]) for name, node in nodes.items()}


def _link_dependencies(intention: DAGManager, items: list[dict[str, Any]]) -> None:
    """Give each item the requirements it depends on that have an item too."""

    ids = {item["guid"]: item["id"] for item in items}
    needs: dict[str, set[str]] = {guid: set() for guid in ids}
    for edge in intention.get_edges(edge_type=EdgeType.DEPENDS_ON):
        source, target = _guid(edge.source), _guid(edge.target)
        if source in ids and target in ids:
            needs[source].add(ids[target])
    for item in items:
        item["depends_on"] = sorted(needs[item["guid"]])


def _closed_guids(observed_state: dict[str, Any] | None) -> set[str]:
    if not observed_state:
        return set()
    return {
        item["guid"]
        for item in observed_state.get("items", [])
        if item.get("guid") and item.get("state") == "closed"
    }


def export_abk_manifest(
    intention: DAGManager,
    reality: DAGManager,
    base_manifest: dict[str, Any],
    *,
    evidence: EvidenceEvaluator | None = None,
    decisions: TriageDecisionSet | None = None,
    observed_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return ``base_manifest`` with its GUID items replaced by authorized work."""

    if not isinstance(base_manifest, dict) or not isinstance(
        base_manifest.get("items"), list
    ):
        raise AbkExportError("the base manifest must be an object with an items list")
    if base_manifest.get("schema_version") not in (1, ABK_SCHEMA_VERSION):
        raise AbkExportError("the base manifest schema_version must be 1 or 2")
    ready, done_statuses = _workflow(base_manifest)

    manual = [item for item in base_manifest["items"] if not item.get("guid")]
    previous = {
        _guid(item["guid"]): item for item in base_manifest["items"] if item.get("guid")
    }
    if None in previous:
        raise AbkExportError("a base manifest item carries a non-canonical guid")

    authorized = _authorized_guids(intention, reality, evidence, decisions)
    diff = DiffingEngine(
        intention, reality, policy=DiffPolicy.complete(intention), evidence=evidence
    ).calculate_diff()
    work: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for name, task in sorted(diff.get("nodes", {}).items()):
        guid = _task_guid(task)
        if guid in authorized:
            work.setdefault(guid, []).append((name, task))

    nodes = {_guid(node_id): node for node_id, node in intention.nodes.items()}
    scores = framework_scores(diff)
    taken = {item["id"] for item in manual}
    exported = []
    for guid in sorted(work):
        tasks = work[guid]
        prior = previous.get(guid)
        item_id = prior["id"] if prior else _item_id(guid, taken)
        if item_id in taken:
            raise AbkExportError(
                f"ABK item id {item_id} for GUID {guid} is already used by an "
                "item without a guid"
            )
        taken.add(item_id)
        cards = [_card(nodes[guid], task, evidence) for _, task in tasks]
        # The team's execution state (status, sprint) survives a re-export;
        # work that is back in the diff after it was done reopens as Ready.
        status = prior.get("status") if prior else None
        if not status or status in done_statuses:
            status = ready
        exported.append(
            {
                "id": item_id,
                "title": "; ".join(title for title, _ in cards),
                "type": ITEM_TYPE,
                "description": "\n\n".join(description for _, description in cards),
                "acceptance_criteria": _criteria(nodes[guid]),
                "parent": None,
                "depends_on": [],
                "impact": max(task["impact"] for _, task in tasks),
                "effort": max(task["effort"] for _, task in tasks),
                "business_value": max(task["impact"] for _, task in tasks),
                "enabler_value": ENABLER_VALUE,
                "status": status,
                "maturity": "ready",
                "sprint": prior.get("sprint") if prior else None,
                "guid": guid,
                "framework_score": round(
                    max(scores.get(name, 0.0) for name, _ in tasks), 2
                ),
            }
        )

    closed = _closed_guids(observed_state)
    # An item a person added may still point at finished work, so that stays.
    wanted = {
        item_id
        for item in manual
        for item_id in (item.get("parent"), *(item.get("depends_on") or []))
    }
    finished = []
    for guid, item in sorted(previous.items()):
        if guid in work or (guid in closed and item["id"] not in wanted):
            continue
        kept = copy.deepcopy(item)
        kept["guid"] = guid
        kept["status"] = done_statuses[0]
        # Finished work has no place in the framework's order any more.
        kept.pop("framework_score", None)
        if kept["id"] in taken:
            raise AbkExportError(f"ABK item id {kept['id']} is used twice")
        taken.add(kept["id"])
        finished.append(kept)
    _link_dependencies(intention, exported + finished)

    manifest = copy.deepcopy(base_manifest)
    manifest["schema_version"] = ABK_SCHEMA_VERSION
    manifest["items"] = copy.deepcopy(manual) + exported + finished
    return manifest


def newly_finished(
    base_manifest: dict[str, Any], manifest: dict[str, Any]
) -> list[str]:
    """Item ids this export moved to a done status that were not done before."""

    _, done_statuses = _workflow(manifest)
    before = {
        item["id"]: item.get("status")
        for item in base_manifest.get("items", [])
        if item.get("guid")
    }
    return [
        item["id"]
        for item in manifest["items"]
        if item.get("guid")
        and item["id"] in before
        and item["status"] in done_statuses
        and before[item["id"]] not in done_statuses
    ]
