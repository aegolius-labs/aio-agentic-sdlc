"""Turn a product brief into proposed requirements (Seam C).

`agentic-product-playbook` writes `.product-playbook/brief.md`: the decisions a
project has made or proposed, with the order they build on each other. This
module validates that brief and proposes one Intention node for each decision a
person picks.

A brief only proposes. Every node waits at `review_required`, whatever status the
playbook gives its decision, and an approved or rejected node is never changed. A
decision keeps its `source` across briefs, and the node's GUID follows from it, so
a later brief revises a node instead of adding a second one.

The contract is pinned by `tests/fixtures/seam-c/brief.md`, a byte-identical copy
of the playbook's fixture. Neither repository imports the other.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import NAMESPACE_URL, uuid5

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from aio_agentic_sdlc import __version__
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Node, NodeType
from aio_agentic_sdlc.dag_store import guarded_file_path, mutate_dag_file
from aio_agentic_sdlc.intent_ir import ApprovalState, IntentIR
from aio_agentic_sdlc.intent_store import initial_dag_metadata
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE

BRIEF_FILE = ".product-playbook/brief.md"
SCHEMA = "product-playbook-brief/v1"
SOURCE = "agentic-product-playbook:project={project};decision="

NEW = "new"
REVISED = "revised"
UNCHANGED = "unchanged"
DECIDED = "decided"

Text = Annotated[str, StringConstraints(strict=True, pattern=r"\S")]
Date = Annotated[str, StringConstraints(strict=True, pattern=r"^\d{4}-\d{2}-\d{2}$")]
DecisionId = Annotated[str, StringConstraints(strict=True, pattern=r"^\d{4}$")]
Stage = Literal["poc", "mvp", "product"]


class BriefError(ValueError):
    """The brief does not follow the Seam C contract."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Gate(_Strict):
    result: Literal["go", "pivot", "stop"] | None
    decided: Date | None
    record: Annotated[str, StringConstraints(pattern=r"^gates/")] | None


class Decision(_Strict):
    id: DecisionId
    source: Text
    title: Text
    stage: Stage
    risk: Literal["value", "usability", "feasibility", "viability"]
    evidence: Literal["strong", "moderate", "weak", "practitioner"]
    status: Literal["proposed", "accepted"]
    statement: Text
    depends_on: list[DecisionId]


class Brief(_Strict):
    schema_: Literal["product-playbook-brief/v1"] = Field(alias="schema")
    project: Text
    generated: Date
    stage: Stage
    profile: Text
    problem: Text | None
    segment: Text | None
    riskiest_assumption: Text | None
    gate: Gate
    decisions: list[Decision]


class _OneValuePerKey(yaml.SafeLoader):
    """Refuse a repeated key, which YAML would otherwise resolve silently."""

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=True) for key, _ in node.value]
        if len(keys) != len({str(key) for key in keys}):
            raise BriefError("the front matter repeats a key")
        return super().construct_mapping(node, deep)


def _require_consistent(brief: Brief) -> None:
    gate = brief.gate
    if len({value is None for value in (gate.result, gate.decided, gate.record)}) > 1:
        raise BriefError("gate: result, decided and record are all set or all null")
    ids = [decision.id for decision in brief.decisions]
    if ids != sorted(set(ids)):
        raise BriefError("decisions: ids must be unique and increase")
    for decision in brief.decisions:
        expected = SOURCE.format(project=brief.project) + decision.id
        if decision.source != expected:
            raise BriefError(f"decision {decision.id}: source must be {expected!r}")
        if unknown := sorted(set(decision.depends_on) - set(ids)):
            raise BriefError(
                f"decision {decision.id} depends on unknown {', '.join(unknown)}"
            )
    # Take away what depends on nothing that is left; a cycle stays behind.
    left = {decision.id: set(decision.depends_on) for decision in brief.decisions}
    while free := {key for key, needs in left.items() if not needs & left.keys()}:
        left = {key: needs for key, needs in left.items() if key not in free}
    if left:
        raise BriefError(f"decisions depend on each other: {', '.join(sorted(left))}")


def parse_brief(text: str) -> Brief:
    """Return the validated front matter of one brief."""

    head, _, rest = text.partition("---\n")
    front, closed, _ = rest.partition("\n---\n")
    if head or not closed:
        raise BriefError("the brief has no closed YAML front matter")
    try:
        data = yaml.load(front, Loader=_OneValuePerKey)  # noqa: S506 - a SafeLoader
        brief = Brief.model_validate(data)
    except yaml.YAMLError as error:
        raise BriefError(f"the front matter is not valid YAML: {error}") from error
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, item['loc'])) or 'brief'}: {item['msg']}"
            for item in error.errors()
        )
        raise BriefError(f"not a {SCHEMA} brief: {problems}") from error
    _require_consistent(brief)
    return brief


