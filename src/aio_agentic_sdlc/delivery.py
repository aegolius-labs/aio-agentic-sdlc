"""The Delivery Record: where accepted work went.

`aio-sdlc deliver` records the commit that carries an accepted requirement, and
optionally its pull request and release. The framework records a delivery; it
never pushes, merges or releases.

Whether a merge or a release counts as delivered depends on the project, so its
user chooses during setup (owner decision, 2026-12-24). The choice is
`delivered_when` in `.aio-agentic-sdlc/config.json`.
"""

from __future__ import annotations

import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from aio_agentic_sdlc import core
from aio_agentic_sdlc.approval_gate import GATED, approval_mode
from aio_agentic_sdlc.config import load_config
from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    DeliveryRecord,
    EvidenceLedger,
    locator_source,
    record_delivery,
)

MERGE = "merge"
RELEASE = "release"
DELIVERED_WHEN = (MERGE, RELEASE)
UNDECIDED = (
    "This project has not chosen what counts as delivered. Its user decides: set "
    '"delivered_when" in .aio-agentic-sdlc/config.json to "merge" for work that '
    'is not published, or to "release" for work that is.'
)

_VERSION_TAG = re.compile(r"^(?:.*[-/@])?v?\d+\.\d+(?:\.\d+)?(?:[-+.].*)?$")
_PUBLISHES = re.compile(
    r"gh release create|action-gh-release|semantic-release|release-please|"
    r"goreleaser|npm publish|twine upload|gh-action-pypi-publish|cargo publish"
)


def delivered_when(config: dict[str, Any]) -> str | None:
    """Return the project's choice, or None when nobody has made it."""

    choice = config.get("delivered_when")
    if choice is not None and choice not in DELIVERED_WHEN:
        raise BacklogOperationError(
            f"config.json delivered_when must be one of {', '.join(DELIVERED_WHEN)}; "
            f"found {choice!r}."
        )
    return choice


def _git(project_path: str | Path, *args: str) -> str | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=project_path,
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None


def suggest_delivered_when(project_path: str | Path = ".") -> tuple[str, str]:
    """Suggest an answer to the setup question, and say what it is based on."""

    tags = (_git(project_path, "tag", "--list") or "").split()
    tag = next((t for t in reversed(tags) if _VERSION_TAG.match(t)), None)
    if tag is not None:
        return RELEASE, f"this project has version tags, such as {tag}"
    workflows = Path(project_path) / ".github" / "workflows"
    for path in sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else ():
        if _PUBLISHES.search(path.read_text(encoding="utf-8", errors="replace")):
            return RELEASE, f"{path.name} publishes releases"
    return MERGE, "nothing here publishes releases"


def deliveries_count_since(node: Any, ledger: EvidenceLedger) -> datetime | None:
    """Return the time after which a delivery is of the requirement as it stands.

    One recorded before the current approval, or before a criterion was
    reopened, delivered something else.
    """

    intent_id = str(UUID(node.id))
    since = [
        r.recorded_at
        for c in node.intent.acceptance_criteria
        for r in ledger.reopenings(intent_id, c.id)
    ]
    if node.intent.approval.approved_at is not None:
        since.append(node.intent.approval.approved_at)
    return max(since, default=None)


def current_deliveries(node: Any, ledger: EvidenceLedger) -> list[DeliveryRecord]:
    """Return the deliveries of the requirement as it stands now."""

    since = deliveries_count_since(node, ledger)
    return [
        d
        for d in ledger.deliveries
        if d.intent_id == str(UUID(node.id))
        and (since is None or d.recorded_at > since)
    ]


