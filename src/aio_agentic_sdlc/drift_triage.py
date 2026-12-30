"""Evidence-bound routing between safe reconciliation and implementation work."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import EdgeType, Node, NodeType
from aio_agentic_sdlc.dag_store import guarded_file_path
from aio_agentic_sdlc.diffing_engine import DiffingEngine, DiffPolicy
from aio_agentic_sdlc.evidence import EvidenceEvaluator
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.workspace import DECISIONS_FILE, WORKSPACE_DIR

TRIAGE_SCHEMA_VERSION = 1
# Decision files: version 1 binds the whole file to one plan digest; version 2
# binds each decision to the digest of its own subject.
WHOLE_PLAN_DECISIONS = 1
PER_SUBJECT_DECISIONS = 2
DEFAULT_MAX_ITEMS = 100
MAX_CRITERIA = 10
MAX_REQUIRED_EVIDENCE = 10
MAX_DISPLAY_TEXT = 500

DecisionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
]
EvidenceText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]


class DriftTriageError(ValueError):
    """Raised for an expected invalid triage request, decision, or DAG identity."""


class DriftClassification(str, Enum):
    """Permitted explicit reconciliation-drift decisions."""

    MISSING_IMPLEMENTATION = "missing_implementation"
    OBSOLETE_OR_UNAPPROVED_INTENT = "obsolete_or_unapproved_intent"
    FRAMEWORK_TOOLING_DRIFT = "framework_tooling_drift"


class TriageDecision(BaseModel):
    """One auditable decision bound to an exact triage subject."""

    model_config = ConfigDict(extra="forbid")

    subject_key: DecisionText
    classification: DriftClassification
    rationale: DecisionText
    evidence: list[EvidenceText] = Field(min_length=1, max_length=20)
    decided_by: DecisionText
    decided_at: datetime
    subject_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("decided_at")
    @classmethod
    def require_timezone_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise DriftTriageError("decided_at must be timezone-aware")
        return value


class TriageDecisionSet(BaseModel):
    """Explicit triage decisions, bound to the facts they were made about.

    Version 1 binds the whole file to one plan digest: any change to the
    Intention DAG, the Reality DAG or the evidence ledger makes every decision
    stale. Version 2 binds each decision to the digest of its own subject, so
    a decision stays valid until that subject changes.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1, 2] = WHOLE_PLAN_DECISIONS
    plan_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    decisions: list[TriageDecision] = Field(default_factory=list, max_length=10000)

    @property
    def per_subject(self) -> bool:
        return self.schema_version == PER_SUBJECT_DECISIONS

    @model_validator(mode="after")
    def require_one_binding(self):
        if self.per_subject:
            if self.plan_digest is not None:
                raise DriftTriageError(
                    "version 2 triage decisions bind per subject and carry no "
                    "plan_digest"
                )
            unbound = [d.subject_key for d in self.decisions if not d.subject_digest]
            if unbound:
                raise DriftTriageError(
                    "version 2 triage decisions need a subject_digest: "
                    + ", ".join(unbound)
                )
        else:
            if self.plan_digest is None:
                raise DriftTriageError("version 1 triage decisions need a plan_digest")
            bound = [d.subject_key for d in self.decisions if d.subject_digest]
            if bound:
                raise DriftTriageError(
                    "version 1 triage decisions bind to the plan digest and carry "
                    "no subject_digest: " + ", ".join(bound)
                )
        return self

    def to_json(self) -> dict[str, Any]:
        """Serialize without empty bindings, so version 1 files stay unchanged."""

        return self.model_dump(mode="json", exclude_none=True)

    @model_validator(mode="after")
    def reject_duplicate_subjects(self):
        keys = [decision.subject_key for decision in self.decisions]
        if len(keys) != len(set(keys)):
            raise DriftTriageError(
                "triage decisions contain duplicate subject_key values"
            )
        return self


def default_decisions_file(workspace: str | Path) -> Path:
    """Return where a workspace keeps its decisions when nobody names a file."""

    return Path(workspace) / Path(DECISIONS_FILE).relative_to(WORKSPACE_DIR)


def read_decisions(
    path: str | Path | None, workspace: str | Path = WORKSPACE_DIR
) -> tuple[TriageDecisionSet | None, Path | None]:
    """Return the decisions and the file they came from.

    Without a ``path`` it is the workspace's default file, which may be absent.
    """

    if not path:
        path = default_decisions_file(workspace)
        if not path.exists():
            return None, None
    text = guarded_file_path(str(path)).read_text(encoding="utf-8")
    return TriageDecisionSet.model_validate_json(text), Path(path)


