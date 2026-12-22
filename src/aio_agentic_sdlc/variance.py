# aio-sdlc-mapping-approval: {"approved_at":"2026-12-22T08:40:42+00:00","approved_by":"Felix","candidate_reality_id":"093ee989-a596-574b-ac6d-017157c6fb0a","evidence_digest":"401265400fc5d2fd9e05c51cf0178fb27c94ed51f387edcb5762206edb029c40","intent_id":"483abc2c-fab5-460f-9cd7-47bc25e0d3b3","rationale":"This module holds the task, writes the inbox document and releases the task. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/variance.py","source_sha256":"da7791f13ba42242be3065bb6f1705eabd3c53c6cf3f5336b934e0e13942a5a6","symbol_kind":"module","symbol_name":"variance.py","symbol_sha256":"da7791f13ba42242be3065bb6f1705eabd3c53c6cf3f5336b934e0e13942a5a6"}
# aio-sdlc-node: 483abc2c-fab5-460f-9cd7-47bc25e0d3b3
"""The Variance Report Router: what happens when a requirement can't be built.

An implementing agent that finds its requirement contradictory or impossible
changes nothing and ends its reply with a variance report. The task is then
held, blocked with that reason, instead of waiting for evidence that will never
come. The report also becomes a document in the inbox, so the next
`aio-sdlc plan` gives it to the Architect, who proposes a revision for a person
to decide. A new revision of the intent releases the task.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.dag_store import guarded_file_path
from aio_agentic_sdlc.state import mutate_backlog
from aio_agentic_sdlc.workspace import INBOX_DIR

VARIANCE_HEADING = "VARIANCE REPORT"
VARIANCE_BLOCKER = "Variance report"
VARIANCE_RULE = (
    "- If the requirement contradicts itself or the code, or cannot be built as "
    "written, do not work around it. Change nothing, and end your reply with a "
    f"line that says only {VARIANCE_HEADING}, followed by what the requirement "
    "asks for, what the code or a dependency allows instead, and the smallest "
    "decision a person must make."
)


def variance_report(reply: Any) -> str | None:
    """Return the report an agent's reply ends with, or None."""

    if not isinstance(reply, str):
        return None
    lines = reply.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip(" \t#*_:").upper() == VARIANCE_HEADING:
            report = "\n".join(lines[index + 1 :]).strip()
            return report or "The agent gave no details."
    return None


def intent_revision(node: Any) -> int | None:
    """Return the current revision of a node's intent."""

    if node is None or node.intent is None:
        return None
    return node.intent.revision_history[-1].revision


def hold_for_variance(
    name: str, report: str, node: Any = None, *, project_path: str = "."
) -> str:
    """Block the task with the report and put the report in the inbox."""

    subject = node.name if node is not None else name
    identity = node.id if node is not None else name
    slug = re.sub(r"[^a-z0-9]+", "-", identity.lower()).strip("-")[:60]
    relative = f"{INBOX_DIR}/variance-{slug}.md"
    lines = [f"# Variance report: {subject}", ""]
    if node is not None:
        lines += [
            f"Intention node `{node.id}`, revision {intent_revision(node)}, could "
            "not be built as written.",
            "",
        ]
    path = guarded_file_path(Path(project_path) / relative, create_parent=True)
    path.write_text("\n".join([*lines, report, ""]), encoding="utf-8")

    def mutate(data):
        item = (data.get("nodes") or {}).get(name)
        if not isinstance(item, dict):
            raise BacklogOperationError(f"Item '{name}' not found.")
        blockers = [b for b in item.get("blockers", []) if b != VARIANCE_BLOCKER]
        item["blockers"] = [*blockers, VARIANCE_BLOCKER]
        item["status"] = "Blocked"
        item["variance"] = {
            "report": report,
            "document": relative,
            "intent_revision": intent_revision(node),
        }
        return None, True

    mutate_backlog(project_path, operation="backlog.variance", mutator=mutate)
    return relative


def release_variance(item: dict[str, Any]) -> None:
    """Clear a variance report that no longer applies."""

    item.pop("variance", None)
    blockers = item.get("blockers", [])
    if VARIANCE_BLOCKER not in blockers:
        return
    item["blockers"] = [b for b in blockers if b != VARIANCE_BLOCKER]
    if item.get("status") == "Blocked" and not item["blockers"]:
        item["status"] = "New"


def release_if_revised(item: dict[str, Any], node: Any) -> None:
    """Release a held task once its intent has a newer revision."""

    variance = item.get("variance")
    if not isinstance(variance, dict):
        return
    recorded, current = variance.get("intent_revision"), intent_revision(node)
    if VARIANCE_BLOCKER not in item.get("blockers", []) or (
        recorded is not None and current is not None and current > recorded
    ):
        release_variance(item)