def _missing_from(project_path: str, commit: str, trace: dict[str, Any]) -> list[str]:
    """Return the requirement's mapped code that a commit lacks.

    Later edits are fine: an older commit may well have delivered the work. A
    commit without the implementing symbol cannot have. Evidence is left out,
    because a review may be written after the commit that it is about.
    """

    wanted: dict[str, set[str]] = {}
    for receipt in trace["implementation"]["receipts"]:
        names = wanted.setdefault(receipt["source_path"], set())
        if receipt["symbol_kind"] in ("function", "class"):
            names.add(receipt["symbol_name"].rsplit(".", 1)[-1])
    missing = []
    for path, names in sorted(wanted.items()):
        content = _git(project_path, "show", f"{commit}:./{path}")
        if content is None:
            missing.append(path)
            continue
        missing += [
            f"{name} in {path}"
            for name in sorted(names)
            if not re.search(rf"\b{re.escape(name)}\b", content)
        ]
    return missing


def evidence_missing_from(
    delivery: DeliveryRecord, project_path: str = "."
) -> list[str]:
    """Return the evidence files that the delivered commit lacks.

    That is worth saying but no reason to refuse: a review is often written
    after the commit that it is about.
    """

    from aio_agentic_sdlc.traceability import build_trace

    trace = build_trace(project_path, delivery.intent_id)
    files = {
        locator_source(support["locator"])
        for criterion in trace["acceptance"]
        for reference in criterion["references"]
        for support in reference.get("supporting", [])
    }
    return [
        path
        for path in sorted(files)
        if (Path(project_path) / path).is_file()
        and _git(project_path, "cat-file", "-e", f"{delivery.commit}:./{path}") is None
    ]


def _task_intent(item: Any) -> str | None:
    if not isinstance(item, dict):
        return None
    return item.get("canonical_intent_id") or (item.get("evidence") or {}).get(
        "canonical_guid"
    )


def accepted_requirements(project_path: str = ".") -> dict[str, list[str]]:
    """Return the requirements whose finished tasks a person accepted.

    Maps each intent id to its task names, without the ones that were refused. Acceptance is part of the local
    backlog, so this is only known where the work was accepted. In `bypass`
    mode finished work needs no person.
    """

    gated = approval_mode(project_path) == GATED
    tasks: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for name, item in (
        (core.load_backlog(project_path) or {}).get("nodes") or {}
    ).items():
        intent_id = _task_intent(item)
        if intent_id:
            tasks.setdefault(str(UUID(intent_id)), []).append((name, item))
    return {
        intent_id: [name for name, item in items if not item.get("refusal")]
        for intent_id, items in tasks.items()
        if all(item.get("status") == "Completed" for _, item in items)
        and (not gated or any(item.get("approval") for _, item in items))
    }


