"""A person reports a problem with a requirement that already works.

Accepting work isn't the end of it: a defect can show up later. The person names
the requirement, the acceptance criterion it breaks and what happens. That is
evidence about the software, so it never edits the requirement. It reopens the
criterion, as a refusal at acceptance does, and the requirement returns to the
diff as work that carries the person's words.

Wanting something else is not a problem with the software. That changes the
requirement, and goes through Intake.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    AcceptanceRefusal,
    record_refusals,
)
from aio_agentic_sdlc.project_view import TO_ACCEPT, WORKING, project_view
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE


def _find(view: dict[str, Any], wanted: str) -> dict[str, Any]:
    """Return the one requirement with this GUID or name."""

    try:
        key, value = "id", str(UUID(wanted))
    except ValueError:
        key, value = "name", wanted
    found = [r for r in view["requirements"] if r[key] == value]
    if not found:
        raise BacklogOperationError(f"There is no requirement '{wanted}'.")
    if len(found) > 1:
        listed = ", ".join(r["id"] for r in found)
        raise BacklogOperationError(
            f"{len(found)} requirements are named '{wanted}'. Give the GUID: {listed}"
        )
    return found[0]


def reopen_requirement(
    requirement: str,
    *,
    criteria: list[str],
    reported_by: str,
    reported_at: datetime,
    reason: str,
    project_path: str | Path = ".",
) -> dict[str, Any]:
    """Reopen the criteria a person says a working requirement breaks."""

    if not reported_by.strip() or not reason.strip():
        raise BacklogOperationError("a problem needs a named person and what happens")
    criteria = list(dict.fromkeys(criteria))
    if not criteria:
        raise BacklogOperationError(
            "a problem names at least one acceptance criterion that it breaks. If it "
            "breaks none of them, state it as a new requirement instead."
        )
    root = Path(project_path)
    found = _find(project_view(root), requirement)
    if found["state"] == TO_ACCEPT:
        raise BacklogOperationError(
            f"'{found['name']}' waits to be accepted. Send it back with "
            "`aio-sdlc refuse`."
        )
    if found["state"] != WORKING:
        raise BacklogOperationError(
            f"'{found['name']}' is not finished: its state is {found['state']}. Only "
            "a requirement that works can be reopened."
        )
    record_refusals(
        root / EVIDENCE_LEDGER_FILE,
        DAGManager.load(str(root / INTENTION_DAG_FILE)),
        [
            AcceptanceRefusal(
                intent_id=found["id"],
                criterion_id=criterion,
                task=found["name"],
                reason=reason.strip(),
                refused_by=reported_by.strip(),
                recorded_at=reported_at,
            )
            for criterion in criteria
        ],
        project_root=root,
    )
    return found
