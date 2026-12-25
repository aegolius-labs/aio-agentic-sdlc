# aio-sdlc-mapping-approval: {"candidate_reality_id":"186575e1-d696-56a5-b9dd-94200a052fa5","identity_approval":{"approved_at":"2026-12-22T07:17:22+00:00","approved_by":"Felix","candidate_reality_id":"186575e1-d696-56a5-b9dd-94200a052fa5","evidence_digest":"094e0ac6d7f86c8422fdba8fb8698e0139ff4ee0ce7800a1e23bcbb7ee4000cd","intent_id":"40566eb0-0911-40cc-a1df-9ff6697734c8","rationale":"This module is the gate: it holds finished work, records the approval and applies the bypass mode. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/approval_gate.py","source_sha256":"3366a730c1e5d15be8d60129b915588df07767408bf3687d30ab39fd7d30f199","symbol_kind":"module","symbol_name":"approval_gate.py","symbol_sha256":"3366a730c1e5d15be8d60129b915588df07767408bf3687d30ab39fd7d30f199"},"intent_id":"40566eb0-0911-40cc-a1df-9ff6697734c8","maintenance_approval":{"approved_at":"2026-12-25T02:15:45.303961+00:00","approved_by":"Felix","evidence_digest":"dc0db5a43da7cec86fd3d157d208e05598aa4d0594c1a8c18a413290988fc583","rationale":"The gate now also says when mapped code changed since its approval; the module is still the gate. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"3be227cec382691fd2f1af2e47022e4cd2d24c8808fd7c1e4dd7f0e787dd12a6"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/approval_gate.py","source_sha256":"30bad0805dd412c5f13fd18f579507acdfdd11c72b857b42bf61be6879607e00","symbol_kind":"module","symbol_name":"approval_gate.py","symbol_sha256":"30bad0805dd412c5f13fd18f579507acdfdd11c72b857b42bf61be6879607e00"}
# aio-sdlc-node: 40566eb0-0911-40cc-a1df-9ff6697734c8
"""The Approval Gate: a person approves work before it completes.

When a diff task leaves the diff, the work it stood for is implemented and its
evidence recorded. In the default `gated` mode the task does not complete on
its own: it waits, blocked as awaiting approval, until a person runs
`aio-sdlc approve`, which records who approved it, when and why, or runs
`aio-sdlc refuse`, which names the acceptance criteria the work does not meet
and returns it to the diff. In `bypass`
mode, for continuous delivery, the task completes as soon as it leaves the
diff. The mode is `approval_mode` in `.aio-agentic-sdlc/config.json`
(owner decision, 2026-11-09).

Triage already gates the start of the work; this gates its end.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Sequence

from aio_agentic_sdlc import core
from aio_agentic_sdlc.config import load_config
from aio_agentic_sdlc.core import AWAITING_APPROVAL, BacklogOperationError
from aio_agentic_sdlc.evidence import AcceptanceRefusal, record_refusals
from aio_agentic_sdlc.state import mutate_backlog

GATED = "gated"
BYPASS = "bypass"
APPROVAL_MODES = (GATED, BYPASS)
DEFAULT_APPROVAL_MODE = GATED


def approval_mode(project_path: str = ".", *, config: dict | None = None) -> str:
    """Return the configured mode. An unknown value fails closed."""

    if config is None:
        config = load_config(project_path)
    mode = config.get("approval_mode", DEFAULT_APPROVAL_MODE)
    if mode not in APPROVAL_MODES:
        raise BacklogOperationError(
            f"config.json approval_mode must be one of {', '.join(APPROVAL_MODES)}; "
            f"found {mode!r}."
        )
    return mode


def hold_for_approval(item: dict[str, Any]) -> None:
    """Block one finished diff task until a person approves it."""

    blockers = [b for b in item.get("blockers", []) if b != AWAITING_APPROVAL]
    item["blockers"] = [*blockers, AWAITING_APPROVAL]
    item["status"] = "Blocked"
    item["resolution"] = "left the diff; awaiting approval"


def awaiting_approval(project_path: str = ".") -> list[str]:
    backlog = core.load_backlog(project_path) or {}
    return sorted(
        name
        for name, item in (backlog.get("nodes") or {}).items()
        if isinstance(item, dict) and AWAITING_APPROVAL in item.get("blockers", [])
    )


def changed_mapping(name: str, project_path: str = ".") -> str | None:
    """Say that a task's code changed since a person approved its mapping."""

    from aio_agentic_sdlc.traceability import build_trace

    item = ((core.load_backlog(project_path) or {}).get("nodes") or {}).get(name)
    intent_id = _intent_id(item) if isinstance(item, dict) else None
    if not intent_id:
        return None
    receipts = build_trace(project_path, intent_id)["implementation"]["receipts"]
    if all(receipt["status"] == "fresh" for receipt in receipts):
        return None
    return (
        "The code changed since a person approved that it implements this. Look at it "
        "with `dag-tool mapping receipt review --project-path . --intent-id "
        f"{intent_id}`, then run `dag-tool mapping receipt refresh`."
    )


def _intent_id(item: dict[str, Any]) -> str | None:
    return item.get("canonical_intent_id") or (item.get("evidence") or {}).get(
        "canonical_guid"
    )


def _way_back(trace: dict[str, Any], intent_id: str) -> str:
    """Return what makes work complete again that no longer is."""

    if trace["implementation"]["classification"] == "confirmed":
        return " Run `aio-sdlc apply` to put it back in the backlog."
    return (
        " If the code is still there, link it again: run `dag-tool generate-reality`, "
        f"then `dag-tool mapping review --project-path . --intent-id {intent_id}` and "
        "`dag-tool mapping approve`, then `dag-tool generate-reality` and `aio-sdlc "
        "apply`. Don't record a triage decision for it: that has an agent build it "
        "again."
    )


