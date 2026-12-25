"""Explicit evidence model: what justifies, or limits, a completion claim.

A source mapping says which symbol implements an Intention node. It does not
say the node's acceptance criteria hold. This module grades each required
evidence reference of each acceptance criterion on one ordered scale
(ADR 0003):

    declared < mapped < structural < tested < behaviorally_verified < approved

`declared` and `mapped` are derived: every criterion is declared, and a
criterion is mapped when its node's canonical GUID is confirmed in Reality.
The higher levels come only from records in the evidence ledger
(`.aio-agentic-sdlc/evidence.json`), each bound to one exact
(intent, criterion, reference) triple. A reference is satisfied when its
achieved level reaches the level its kind requires. A node is complete only
when it is mapped and every reference of every criterion is satisfied.

Grading is read-only. Recording goes through `record_evidence`, which locks,
validates and atomically replaces the ledger. Evidence never edits intent.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Literal, Self
from uuid import UUID

from filelock import FileLock
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Node
from aio_agentic_sdlc.dag_store import guarded_file_path
from aio_agentic_sdlc.intent_ir import AcceptanceCriterion, NonEmptyStr

EVIDENCE_SCHEMA_VERSION = 1
EVIDENCE_LEDGER_FILE = ".aio-agentic-sdlc/evidence.json"
DEFAULT_MAX_CRITERIA = 20


class EvidenceError(ValueError):
    """The evidence ledger or a record cannot be used."""


class EvidenceLevel(str, Enum):
    DECLARED = "declared"
    MAPPED = "mapped"
    STRUCTURAL = "structural"
    TESTED = "tested"
    BEHAVIORALLY_VERIFIED = "behaviorally_verified"
    APPROVED = "approved"

    @property
    def rank(self) -> int:
        return LEVEL_ORDER.index(self)


LEVEL_ORDER = tuple(EvidenceLevel)
DERIVED_LEVELS = {EvidenceLevel.DECLARED, EvidenceLevel.MAPPED}

# The level a reference must reach, chosen by the kind before its first colon.
# Kinds not listed need structural evidence: the artifact exists as named.
REQUIRED_LEVEL_BY_KIND = {
    "reconciliation": EvidenceLevel.MAPPED,
    "test": EvidenceLevel.TESTED,
    "ci": EvidenceLevel.BEHAVIORALLY_VERIFIED,
    "demo": EvidenceLevel.BEHAVIORALLY_VERIFIED,
    "fixture": EvidenceLevel.BEHAVIORALLY_VERIFIED,
    "qa": EvidenceLevel.BEHAVIORALLY_VERIFIED,
    "approval": EvidenceLevel.APPROVED,
    "review": EvidenceLevel.APPROVED,
}


def required_level(reference: str) -> EvidenceLevel:
    """Return the level a required evidence reference must reach."""

    kind = reference.split(":", 1)[0].strip().casefold()
    return REQUIRED_LEVEL_BY_KIND.get(kind, EvidenceLevel.STRUCTURAL)


class EvidenceRecord(BaseModel):
    """One observation that one required evidence reference reached a level."""

    model_config = ConfigDict(extra="forbid")

    intent_id: NonEmptyStr
    criterion_id: NonEmptyStr
    reference: NonEmptyStr
    level: EvidenceLevel
    locator: NonEmptyStr
    summary: NonEmptyStr
    recorded_by: NonEmptyStr
    recorded_at: datetime
    approved_by: NonEmptyStr | None = None
    # The criterion's wording when this was recorded. Records made before
    # 2026-12-24 have none and count for any wording.
    statement_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("intent_id")
    @classmethod
    def canonical_intent_id(cls, value: str) -> str:
        return _canonical_uuid(value)

    @field_validator("recorded_at")
    @classmethod
    def timezone_aware(cls, value: datetime) -> datetime:
        return _timezone_aware(value)

    def is_about(self, criterion: AcceptanceCriterion) -> bool:
        """Whether the criterion still says what it said when this was recorded."""

        return self.statement_sha256 in (None, _statement_digest(criterion))

    @model_validator(mode="after")
    def recorded_level_rules(self) -> Self:
        if self.level in DERIVED_LEVELS:
            raise EvidenceError(
                f"{self.level.value} is derived from intent and mapping; "
                "it cannot be recorded"
            )
        if self.level == EvidenceLevel.APPROVED and not self.approved_by:
            raise EvidenceError("approved evidence requires approved_by")
        if self.level != EvidenceLevel.APPROVED and self.approved_by:
            raise EvidenceError("approved_by is only valid on approved evidence")
        return self

    def key(self) -> tuple[str, str, str]:
        return (self.intent_id, self.criterion_id, self.reference)


def _statement_digest(criterion: AcceptanceCriterion) -> str:
    """SHA-256 of a criterion's statement, ignoring how its lines are wrapped."""

    return hashlib.sha256(" ".join(criterion.statement.split()).encode()).hexdigest()