def load_brief(path: str | Path) -> Brief:
    """Read and validate one brief from disk."""

    return parse_brief(guarded_file_path(path).read_text(encoding="utf-8"))


def decision_node_id(source: str) -> str:
    """Return the GUID of the requirement that comes from one decision."""

    return str(uuid5(NAMESPACE_URL, source))


def _provenance(decision: Decision) -> dict[str, str]:
    accepted = decision.status == "accepted"
    return {
        "source_type": "human_statement" if accepted else "conversation",
        "reference": decision.source,
        "statement": decision.statement,
    }


def _revision(number: int, at: datetime, summary: str) -> dict[str, Any]:
    return {
        "revision": number,
        "recorded_at": at,
        "actor": "sdlc_intake",
        "generator_version": f"aio-agentic-sdlc/{__version__}",
        "summary": summary,
    }


def _new_node(decision: Decision, at: datetime) -> Node:
    revision = _revision(1, at, f"Proposed from {decision.source}.")
    intent = {
        "provenance": [_provenance(decision)],
        "assumptions": [
            f"The playbook rates the evidence for this decision '{decision.evidence}'."
        ],
        "ambiguities": [
            {
                "question": "How does the software show that it follows this decision? "
                "A brief states a decision, not a test. Write criteria that can be "
                "tested before you approve this, or reject it if it asks for no "
                "software."
            }
        ],
        "confidence": 0.5,
        "acceptance_criteria": [
            {
                "id": f"PLAYBOOK-{decision.id}-AC1",
                "statement": decision.statement,
                "required_evidence": [f"review:playbook-decision-{decision.id}"],
            }
        ],
        "revision_history": [revision],
        "responsible_agent": revision["actor"],
        "generator_version": revision["generator_version"],
        "approval": {"state": ApprovalState.REVIEW_REQUIRED.value},
    }
    return Node(
        id=decision_node_id(decision.source),
        type=NodeType.COMPONENT,
        name=decision.title,
        description=decision.statement,
        intent=IntentIR.model_validate(intent),
    )


def _recorded(node: Node, source: str) -> dict[str, str] | None:
    """Return what the node's provenance says about the decision."""

    for entry in node.intent.provenance if node.intent else []:
        if entry.reference == source:
            return entry.model_dump(mode="json")
    return None


def _is_decided(node: Node) -> bool:
    return node.intent is not None and node.intent.approval.state in (
        ApprovalState.APPROVED,
        ApprovalState.REJECTED,
    )


def _state(node: Node | None, decision: Decision) -> str:
    if node is None:
        return NEW
    if _recorded(node, decision.source) == _provenance(decision):
        return UNCHANGED
    return DECIDED if _is_decided(node) else REVISED


def _revise(manager: DAGManager, node: Node, decision: Decision, at: datetime) -> None:
    """Bring a waiting node up to date, and keep what people changed in it."""

    said = _provenance(decision)
    before = _recorded(node, decision.source)
    intent = node.intent.model_dump(mode="json")
    if before is None:
        intent["provenance"].append(said)
    else:
        intent["provenance"] = [
            said if entry == before else entry for entry in intent["provenance"]
        ]
        for criterion in intent["acceptance_criteria"]:
            if criterion["statement"] == before["statement"]:
                criterion["statement"] = decision.statement
    number = node.intent.revision_history[-1].revision + 1
    revision = _revision(number, at, f"Updated from {decision.source}.")
    intent["revision_history"].append(revision)
    intent["generator_version"] = revision["generator_version"]
    changes: dict[str, Any] = {"intent": IntentIR.model_validate(intent)}
    if before is not None and node.description == before["statement"]:
        changes["description"] = decision.statement
    manager.update_node(node.id, **changes)


def _link(manager: DAGManager, chosen: list[Decision], prefix: str) -> list[str]:
    """Add the order between decisions. Returns what a person has to look at."""

    notes = []
    for decision in chosen:
        source = decision_node_id(decision.source)
        for needed in decision.depends_on:
            target = decision_node_id(prefix + needed)
            if manager.get_edges(source, target, EdgeType.DEPENDS_ON):
                continue
            if target not in manager.nodes:
                notes.append(
                    f"{decision.id} builds on {needed}, which is not a requirement here."
                )
            elif any(
                manager.nodes[end].intent.approval.state == ApprovalState.APPROVED
                for end in (source, target)
            ):
                notes.append(
                    f"{decision.id} builds on {needed}, but an approved requirement "
                    "takes no new link."
                )
            else:
                manager.add_edge(
                    Edge(source=source, target=target, type=EdgeType.DEPENDS_ON)
                )
    return notes