def _require_complete(name: str, project_path: str) -> None:
    """Refuse approval of work that was finished once and no longer is.

    A task waits from the moment it leaves the diff. A later edit can remove
    its mapping or its evidence before anyone runs `apply` again.
    """

    from aio_agentic_sdlc.traceability import build_trace, missing_reasons

    item = ((core.load_backlog(project_path) or {}).get("nodes") or {}).get(name)
    if not isinstance(item, dict) or AWAITING_APPROVAL not in item.get("blockers", []):
        return  # approve_task says what is wrong with it
    intent_id = _intent_id(item)
    if not intent_id:
        return
    trace = build_trace(project_path, intent_id)
    if not trace["done"]:
        raise BacklogOperationError(
            f"'{name}' is not complete any more, so it can't be approved. "
            + " ".join(missing_reasons(trace))
            + _way_back(trace, intent_id)
        )


def approve_task(
    name: str,
    *,
    approved_by: str,
    approved_at: datetime,
    rationale: str,
    project_path: str = ".",
) -> dict[str, Any]:
    """Complete one task that awaits approval, recording the approval on it."""

    if not approved_by.strip() or not rationale.strip():
        raise BacklogOperationError("approval needs an approver and a rationale")
    if approved_at.tzinfo is None:
        raise BacklogOperationError("approved_at must include a time zone")
    _require_complete(name, project_path)

    def mutate(data):
        item = (data.get("nodes") or {}).get(name)
        if not isinstance(item, dict):
            raise BacklogOperationError(f"Item '{name}' not found.")
        if AWAITING_APPROVAL not in item.get("blockers", []):
            raise BacklogOperationError(
                f"'{name}' is not awaiting approval. Only work that has left "
                "the diff can be approved."
            )
        item["blockers"] = [b for b in item["blockers"] if b != AWAITING_APPROVAL]
        approval = {
            "approved_by": approved_by.strip(),
            "approved_at": approved_at.isoformat(),
            "rationale": rationale.strip(),
        }
        item["approval"] = approval
        item["status"] = "Completed" if not item["blockers"] else "Blocked"
        item["resolution"] = (
            f"left the diff; approved by {approval['approved_by']}"
            if item["status"] == "Completed"
            else "approved, but other blockers remain"
        )
        return dict(item), True

    return mutate_backlog(project_path, operation="backlog.approve", mutator=mutate)


def refuse_task(
    name: str,
    node: Any,
    *,
    criteria: Sequence[str],
    refused_by: str,
    refused_at: datetime,
    reason: str,
    intention: Any,
    ledger_path: str,
    project_path: str = ".",
) -> dict[str, Any]:
    """Return finished work to the diff for the criteria it does not meet.

    ``node`` is the requirement the task was cut from. The refusal reopens each
    named criterion in the evidence ledger, so the next ingest cuts new work
    that carries the reason. A change of mind is not a refusal: work that meets
    every criterion is changed by revising its intent.
    """

    if not refused_by.strip() or not reason.strip():
        raise BacklogOperationError("a refusal needs a named person and a reason")
    if refused_at.tzinfo is None:
        raise BacklogOperationError("refused_at must include a time zone")
    criteria = list(dict.fromkeys(criteria))
    if not criteria:
        raise BacklogOperationError(
            "a refusal names at least one acceptance criterion the work does not "
            "meet. If it meets them all, revise the intent instead."
        )

    def waiting(item):
        if not isinstance(item, dict):
            raise BacklogOperationError(f"Item '{name}' not found.")
        if AWAITING_APPROVAL not in item.get("blockers", []):
            if item.get("status") == "Completed" and item.get("refusal"):
                raise BacklogOperationError(f"'{name}' was already refused.")
            if item.get("status") == "Completed":
                raise BacklogOperationError(
                    f"'{name}' is already accepted, so it can't be refused. If it "
                    "has a defect, record a QA finding, which reopens the "
                    "criterion. If you want something else, revise the intent."
                )
            raise BacklogOperationError(
                f"'{name}' is not awaiting approval. Only work that has left "
                "the diff can be refused."
            )

    waiting(((core.load_backlog(project_path) or {}).get("nodes") or {}).get(name))
    if node is None:
        raise BacklogOperationError(
            f"'{name}' was not cut from one requirement, so it has no acceptance "
            "criterion to refuse it on. Revise the intent instead."
        )
    record_refusals(
        ledger_path,
        intention,
        [
            AcceptanceRefusal(
                intent_id=node.id.lower(),
                criterion_id=criterion,
                task=name,
                reason=reason.strip(),
                refused_by=refused_by.strip(),
                recorded_at=refused_at,
            )
            for criterion in criteria
        ],
        project_root=project_path,
    )

    def mutate(data):
        item = (data.get("nodes") or {}).get(name)
        waiting(item)
        item["blockers"] = [b for b in item["blockers"] if b != AWAITING_APPROVAL]
        item["refusal"] = {
            "refused_by": refused_by.strip(),
            "refused_at": refused_at.isoformat(),
            "criteria": criteria,
            "reason": reason.strip(),
        }
        # This step's own work stays finished. What the person refused is the
        # requirement, and that comes back from the diff as new work.
        item["status"] = "Completed" if not item["blockers"] else "Blocked"
        item["resolution"] = (
            f"refused by {refused_by.strip()} on {', '.join(criteria)}, and the "
            f"requirement went back to the diff. Reason: {reason.strip()}"
        )
        return dict(item), True

    return mutate_backlog(project_path, operation="backlog.refuse", mutator=mutate)