def _canonical_json(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _feed_digest(digest, label: str, payload: Any) -> None:
    encoded = _canonical_json({"label": label, "payload": payload})
    digest.update(len(encoded).to_bytes(8, "big"))
    digest.update(encoded)


def _canonical_node_payload(canonical_id: str, node: Node) -> dict[str, Any]:
    payload = node.model_dump(mode="json", exclude_none=True)
    payload["id"] = canonical_id
    return payload


def _canonical_dag_sha256(manager: DAGManager) -> str:
    """Hash validated DAG content independently of YAML order and line endings."""

    canonical_nodes: dict[str, Node] = {}
    for source_id, node in manager.nodes.items():
        canonical_id = str(UUID(source_id))
        if canonical_id in canonical_nodes:
            raise DriftTriageError(
                f"DAG contains duplicate canonical GUID {canonical_id}"
            )
        canonical_nodes[canonical_id] = node

    digest = hashlib.sha256()
    _feed_digest(
        digest,
        "metadata",
        manager.metadata.model_dump(mode="json", exclude_none=True),
    )
    for canonical_id in sorted(canonical_nodes):
        _feed_digest(
            digest,
            "node",
            _canonical_node_payload(canonical_id, canonical_nodes[canonical_id]),
        )

    canonical_edges = []
    for edge in manager.edges:
        payload = edge.model_dump(mode="json", exclude_none=True)
        payload["source"] = str(UUID(edge.source))
        payload["target"] = str(UUID(edge.target))
        canonical_edges.append(payload)
    for payload in sorted(
        canonical_edges,
        key=lambda item: (
            item["source"],
            item["target"],
            item["type"],
            item.get("description", ""),
        ),
    ):
        _feed_digest(digest, "edge", payload)
    return digest.hexdigest()


def _bounded_text(value: str, *, limit: int = MAX_DISPLAY_TEXT) -> tuple[str, bool]:
    if len(value) <= limit:
        return value, False
    return value[:limit], True


def _bounded_strings(values: list[str], *, limit: int) -> dict[str, Any]:
    retained = []
    for value in values[:limit]:
        text, truncated = _bounded_text(value)
        retained.append({"value": text, "value_truncated": truncated})
    return {
        "items": retained,
        "total_items": len(values),
        "returned_items": len(retained),
        "truncated": len(retained) < len(values),
    }


def _acceptance_criteria(node: Node) -> dict[str, Any]:
    criteria = node.intent.acceptance_criteria if node.intent else []
    retained = []
    for criterion in criteria[:MAX_CRITERIA]:
        statement, statement_truncated = _bounded_text(criterion.statement)
        evidence = _bounded_strings(
            list(criterion.required_evidence),
            limit=MAX_REQUIRED_EVIDENCE,
        )
        criterion_id, criterion_id_truncated = _bounded_text(criterion.id)
        retained.append(
            {
                "id": criterion_id,
                "id_truncated": criterion_id_truncated,
                "statement": statement,
                "statement_truncated": statement_truncated,
                "required_evidence": evidence,
            }
        )
    return {
        "items": retained,
        "total_items": len(criteria),
        "returned_items": len(retained),
        "truncated": len(retained) < len(criteria),
    }


def _approval_state(node: Node) -> str:
    if node.intent is None:
        return "missing_intent_ir"
    return node.intent.approval.state.value


def _is_approved(node: Node) -> bool:
    return (
        node.intent is not None and node.intent.approval.state == ApprovalState.APPROVED
    )


def _relationship_is_observable(
    source: Node,
    target: Node,
    relation: EdgeType,
) -> bool:
    """Return whether the current Reality parser can emit this relationship shape."""

    if relation == EdgeType.CONTAINS:
        return True
    if relation == EdgeType.DEPENDS_ON:
        return source.type == NodeType.MODULE and target.type == NodeType.MODULE
    return False


def _subject_name(node: Node) -> dict[str, Any]:
    name, truncated = _bounded_text(node.name)
    return {
        "type": node.type.value,
        "name": name,
        "name_truncated": truncated,
    }


class DriftTriageEngine:
    """Classify safe reconciliation work without mutating DAG or backlog state."""

    _classification_order = (
        "missing_implementation",
        "acceptance_evidence_required",
        "needs_classification",
        "identity_review_required",
        "framework_tooling_drift",
        "obsolete_or_unapproved_intent",
    )

    def __init__(
        self,
        intention: DAGManager,
        reality: DAGManager,
        *,
        evidence: EvidenceEvaluator | None = None,
    ):
        """With an evidence evaluator, incomplete confirmed nodes stay in triage.

        The ledger then also binds the plan digest, so decisions recorded
        against one evidence state cannot be replayed against another.
        """

        intention.validate()
        reality.validate(observed=True)
        self.intention = intention
        self.reality = reality
        self.evidence = evidence
        self._intent_by_canonical_id = self._canonical_node_index(
            intention,
            dag_name="Intention DAG",
        )

    @staticmethod
    def _canonical_node_index(
        manager: DAGManager,
        *,
        dag_name: str,
    ) -> dict[str, Node]:
        index: dict[str, Node] = {}
        for source_id, node in manager.nodes.items():
            canonical_id = str(UUID(source_id))
            if canonical_id in index:
                raise DriftTriageError(
                    f"{dag_name} contains duplicate canonical GUID {canonical_id}"
                )
            index[canonical_id] = node
        return index

    @staticmethod
    def _validate_limit(value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("max_items must be an integer")
        if value < 1:
            raise DriftTriageError("max_items must be at least 1")

    def source_identity(self) -> dict[str, str]:
        intention_sha256 = _canonical_dag_sha256(self.intention)
        reality_sha256 = _canonical_dag_sha256(self.reality)
        bound = {
            "triage_contract": TRIAGE_SCHEMA_VERSION,
            "intention_sha256": intention_sha256,
            "reality_sha256": reality_sha256,
        }
        if self.evidence is not None:
            bound["evidence_sha256"] = hashlib.sha256(
                _canonical_json(self.evidence.ledger.digest_payload())
            ).hexdigest()
        plan_digest = hashlib.sha256(_canonical_json(bound)).hexdigest()
        identity = {
            key: value for key, value in bound.items() if key.endswith("sha256")
        }
        identity["plan_digest"] = plan_digest
        return identity

    def _full_safe_plan(self) -> dict[str, Any]:
        plan = DiffingEngine(
            self.intention,
            self.reality,
            policy=DiffPolicy.complete(self.intention),
            evidence=self.evidence,
        ).calculate_diff()
        if plan["meta"]["truncated"]:
            raise DriftTriageError(
                "internal safe plan bound did not retain every triage subject"
            )
        return plan

    def subject_digest(
        self,
        subject_key: str,
        action: str,
        node_ids: list[str],
        relation: str | None = None,
    ) -> str:
        """Hash the facts one decision is about, and nothing else.

        The facts are the subject's canonical Intention nodes, its safe action
        (which changes when Reality gains a match or evidence moves it to
        acceptance) and, with acceptance grading, the evidence recorded for
        those nodes. For a relationship they also include the relation.
        """

        payload: dict[str, Any] = {
            "subject_key": subject_key,
            "action": action,
            "nodes": [
                _canonical_node_payload(node_id, self._intent_by_canonical_id[node_id])
                for node_id in node_ids
            ],
        }
        if relation is not None:
            payload["relation"] = relation
        if self.evidence is not None:
            wanted = set(node_ids)
            payload["evidence"] = sorted(
                (
                    record.model_dump(mode="json", exclude_none=True)
                    for record in self.evidence.ledger.records
                    if record.intent_id in wanted
                ),
                key=_canonical_json,
            )
        return hashlib.sha256(_canonical_json(payload)).hexdigest()

    @staticmethod
    def _current_decision(
        decision: TriageDecision | None,
        subject_digest: str,
        stale: dict[str, dict[str, str]],
    ) -> TriageDecision | None:
        """Return the decision when it still binds to this subject's facts."""

        if decision is None or decision.subject_digest is None:
            return decision
        if decision.subject_digest == subject_digest:
            return decision
        stale[decision.subject_key] = {
            "subject_key": decision.subject_key,
            "recorded_subject_digest": decision.subject_digest,
            "current_subject_digest": subject_digest,
            "decided_by": decision.decided_by,
            "decided_at": decision.decided_at.isoformat(),
            "classification": decision.classification.value,
        }
        return None

    @staticmethod
    def _decision_payload(decision: TriageDecision) -> dict[str, Any]:
        payload = {
            "rationale": decision.rationale,
            "evidence": list(decision.evidence),
            "decided_by": decision.decided_by,
            "decided_at": decision.decided_at.isoformat(),
        }
        if decision.subject_digest is not None:
            payload["subject_digest"] = decision.subject_digest
        return payload

    def _intent_item(
        self,
        task: dict[str, Any],
        decisions: dict[str, TriageDecision],
        used_decisions: set[str],
        stale: dict[str, dict[str, str]],
    ) -> dict[str, Any]:
        source_id = task.get("canonical_intent_id") or task["evidence"].get(
            "canonical_guid"
        )
        if source_id is None:
            raise DriftTriageError(
                f"safe task {task['action']} has no canonical intent ID"
            )
        canonical_id = str(UUID(source_id))
        node = self._intent_by_canonical_id[canonical_id]
        subject_key = f"intent:{canonical_id}"
        approval_state = _approval_state(node)
        action = task["action"]
        subject_digest = self.subject_digest(subject_key, action, [canonical_id])
        decision = decisions.get(subject_key)

        if action in {"review_mapping", "resolve_ambiguous_mapping"}:
            classification = "identity_review_required"
            reason = "Identity evidence must be resolved before implementation drift can be classified."
            decision_source = "identity_gate"
        elif not _is_approved(node):
            classification = "obsolete_or_unapproved_intent"
            reason = (
                f"Intent approval state is {approval_state}; implementation is withheld "
                "until the canonical intent is approved or retired."
            )
            decision_source = "approval_gate"
        elif action == "verify_acceptance":
            classification = "acceptance_evidence_required"
            unverified = ", ".join(task["evidence"]["unverified_criteria"])
            reason = (
                "Approved intent is confirmed in Reality, but these acceptance "
                f"criteria lack their required evidence: {unverified}. The work is "
                "to produce and record that evidence (ADR 0003)."
            )
            decision_source = "evidence_gate"
        elif (
            decision := self._current_decision(decision, subject_digest, stale)
        ) is None:
            classification = "needs_classification"
            reason = (
                "Approved intent has no deterministic Reality match; explicit evidence is "
                "required to distinguish missing implementation from tooling drift."
            )
            if subject_key in stale:
                reason += (
                    " A decision was recorded for this subject, but the subject has "
                    "changed since, so it must be decided again."
                )
            decision_source = "pending"
        else:
            classification = decision.classification.value
            reason = decision.rationale
            decision_source = "explicit"
            used_decisions.add(subject_key)

        subject = {"kind": "intent", **_subject_name(node)}
        item = {
            "subject": subject,
            "classification": classification,
            "reason": reason,
            "decision_source": decision_source,
            "implementation_authorized": classification
            in {
                DriftClassification.MISSING_IMPLEMENTATION.value,
                "acceptance_evidence_required",
            }
            and _is_approved(node),
            "evidence": {
                "approval_state": approval_state,
                "safe_action": action,
                "acceptance_criteria": _acceptance_criteria(node),
            },
            "audit": {
                "subject_key": subject_key,
                "subject_digest": subject_digest,
                "canonical_intent_id": canonical_id,
            },
        }
        if subject_key in stale:
            item["stale_decision"] = stale[subject_key]
        if decision_source == "explicit":
            item["decision"] = self._decision_payload(decision)
        return item

    def _relationship_item(
        self,
        task: dict[str, Any],
        decisions: dict[str, TriageDecision],
        used_decisions: set[str],
        stale: dict[str, dict[str, str]],
    ) -> dict[str, Any]:
        relationship = task["evidence"]["relationship"]
        source_id = str(UUID(relationship["source_id"]))
        target_id = str(UUID(relationship["target_id"]))
        relation = EdgeType(relationship["type"])
        source = self._intent_by_canonical_id[source_id]
        target = self._intent_by_canonical_id[target_id]
        subject_key = f"relationship:{source_id}:{relation.value}:{target_id}"
        subject_digest = self.subject_digest(
            subject_key,
            task["action"],
            [source_id, target_id],
            relation=relation.value,
        )
        decision = decisions.get(subject_key)

        if not _is_approved(source) or not _is_approved(target):
            classification = "obsolete_or_unapproved_intent"
            reason = (
                "At least one relationship endpoint is not approved; no implementation "
                "work may be inferred from the missing observation."
            )
            decision_source = "approval_gate"
        elif not _relationship_is_observable(source, target, relation):
            classification = "framework_tooling_drift"
            reason = (
                f"The current Reality parser does not emit {relation.value} relationships "
                f"for {source.type.value}-to-{target.type.value} endpoints."
            )
            decision_source = "observation_contract"
        elif (
            decision := self._current_decision(decision, subject_digest, stale)
        ) is None:
            classification = "needs_classification"
            reason = (
                "The relationship is observable in principle, but absence alone does not "
                "prove missing implementation."
            )
            if subject_key in stale:
                reason += (
                    " A decision was recorded for this subject, but the subject has "
                    "changed since, so it must be decided again."
                )
            decision_source = "pending"
        else:
            classification = decision.classification.value
            reason = decision.rationale
            decision_source = "explicit"
            used_decisions.add(subject_key)

        item = {
            "subject": {
                "kind": "relationship",
                "source": _subject_name(source),
                "relation": relation.value,
                "target": _subject_name(target),
            },
            "classification": classification,
            "reason": reason,
            "decision_source": decision_source,
            "implementation_authorized": classification
            == DriftClassification.MISSING_IMPLEMENTATION.value
            and _is_approved(source)
            and _is_approved(target),
            "evidence": {
                "source_approval_state": _approval_state(source),
                "target_approval_state": _approval_state(target),
                "safe_action": task["action"],
                "relationship_observable": _relationship_is_observable(
                    source,
                    target,
                    relation,
                ),
            },
            "audit": {
                "subject_key": subject_key,
                "subject_digest": subject_digest,
                "source_intent_id": source_id,
                "target_intent_id": target_id,
            },
        }
        if subject_key in stale:
            item["stale_decision"] = stale[subject_key]
        if decision_source == "explicit":
            item["decision"] = self._decision_payload(decision)
        return item

    def analyze(
        self,
        *,
        decisions: TriageDecisionSet | None = None,
        max_items: int = DEFAULT_MAX_ITEMS,
    ) -> dict[str, Any]:
        """Return a bounded triage report with complete classification totals."""

        self._validate_limit(max_items)
        source = self.source_identity()
        per_subject = decisions is not None and decisions.per_subject
        if (
            decisions is not None
            and not per_subject
            and decisions.plan_digest != source["plan_digest"]
        ):
            raise DriftTriageError(
                "stale triage decisions: plan_digest does not match current DAG state"
            )
        decision_index = {
            decision.subject_key: decision
            for decision in (decisions.decisions if decisions else [])
        }
        used_decisions: set[str] = set()
        stale: dict[str, dict[str, str]] = {}
        plan = self._full_safe_plan()
        summary = {
            "plan_tasks": plan["meta"]["total_tasks"],
            "missing_implementation": 0,
            "acceptance_evidence_required": 0,
            "obsolete_or_unapproved_intent": 0,
            "framework_tooling_drift": 0,
            "identity_review_required": 0,
            "needs_classification": 0,
            "actionable_implementation": 0,
        }
        retained = {classification: [] for classification in self._classification_order}

        for task in plan["nodes"].values():
            if task["action"] == "connect_confirmed":
                item = self._relationship_item(
                    task, decision_index, used_decisions, stale
                )
            else:
                item = self._intent_item(task, decision_index, used_decisions, stale)
            classification = item["classification"]
            summary[classification] += 1
            if item["implementation_authorized"]:
                summary["actionable_implementation"] += 1
            bucket = retained[classification]
            if len(bucket) < max_items:
                bucket.append(item)

        unused = sorted(set(decision_index).difference(used_decisions, stale))
        if unused and not per_subject:
            raise DriftTriageError(
                "triage decisions reference unknown or inapplicable subjects: "
                + ", ".join(unused)
            )

        items = []
        for classification in self._classification_order:
            remaining = max_items - len(items)
            if remaining == 0:
                break
            items.extend(retained[classification][:remaining])

        total_items = summary["plan_tasks"]
        report = {
            "schema_version": TRIAGE_SCHEMA_VERSION,
            "source": source,
            "summary": summary,
            "limit": {
                "max_items": max_items,
                "total_items": total_items,
                "returned_items": len(items),
                "truncated": len(items) < total_items,
            },
            "items": items,
        }
        if decisions is not None:
            # A per-subject file never fails as a whole: a changed subject is
            # asked again, and a decision whose subject left the diff or is
            # now gated elsewhere is reported, never applied.
            report["decisions"] = {
                "schema_version": decisions.schema_version,
                "applied": len(used_decisions),
                "stale": [stale[key] for key in sorted(stale)],
                "inapplicable": unused,
            }
        return report


def _subject_label(subject: dict[str, Any]) -> str:
    if subject["kind"] == "intent":
        return f"{subject['type'].capitalize()} '{subject['name']}'"
    source = subject["source"]
    target = subject["target"]
    return (
        f"{source['type'].capitalize()} '{source['name']}' "
        f"{subject['relation']} {target['type'].capitalize()} '{target['name']}'"
    )


def record_triage_decision(
    engine: DriftTriageEngine,
    path: str | Path,
    *,
    subject_key: str,
    classification: DriftClassification,
    rationale: str,
    evidence: list[str],
    decided_by: str,
    decided_at: datetime,
) -> dict[str, Any]:
    """Record one person's decision and return the subject as triaged with it.

    A stale version 1 file is refused, because its decisions were made against a
    different state.
    """

    max_items = max(1, len(engine.intention.nodes) + len(engine.intention.edges))
    digest = engine.source_identity()["plan_digest"]
    target = guarded_file_path(path, create_parent=True)
    existing: list[TriageDecision] = []
    per_subject = True
    if target.exists():
        current = TriageDecisionSet.model_validate_json(
            target.read_text(encoding="utf-8")
        )
        per_subject = current.per_subject
        if not per_subject and current.plan_digest != digest:
            raise DriftTriageError(
                "the decision file is bound to an older plan digest; its decisions "
                "must be re-derived against the current state, so write this "
                "decision to a new file"
            )
        existing = [d for d in current.decisions if d.subject_key != subject_key]

    def find(items: list[dict[str, Any]]) -> dict[str, Any]:
        for item in items:
            if item["audit"].get("subject_key") == subject_key:
                return item
        raise DriftTriageError(
            "triage decisions reference unknown or inapplicable subjects: "
            f"{subject_key}"
        )

    subject_digest = None
    if per_subject:
        subject = find(engine.analyze(max_items=max_items)["items"])
        subject_digest = subject["audit"]["subject_digest"]
    decision = TriageDecision(
        subject_key=subject_key,
        classification=classification,
        rationale=rationale,
        evidence=evidence,
        decided_by=decided_by,
        decided_at=decided_at,
        subject_digest=subject_digest,
    )
    decisions = TriageDecisionSet(
        schema_version=2 if per_subject else 1,
        plan_digest=None if per_subject else digest,
        decisions=sorted([*existing, decision], key=lambda d: d.subject_key),
    )
    item = find(engine.analyze(decisions=decisions, max_items=max_items)["items"])
    if item["decision_source"] != "explicit":
        raise DriftTriageError(
            "triage decisions reference unknown or inapplicable subjects: "
            f"{subject_key}"
        )
    _write_json_atomically(target, decisions.to_json())
    return item


def _write_json_atomically(target: Path, payload: dict[str, Any]) -> None:
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
        os.replace(temporary, target)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def render_drift_triage(report: dict[str, Any]) -> str:
    """Render a GUID-last human brief from a drift triage report."""

    summary = report["summary"]
    limit = report["limit"]
    lines = [
        "Reconciliation drift triage",
        "",
        f"{limit['returned_items']} of {limit['total_items']} triage items shown.",
        f"Actionable implementation: {summary['actionable_implementation']}",
        "Acceptance evidence required: "
        f"{summary.get('acceptance_evidence_required', 0)}",
        f"Needs classification: {summary['needs_classification']}",
        f"Identity review required: {summary['identity_review_required']}",
        f"Framework tooling drift: {summary['framework_tooling_drift']}",
        f"Obsolete or unapproved intent: {summary['obsolete_or_unapproved_intent']}",
        "",
    ]
    for item in report["items"]:
        classification = item["classification"].replace("_", " ")
        lines.extend(
            [
                f"- {_subject_label(item['subject'])}: {classification}",
                f"  Reason: {item['reason']}",
                "  Implementation authorized: "
                + ("yes" if item["implementation_authorized"] else "no"),
            ]
        )

    recorded = report.get("decisions")
    if recorded and (recorded["stale"] or recorded["inapplicable"]):
        lines.extend(["", "Decisions to revisit"])
        for entry in recorded["stale"]:
            lines.append(
                f"- {entry['subject_key']}: changed since {entry['decided_by']} "
                f"decided {entry['classification'].replace('_', ' ')}; decide again."
            )
        for subject_key in recorded["inapplicable"]:
            lines.append(
                f"- {subject_key}: no longer awaits a decision; it is not applied."
            )

    lines.extend(["", "Audit", f"Plan digest: {report['source']['plan_digest']}"])
    for item in report["items"]:
        lines.append(
            f"- {_subject_label(item['subject'])}: {item['audit']['subject_key']}"
        )
    return "\n".join(lines)