def _left_out(manager: DAGManager, brief: Brief, prefix: str) -> list[str]:
    """Name the open requirements whose decision the brief no longer holds."""

    current = {decision.source for decision in brief.decisions}
    return [
        f"'{node.name}' comes from decision {entry.reference.removeprefix(prefix)}, "
        "which this brief no longer holds. Decide whether you still want it."
        for node in manager.nodes.values()
        if node.intent and node.intent.approval.state != ApprovalState.REJECTED
        for entry in node.intent.provenance
        if entry.reference.startswith(prefix) and entry.reference not in current
    ]


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-29T06:10:03.191616+00:00","approved_by":"Felix","candidate_reality_id":"37db70e3-9fe3-5e06-871d-ce4f4bfa008f","evidence_digest":"a5eca2abf3b561a2e60f0a27ee9a3c10edb940f98e47cee394711151c6b83884","intent_id":"4ebca43a-6a07-5863-ae2a-64cfe5a8c652","rationale":"propose_from_brief compares the brief with the Intention DAG and records the picked proposals; the rest of its module validates and renders. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/playbook_brief.py","source_sha256":"4bd8d86def956e09fe030d82a5a7d810deeb16ce9311b44c20b74b62c2132491","symbol_kind":"function","symbol_name":"propose_from_brief","symbol_sha256":"fb9a05fdbe83e0bf01e65a4ab1ea9de83bf31a4c0ba92f20075d64a5f2eb8fff"}
# aio-sdlc-node: 4ebca43a-6a07-5863-ae2a-64cfe5a8c652
def propose_from_brief(
    project_root: str | Path,
    brief: Brief,
    *,
    decision_ids: list[str] | None = None,
    write: bool = False,
    at: datetime,
) -> dict[str, Any]:
    """Compare the brief with the Intention DAG, and record it when asked.

    Without ``decision_ids`` it covers every decision. Without ``write`` nothing
    changes.
    """

    known = {decision.id for decision in brief.decisions}
    if unknown := sorted(set(decision_ids or []) - known):
        raise BriefError(f"the brief has no decision {', '.join(unknown)}")
    chosen = [d for d in brief.decisions if not decision_ids or d.id in decision_ids]
    dag_path = Path(project_root) / INTENTION_DAG_FILE
    prefix = SOURCE.format(project=brief.project)

    def apply(manager: DAGManager) -> dict[str, Any]:
        items = []
        for decision in chosen:
            node = manager.nodes.get(decision_node_id(decision.source))
            state = _state(node, decision)
            if state == NEW:
                manager.add_node(_new_node(decision, at))
            elif state == REVISED:
                _revise(manager, node, decision, at)
            items.append(
                {
                    "id": decision.id,
                    "title": decision.title,
                    "statement": decision.statement,
                    "status": decision.status,
                    "node_id": decision_node_id(decision.source),
                    "result": state,
                }
            )
        notes = _link(manager, chosen, prefix) + _left_out(manager, brief, prefix)
        return {
            "project": brief.project,
            "written": write,
            "decisions": items,
            "notes": notes,
        }

    metadata = initial_dag_metadata(dag_path)
    if write:
        return mutate_dag_file(dag_path, apply, create_with=metadata)
    preview = (
        DAGManager.load(str(dag_path))
        if os.path.lexists(dag_path)
        else DAGManager(metadata, [], [])
    )
    return apply(preview)


def render_brief_report(report: dict[str, Any]) -> str:
    """Render the comparison for a person."""

    done = report["written"]
    meaning = {
        NEW: "added, waiting for approval" if done else "would be added for approval",
        REVISED: "updated, waiting for approval" if done else "would be updated",
        UNCHANGED: "already here, unchanged",
        DECIDED: "changed in the brief, but the requirement is already approved or "
        "rejected. Revise it yourself if the change matters",
    }
    lines = [f"Product brief: {report['project']}", ""]
    for item in report["decisions"]:
        lines.append(f"- {item['id']} {item['title']}: {meaning[item['result']]}.")
        lines.append(f"  {item['statement']}")
        lines.append(f"  Requirement: {item['node_id']}")
    if report["notes"]:
        lines += ["", "Look at:", *(f"- {note}" for note in report["notes"])]
    lines.append("")
    if done:
        lines.append(
            "Nothing is approved. Give each requirement criteria that can be tested and "
            "answer its question. Then approve or reject it with "
            "`dag-tool intent decide`."
        )
    else:
        lines.append(
            "Nothing was written. Pick the decisions that ask for software with "
            "--decision, and add --write to propose them."
        )
    return "\n".join(lines)