def _canonical_uuid(value: str) -> str:
    try:
        canonical = str(UUID(value))
    except ValueError as exc:
        raise EvidenceError("intent_id must be a canonical UUID") from exc
    if canonical != value:
        raise EvidenceError("intent_id must be a canonical lowercase UUID")
    return value


def _timezone_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise EvidenceError("recorded_at must be timezone-aware")
    return value


QA_DISPOSITIONS = ("revert-node", "bug-handoff")


class QADefect(BaseModel):
    """What a finding says went wrong, kept so that the fix can be handed over."""

    model_config = ConfigDict(extra="forbid")

    summary: NonEmptyStr
    expected: NonEmptyStr
    actual: NonEmptyStr
    preconditions: list[NonEmptyStr] = Field(default_factory=list)
    steps: list[NonEmptyStr] = Field(default_factory=list)


REVERT_NODE = "revert-node"
NEW_REQUIREMENT = "new-requirement"
LEAVE = "leave"
# Not a disposition: what is proposed when only a person can choose one.
ASK_PERSON = "ask-person"


class QADisposition(BaseModel):
    """The disposition this framework chose for one QA finding (Seam B).

    `revert-node` reopens one acceptance criterion of an approved Intention
    node: evidence recorded before it no longer counts for that criterion, so
    the node returns to the diff until fresh evidence is recorded. It needs a
    named approver and never edits the Intention DAG. `new-requirement` and
    `leave` are a person's answer about a defect that no approved requirement
    covers; `intent_id` then names the requirement that was drafted. Choosing
    other than the proposed disposition also needs a named approver.
    `bug-handoff` is no longer chosen, but ledgers from before 0.64.0 hold it.

    `defect` tells the implementing agent what to fix. `superseded_evidence`
    maps each file or URL that backed the criterion when it was reopened to the
    file's SHA-256 (empty for a URL). That evidence passed with the defect in
    the code, so unchanged it can't show the fix. Both are additive: a record
    without them is written, and digested, as before.
    """

    model_config = ConfigDict(extra="forbid")

    source: NonEmptyStr
    session_id: NonEmptyStr
    finding_id: NonEmptyStr
    findings_digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    title: NonEmptyStr
    disposition: Literal["revert-node", "new-requirement", "leave", "bug-handoff"]
    proposed_disposition: Literal["revert-node", "ask-person", "bug-handoff"]
    intent_id: NonEmptyStr | None = None
    criterion_id: NonEmptyStr | None = None
    reason: NonEmptyStr
    recorded_by: NonEmptyStr
    recorded_at: datetime
    approved_by: NonEmptyStr | None = None
    defect: QADefect | None = None
    superseded_evidence: dict[str, str] | None = None

    @field_validator("intent_id")
    @classmethod
    def canonical_intent_id(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _canonical_uuid(value)

    @field_validator("recorded_at")
    @classmethod
    def timezone_aware(cls, value: datetime) -> datetime:
        return _timezone_aware(value)

    @model_validator(mode="after")
    def disposition_rules(self) -> Self:
        if self.disposition == "revert-node":
            if self.intent_id is None or self.criterion_id is None:
                raise EvidenceError(
                    "revert-node names the Intention node and the acceptance "
                    "criterion it reopens"
                )
            if not self.approved_by:
                raise EvidenceError(
                    "revert-node requires approved_by: a person approves it"
                )
        elif self.criterion_id is not None:
            raise EvidenceError(f"{self.disposition} reopens no criterion")
        if self.disposition in (NEW_REQUIREMENT, LEAVE) and not self.approved_by:
            raise EvidenceError(
                f"{self.disposition} requires approved_by: a person decides it"
            )
        if self.disposition != self.proposed_disposition and not self.approved_by:
            raise EvidenceError(
                "choosing other than the proposed disposition requires approved_by"
            )
        return self


class AcceptanceRefusal(BaseModel):
    """A person's refusal of finished work: one criterion it does not meet.

    It reopens the criterion exactly as a `revert-node` disposition does, and
    like one it never edits the Intention DAG. `superseded_evidence` has the
    same meaning as there.
    """

    model_config = ConfigDict(extra="forbid")

    intent_id: NonEmptyStr
    criterion_id: NonEmptyStr
    task: NonEmptyStr
    reason: NonEmptyStr
    refused_by: NonEmptyStr
    recorded_at: datetime
    superseded_evidence: dict[str, str] | None = None

    @field_validator("intent_id")
    @classmethod
    def canonical_intent_id(cls, value: str) -> str:
        return _canonical_uuid(value)

    @field_validator("recorded_at")
    @classmethod
    def timezone_aware(cls, value: datetime) -> datetime:
        return _timezone_aware(value)

    @property
    def source(self) -> str:
        return f"refused by {self.refused_by} on {self.recorded_at.isoformat()}"

    @property
    def title(self) -> str:
        return self.reason


class DeliveryRecord(BaseModel):
    """Where accepted work went: its commit, and its release if it has one.

    A delivery is an observation about work that a person already accepted. It
    satisfies no criterion and reopens none.
    """

    model_config = ConfigDict(extra="forbid")

    intent_id: NonEmptyStr
    commit: str = Field(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
    pull_request: NonEmptyStr | None = None
    release: NonEmptyStr | None = None
    recorded_by: NonEmptyStr
    recorded_at: datetime

    @field_validator("intent_id")
    @classmethod
    def canonical_intent_id(cls, value: str) -> str:
        return _canonical_uuid(value)

    @field_validator("recorded_at")
    @classmethod
    def timezone_aware(cls, value: datetime) -> datetime:
        return _timezone_aware(value)


class EvidenceLedger(BaseModel):
    """The committed evidence ledger, schema version 1.

    `qa_dispositions`, `refusals` and `deliveries` are additive: a ledger
    without any is written, and digested, exactly as before they existed.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = EVIDENCE_SCHEMA_VERSION
    records: list[EvidenceRecord] = Field(default_factory=list)
    qa_dispositions: list[QADisposition] = Field(default_factory=list)
    refusals: list[AcceptanceRefusal] = Field(default_factory=list)
    deliveries: list[DeliveryRecord] = Field(default_factory=list)

    def reopenings(
        self, intent_id: str, criterion_id: str
    ) -> list[QADisposition | AcceptanceRefusal]:
        """Everything that reopened one criterion: QA findings and refusals."""

        subject = (intent_id, criterion_id)
        return [
            entry
            for entry in (
                *(d for d in self.qa_dispositions if d.disposition == "revert-node"),
                *self.refusals,
            )
            if (entry.intent_id, entry.criterion_id) == subject
        ]

    def digest_payload(self) -> dict[str, Any]:
        """The JSON form triage digests; absent additive fields are left out.

        Deliveries are always left out: they say where accepted work went, so
        recording one must not disturb a triage decision.
        """

        payload = self.model_dump(mode="json", exclude={"deliveries"})
        for record in payload["records"]:
            if record["statement_sha256"] is None:
                del record["statement_sha256"]
        if not payload["qa_dispositions"]:
            del payload["qa_dispositions"]
        if not payload["refusals"]:
            del payload["refusals"]
        for disposition in payload.get("qa_dispositions", []):
            for field in ("defect", "superseded_evidence"):
                if disposition[field] is None:
                    del disposition[field]
        return payload


def load_evidence_ledger(path: str | Path) -> EvidenceLedger:
    """Load and validate a ledger; a missing file is an empty ledger."""

    target = guarded_file_path(path)
    if not target.exists():
        return EvidenceLedger()
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EvidenceError(f"evidence ledger is not valid JSON: {exc}") from exc
    return EvidenceLedger.model_validate(payload)


def _write_ledger(target: Path, ledger: EvidenceLedger) -> None:
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            payload = ledger.model_dump(mode="json", exclude_none=True)
            for additive in ("qa_dispositions", "refusals", "deliveries"):
                if not payload[additive]:
                    del payload[additive]
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _criterion(intention: DAGManager, record: EvidenceRecord):
    node = next(
        (n for n in intention.nodes.values() if str(UUID(n.id)) == record.intent_id),
        None,
    )
    if node is None or node.intent is None:
        raise EvidenceError(
            f"no Intention node with Intent IR has id {record.intent_id}"
        )
    criterion = next(
        (c for c in node.intent.acceptance_criteria if c.id == record.criterion_id),
        None,
    )
    if criterion is None:
        raise EvidenceError(
            f"'{node.name}' has no acceptance criterion {record.criterion_id}"
        )
    if record.reference not in criterion.required_evidence:
        raise EvidenceError(
            f"criterion {record.criterion_id} does not require '{record.reference}'"
        )
    return node, criterion


def locator_source(locator: str) -> str:
    """The file or URL a locator points into, without its test or anchor."""

    return _locator_path(locator) or locator.strip()


def _source_digest(source: str, project_root: str | Path) -> str | None:
    """SHA-256 of a source file, "" for a URL, None when it can't be compared."""

    if "://" in source:
        return ""
    path = Path(project_root).resolve() / source
    if not path.is_file():
        return None
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def _is_behavioral(reference: str) -> bool:
    return required_level(reference) in {
        EvidenceLevel.TESTED,
        EvidenceLevel.BEHAVIORALLY_VERIFIED,
    }


def _reject_superseded_evidence(
    ledger: EvidenceLedger,
    record: EvidenceRecord,
    criterion,
    project_root: str | Path,
) -> None:
    """Refuse to close a reopened criterion with the evidence that missed the defect.

    The first record after the reopening must come from a file or URL that is new
    or has changed since. Where the criterion asks for a test or a run, it must
    be that evidence. Other references may then be recorded again unchanged: a
    schema, for example, need not change for a fix.
    """

    reopenings = ledger.reopenings(record.intent_id, record.criterion_id)
    if not reopenings:
        return
    latest = max(reopenings, key=lambda d: d.recorded_at)
    if not latest.superseded_evidence or record.recorded_at <= latest.recorded_at:
        return
    behavioral = any(_is_behavioral(r) for r in criterion.required_evidence)

    def shows_the_fix(candidate: EvidenceRecord) -> bool:
        if behavioral and not _is_behavioral(candidate.reference):
            return False
        source = locator_source(candidate.locator)
        before = latest.superseded_evidence.get(source)
        return before is None or before != _source_digest(source, project_root)

    fresh = [
        r
        for r in ledger.records
        if (r.intent_id, r.criterion_id) == (record.intent_id, record.criterion_id)
        and r.recorded_at > latest.recorded_at
    ]
    if any(shows_the_fix(r) for r in [record, *fresh]):
        return
    raise EvidenceError(
        f"{record.locator} can't close {record.criterion_id} yet: {latest.source} "
        f"('{latest.title}') reopened it. First record evidence from a test or run "
        "that is new or has changed since then, and that fails on the defect."
    )


def record_evidence(
    ledger_path: str | Path,
    intention: DAGManager,
    record: EvidenceRecord,
    *,
    project_root: str | Path | None = None,
) -> int:
    """Append one record bound to an existing criterion; return the record count."""

    _, criterion = _criterion(intention, record)
    if project_root is not None and _locator_missing(record.locator, project_root):
        raise EvidenceError(f"locator does not exist: {record.locator}")
    record = record.model_copy(
        update={"statement_sha256": _statement_digest(criterion)}
    )
    target = guarded_file_path(ledger_path)
    with FileLock(f"{target}.lock", timeout=30):
        ledger = load_evidence_ledger(target)
        reopened_at = max(
            (
                d.recorded_at
                for d in ledger.reopenings(record.intent_id, record.criterion_id)
            ),
            default=None,
        )
        # A record that predates a reopening of its criterion, or a change to
        # what the criterion says, no longer counts, so fresh evidence at the
        # same level is not a duplicate.
        if any(
            existing.key() == record.key()
            and existing.level == record.level
            and existing.is_about(criterion)
            and (reopened_at is None or existing.recorded_at > reopened_at)
            for existing in ledger.records
        ):
            raise EvidenceError(
                f"{record.reference} already has {record.level.value} evidence "
                f"for {record.criterion_id}"
            )
        if project_root is not None:
            _reject_superseded_evidence(ledger, record, criterion, project_root)
        ledger.records.append(record)
        _write_ledger(target, ledger)
        return len(ledger.records)


def record_qa_disposition(
    ledger_path: str | Path,
    intention: DAGManager,
    disposition: QADisposition,
    *,
    project_root: str | Path | None = None,
) -> int:
    """Append one finding's disposition; a finding takes exactly one.

    With `project_root`, a `revert-node` also records which evidence backed the
    criterion, so that the same evidence can't close it again.
    """

    if disposition.disposition == "revert-node":
        node = next(
            (
                n
                for n in intention.nodes.values()
                if str(UUID(n.id)) == disposition.intent_id
            ),
            None,
        )
        if node is None or node.intent is None:
            raise EvidenceError(
                f"no Intention node with Intent IR has id {disposition.intent_id}"
            )
        if not any(
            c.id == disposition.criterion_id for c in node.intent.acceptance_criteria
        ):
            raise EvidenceError(
                f"'{node.name}' has no acceptance criterion {disposition.criterion_id}"
            )
    target = guarded_file_path(ledger_path)
    with FileLock(f"{target}.lock", timeout=30):
        ledger = load_evidence_ledger(target)
        existing = next(
            (d for d in ledger.qa_dispositions if d.source == disposition.source),
            None,
        )
        if existing is not None:
            raise EvidenceError(
                f"{disposition.source} already has disposition {existing.disposition}"
            )
        if disposition.disposition == "revert-node":
            _reject_empty_reopening(
                ledger,
                disposition.intent_id,
                disposition.criterion_id,
                disposition.recorded_at,
            )
        if project_root is not None and disposition.disposition == "revert-node":
            superseded = _supporting_sources(
                ledger, disposition.intent_id, disposition.criterion_id, project_root
            )
            if superseded:
                disposition = disposition.model_copy(
                    update={"superseded_evidence": superseded}
                )
        ledger.qa_dispositions.append(disposition)
        _write_ledger(target, ledger)
        return len(ledger.qa_dispositions)


def _reject_empty_reopening(
    ledger: EvidenceLedger, intent_id: str, criterion_id: str, reopened_at: datetime
) -> None:
    """Refuse to reopen a criterion at a time before its evidence was recorded.

    Only evidence older than the reopening stops counting, so this one would be
    recorded and change nothing.
    """

    latest = max(
        (
            r.recorded_at
            for r in ledger.records
            if (r.intent_id, r.criterion_id) == (intent_id, criterion_id)
        ),
        default=None,
    )
    if latest is not None and reopened_at <= latest:
        raise EvidenceError(
            f"{reopened_at.isoformat()} is not after the latest evidence for "
            f"{criterion_id}, recorded at {latest.isoformat()}, so {criterion_id} "
            "would stay met. Leave the time out to use the current time."
        )


def _supporting_sources(
    ledger: EvidenceLedger,
    intent_id: str,
    criterion_id: str,
    project_root: str | Path,
) -> dict[str, str]:
    """The files and URLs that back a criterion now, each with its digest."""

    sources = {
        locator_source(r.locator)
        for r in ledger.records
        if (r.intent_id, r.criterion_id) == (intent_id, criterion_id)
    }
    digests = {s: _source_digest(s, project_root) for s in sorted(sources)}
    return {s: d for s, d in digests.items() if d is not None}


def record_refusals(
    ledger_path: str | Path,
    intention: DAGManager,
    refusals: list[AcceptanceRefusal],
    *,
    project_root: str | Path,
) -> None:
    """Reopen every criterion a person refused, all of them or none."""

    for refusal in refusals:
        node = next(
            (
                n
                for n in intention.nodes.values()
                if str(UUID(n.id)) == refusal.intent_id
            ),
            None,
        )
        known = (
            [c.id for c in node.intent.acceptance_criteria]
            if node is not None and node.intent is not None
            else []
        )
        if refusal.criterion_id not in known:
            raise EvidenceError(
                f"there is no acceptance criterion {refusal.criterion_id} to refuse "
                f"this work on. It has: {', '.join(known) or 'none'}"
            )
    target = guarded_file_path(ledger_path)
    with FileLock(f"{target}.lock", timeout=30):
        ledger = load_evidence_ledger(target)
        for refusal in refusals:
            _reject_empty_reopening(
                ledger, refusal.intent_id, refusal.criterion_id, refusal.recorded_at
            )
            superseded = _supporting_sources(
                ledger, refusal.intent_id, refusal.criterion_id, project_root
            )
            ledger.refusals.append(
                refusal.model_copy(update={"superseded_evidence": superseded or None})
            )
        _write_ledger(target, ledger)


def record_delivery(
    ledger_path: str | Path,
    delivery: DeliveryRecord,
    *,
    counts_since: datetime | None = None,
) -> None:
    """Append one delivery; the same commit and release are recorded once.

    A record from `counts_since` or earlier no longer counts as a delivery, so
    it does not stand in the way of a new one.
    """

    target = guarded_file_path(ledger_path)
    with FileLock(f"{target}.lock", timeout=30):
        ledger = load_evidence_ledger(target)
        key = (delivery.intent_id, delivery.commit, delivery.release)
        if any(
            (d.intent_id, d.commit, d.release) == key
            and (counts_since is None or d.recorded_at > counts_since)
            for d in ledger.deliveries
        ):
            raise EvidenceError("this delivery is already recorded")
        ledger.deliveries.append(delivery)
        _write_ledger(target, ledger)


def _locator_path(locator: str) -> str | None:
    if "://" in locator:
        return None
    path = locator.split("::", 1)[0].split("#", 1)[0].strip()
    return path if "/" in path or "." in path else None


def _locator_missing(locator: str, project_root: str | Path) -> bool:
    path = _locator_path(locator)
    if path is None:
        return False
    root = Path(project_root).resolve()
    candidate = (root / path).resolve()
    if root != candidate and root not in candidate.parents:
        return True
    return not candidate.exists()


# aio-sdlc-mapping-approval: {"candidate_reality_id":"246e0cb3-0815-5d3f-a08c-1b66539a8121","identity_approval":{"approved_at":"2026-11-05T19:30:00+00:00","approved_by":"Felix","candidate_reality_id":"246e0cb3-0815-5d3f-a08c-1b66539a8121","evidence_digest":"074fd7132e7343161ef9a1ddf66b74e213fdef07d2a2aa26f0d11c851ff51564","intent_id":"6b1b3459-38a0-5cd5-8ff4-1453f17c3d76","rationale":"EvidenceEvaluator grades acceptance evidence, which is this node's responsibility. Approved by Claude under Felix's standing approval of 2026-11-05. Identity only; acceptance criteria are graded separately.","schema_version":1,"source_path":"src/aio_agentic_sdlc/evidence.py","source_sha256":"3da3ed486a426e083c19e225c638f6b0eabd2488f80646ad52568c14a5f152b4","symbol_kind":"class","symbol_name":"EvidenceEvaluator"},"intent_id":"6b1b3459-38a0-5cd5-8ff4-1453f17c3d76","maintenance_approval":{"approved_at":"2026-12-24T23:27:29.217690+00:00","approved_by":"Felix","evidence_digest":"57c2c64990aca9e474b67e667a6faddec5c0ba033519bdaac5613f772d7edd29","rationale":"EvidenceEvaluator now ignores evidence for an earlier wording of a criterion; it is still the evidence grader. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"d84d9704770b17d59717c4eb5eee9e333585d385a343f372e5f388af4686edb6"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/evidence.py","source_sha256":"6dc0febdcbe60a79a5c2d906e8a179ebf8db4614ccd12d3e9e1c666905bc843d","symbol_kind":"class","symbol_name":"EvidenceEvaluator","symbol_sha256":"c63905dc1364e98cb61129cf7f4b3982214c59a5b5db5fba7dcf7fcf3c989de0"}
# aio-sdlc-node: 6b1b3459-38a0-5cd5-8ff4-1453f17c3d76
class EvidenceEvaluator:
    """Grade acceptance criteria against derived levels and ledger records."""

    def __init__(
        self,
        ledger: EvidenceLedger,
        *,
        project_root: str | Path | None = None,
    ):
        self.ledger = ledger
        self.project_root = project_root
        self._records: dict[tuple[str, str, str], list[EvidenceRecord]] = {}
        for record in ledger.records:
            self._records.setdefault(record.key(), []).append(record)

    def _usable(self, record: EvidenceRecord) -> bool:
        return self.project_root is None or not _locator_missing(
            record.locator, self.project_root
        )

    def evaluate(
        self,
        node: Node,
        *,
        mapped: bool,
        max_criteria: int = DEFAULT_MAX_CRITERIA,
    ) -> dict[str, Any] | None:
        """Return the node's acceptance grading, or None without Intent IR."""

        if node.intent is None:
            return None
        intent_id = str(UUID(node.id))
        base = EvidenceLevel.MAPPED if mapped else EvidenceLevel.DECLARED
        criteria = []
        unverified_criteria = 0
        broken_records = 0
        outdated_records = 0
        for criterion in node.intent.acceptance_criteria:
            references = []
            # An approved revert-node QA finding or a person's refusal reopens
            # one criterion: only evidence recorded after the latest counts.
            reopened_by = self.ledger.reopenings(intent_id, criterion.id)
            reopened_at = max((d.recorded_at for d in reopened_by), default=None)
            for reference in criterion.required_evidence:
                records = self._records.get((intent_id, criterion.id, reference), [])
                usable = [r for r in records if self._usable(r)]
                broken_records += len(records) - len(usable)
                current = [r for r in usable if r.is_about(criterion)]
                outdated_records += len(usable) - len(current)
                usable = current
                if reopened_at is not None:
                    usable = [r for r in usable if r.recorded_at > reopened_at]
                achieved = max(
                    [base, *(r.level for r in usable)], key=lambda level: level.rank
                )
                needed = required_level(reference)
                satisfied = mapped and achieved.rank >= needed.rank
                if (
                    needed == EvidenceLevel.MAPPED
                    and reference != f"reconciliation:intent:{intent_id}"
                    and not any(r.level.rank >= needed.rank for r in usable)
                ):
                    satisfied = False
                if reopened_at is not None and not any(
                    r.level.rank >= needed.rank for r in usable
                ):
                    satisfied = False
                entry = {
                    "reference": reference,
                    "required_level": needed.value,
                    "achieved_level": achieved.value,
                    "satisfied": satisfied,
                }
                supporting = [
                    {"level": r.level.value, "locator": r.locator, "summary": r.summary}
                    for r in sorted(usable, key=lambda r: -r.level.rank)
                ]
                if supporting:
                    entry["supporting"] = supporting
                references.append(entry)
            satisfied = all(entry["satisfied"] for entry in references)
            if not satisfied:
                unverified_criteria += 1
            entry = {
                "id": criterion.id,
                "level": min(
                    (EvidenceLevel(e["achieved_level"]) for e in references),
                    key=lambda level: level.rank,
                ).value,
                "satisfied": satisfied,
                "references": references,
            }
            if reopened_by:
                entry["reopened_by"] = sorted(d.source for d in reopened_by)
            criteria.append(entry)
        returned = criteria[:max_criteria]
        result = {
            "complete": mapped and unverified_criteria == 0,
            "level": min(
                (EvidenceLevel(c["level"]) for c in criteria),
                key=lambda level: level.rank,
            ).value,
            "criteria_total": len(criteria),
            "criteria_unverified": unverified_criteria,
            "unverified_criteria": [c["id"] for c in criteria if not c["satisfied"]],
            "criteria": returned,
            "criteria_truncated": len(returned) < len(criteria),
        }
        if broken_records:
            result["records_with_missing_locator"] = broken_records
        if outdated_records:
            result["records_for_an_earlier_wording"] = outdated_records
        return result

    def orphaned_records(self, intention: DAGManager) -> list[dict[str, str]]:
        """Records whose intent, criterion or reference no longer exists."""

        orphaned = []
        for record in self.ledger.records:
            try:
                _criterion(intention, record)
            except EvidenceError as exc:
                orphaned.append(
                    {
                        "intent_id": record.intent_id,
                        "criterion_id": record.criterion_id,
                        "reference": record.reference,
                        "reason": str(exc),
                    }
                )
        return orphaned