# aio-sdlc-mapping-approval: {"candidate_reality_id":"7705f5a8-039e-5009-b177-cdf5066b051c","identity_approval":{"approved_at":"2026-12-24T22:09:17.437069+00:00","approved_by":"Felix","candidate_reality_id":"7705f5a8-039e-5009-b177-cdf5066b051c","evidence_digest":"17fa108aaf18cd8b6ab84e6cd5af7ce46528cd428afacb76805a8f88eb40e8e0","intent_id":"e44f9c29-c6a2-59f2-815a-499969cccfae","rationale":"deliver records a delivery, refuses work that is not accepted. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/delivery.py","source_sha256":"cf86104a35d1d89aa58cee320b12ec8ad312d296bc8e93f9f02a9da015c08c15","symbol_kind":"function","symbol_name":"deliver","symbol_sha256":"94cc4b900a427a8e13b2622d30f505c93f9102ec0f94d843ea06cd5b872f84b1"},"intent_id":"e44f9c29-c6a2-59f2-815a-499969cccfae","maintenance_approval":{"approved_at":"2026-12-24T23:17:27.277064+00:00","approved_by":"Felix","evidence_digest":"791bb2c6fc244996829caa8e907d079d6d68d3ac4c0cecdf705bb2e2d1b7e3ef","rationale":"deliver now refuses a time before acceptance and a commit without the work; it still records a delivery. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"7945c33286cd6a2bc4b238655e9d05fd408245ca4892cab8b144c64f46bafab6"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/delivery.py","source_sha256":"c9046903ffda6a4ad2eef2145cfd119ea63cfdcbb001ad72ccb361b5ef51cf40","symbol_kind":"function","symbol_name":"deliver","symbol_sha256":"bc2cabb361671e9bfda2ae440e99b2ade6259a4052f93f6cf797d89922ea49f8"}
# aio-sdlc-node: e44f9c29-c6a2-59f2-815a-499969cccfae
def deliver(
    task: str,
    *,
    commit: str,
    recorded_by: str,
    recorded_at: datetime,
    pull_request: str | None = None,
    release: str | None = None,
    project_path: str = ".",
) -> tuple[DeliveryRecord, str]:
    """Record one delivery of accepted work; return it and the project's choice."""

    from aio_agentic_sdlc.traceability import build_trace

    choice = delivered_when(load_config(project_path))
    if choice is None:
        raise BacklogOperationError(UNDECIDED)
    items = (core.load_backlog(project_path) or {}).get("nodes") or {}
    if task not in items:
        raise BacklogOperationError(f"Item '{task}' not found.")
    intent_id = _task_intent(items[task])
    if not intent_id:
        raise BacklogOperationError(
            f"'{task}' was not cut from one requirement, so it has no delivery."
        )
    intent_id = str(UUID(intent_id))
    accepted = accepted_requirements(project_path).get(intent_id)
    trace = build_trace(project_path, intent_id)
    if accepted is None or not trace["done"]:
        raise BacklogOperationError(
            f"'{task}' is not accepted, so it can't be delivered. `aio-sdlc approve` "
            "lists what waits for a person; `dag-tool trace` says what is missing."
        )
    # An earlier time would be recorded and then never counted.
    since = trace["delivery"]["counts_since"]
    counts_since = datetime.fromisoformat(since) if since else None
    earliest = max(
        [counts_since] * (counts_since is not None)
        + [
            datetime.fromisoformat(items[name]["approval"]["approved_at"])
            for name in accepted
            if items[name].get("approval")
        ],
        default=None,
    )
    if earliest is not None and recorded_at <= earliest:
        raise BacklogOperationError(
            f"'{task}' was accepted at {earliest.isoformat()}, so a delivery can't be "
            f"recorded at {recorded_at.isoformat()}. Give a later --recorded-at, or "
            "leave it out to use the current time."
        )
    found = _git(
        project_path,
        "rev-parse",
        "--verify",
        "--end-of-options",
        f"{commit}^{{commit}}",
    )
    if found is None:
        raise BacklogOperationError(f"this repository has no commit {commit}")
    missing = _missing_from(project_path, found.strip(), trace)
    if missing:
        raise BacklogOperationError(
            f"commit {found.strip()[:12]} does not contain {', '.join(missing)}, "
            "which this requirement needs. Commit the work, then record the commit "
            "that carries it."
        )
    delivery = DeliveryRecord(
        intent_id=intent_id,
        commit=found.strip(),
        pull_request=pull_request,
        release=release,
        recorded_by=recorded_by,
        recorded_at=recorded_at,
    )
    record_delivery(
        Path(project_path) / EVIDENCE_LEDGER_FILE, delivery, counts_since=counts_since
    )
    return delivery, choice


def describe_delivery(delivery: dict[str, Any]) -> str:
    """Return one recorded delivery as a sentence."""

    text = f"Commit {delivery['commit'][:12]}"
    if delivery["pull_request"]:
        text += f", pull request {delivery['pull_request']}"
    if delivery["release"]:
        text += f", release {delivery['release']}"
    return (
        f"{text}. Recorded by {delivery['recorded_by']} on {delivery['recorded_at']}."
    )


def delivery_status(
    deliveries: list[dict[str, Any]], choice: str | None, *, accepted: bool
) -> str:
    """Return whether the requirement is delivered, in one or two sentences."""

    if not accepted:
        return "Not yet: only accepted work can be delivered."
    if choice is None:
        return f"Accepted, but not delivered yet. {UNDECIDED}"
    if any(d["release"] for d in deliveries) or (deliveries and choice == MERGE):
        return "Delivered."
    if deliveries:
        return (
            "Merged, but not delivered yet: in this project a release counts as "
            "delivery, and no release is recorded."
        )
    return "Accepted, but not delivered yet: no commit is recorded."
