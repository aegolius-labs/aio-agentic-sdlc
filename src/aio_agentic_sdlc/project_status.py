"""Where a project stands and what comes next, for a person. Read-only.

`aio-sdlc status` without arguments answers the two questions a person has on
returning to a project: what is waiting for me, and what can the agent do? It
reads the DAGs, the evidence ledger, the triage decisions and the backlog, and
never writes any of them.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from aio_agentic_sdlc.agent_runtime import missing_runtime
from aio_agentic_sdlc.core import AWAITING_APPROVAL, load_backlog
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.drift_triage import DriftTriageEngine, read_decisions
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    EvidenceEvaluator,
    load_evidence_ledger,
)
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.intent_store import requested_changes
from aio_agentic_sdlc.reality_dag_generator import unread_notice
from aio_agentic_sdlc.workspace import (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    WORKSPACE_DIR,
)

GENERATE_REALITY = (
    f"dag-tool generate-reality --dir . --system <name> --output {REALITY_DAG_FILE}"
)
TRIAGE = (
    f"dag-tool triage --intention {INTENTION_DAG_FILE} --reality {REALITY_DAG_FILE}"
)
MAX_NAMES = 5


def _state(node: Any) -> str:
    if node.intent is None:
        return ApprovalState.DRAFT.value
    return node.intent.approval.state.value


def _step(text: str, names: list[str], command: str | None = None) -> dict[str, Any]:
    return {"text": text, "names": names, "command": command}


def _triage(
    root: Path, intention: DAGManager, reality: DAGManager | None = None
) -> list[dict[str, Any]]:
    decisions, _ = read_decisions(None, root / WORKSPACE_DIR)
    evidence = EvidenceEvaluator(
        load_evidence_ledger(root / EVIDENCE_LEDGER_FILE), project_root=root
    )
    reality = reality or DAGManager.load(str(root / REALITY_DAG_FILE))
    engine = DriftTriageEngine(intention, reality, evidence=evidence)
    total = max(1, len(intention.nodes) + len(intention.edges))
    return engine.analyze(decisions=decisions, max_items=total)["items"]


def _triaged_name(item: dict[str, Any]) -> str:
    subject = item["subject"]
    if subject["kind"] == "intent":
        return subject["name"]
    return f"{subject['source']['name']} to {subject['target']['name']}"


def _work_steps(items: list[dict[str, Any]], held: set[str]) -> list[dict[str, Any]]:
    """Return the steps that triage leaves open, without the tasks on hold."""

    def names(wanted) -> list[str]:
        return [
            _triaged_name(item)
            for item in items
            if item["audit"]["subject_key"] not in held and wanted(item)
        ]

    steps = []
    if found := names(lambda i: i["classification"] == "identity_review_required"):
        steps.append(
            _step(
                "Code that may already implement these exists. Decide whether it does",
                found,
                "dag-tool mapping review --project-path . --intent-id <guid>",
            )
        )
    if found := names(lambda i: i["classification"] == "needs_classification"):
        steps.append(
            _step(
                "Decide whether these are really missing from the code", found, TRIAGE
            )
        )
    if found := names(lambda i: i["implementation_authorized"]):
        steps.append(_step("An agent can work on these now", found, "aio-sdlc apply"))
    return steps


def confirm_command(item: dict[str, Any], intent_id: str) -> str | None:
    """Return the command that proves a build, if its agent named code and tests."""

    built = item.get("built") or {}
    if not (built.get("code") and built.get("tests")):
        return None
    return f'aio-sdlc confirm {intent_id} --confirmed-by "<name>" --reason "<why>"'


def _held_step(name: str, item: dict[str, Any]) -> dict[str, Any]:
    from aio_agentic_sdlc.orchestrator_loop import AWAITING_EVIDENCE, triage_subject_key

    kind, _, intent_id = (triage_subject_key(item) or "").partition(":")
    command = None
    if kind == "intent" and AWAITING_EVIDENCE in item["blockers"]:
        command = confirm_command(item, intent_id)
        if command:
            said = "was built. Try it, then confirm it or ask for a change"
            return _step(f"{name} {said}", [], command)
    if kind == "intent":
        command = (
            f"dag-tool mapping review --project-path . --intent-id {intent_id}"
            if AWAITING_EVIDENCE in item["blockers"]
            else f"dag-tool trace --intent-id {intent_id}"
        )
    reasons = " ".join(item["blockers"]).rstrip(".")
    return _step(f"{name} is on hold. {reasons}", [], command)


# aio-sdlc-mapping-approval: {"candidate_reality_id":"8b1f6295-a449-57c1-8ac3-2c85cee92773","identity_approval":{"approved_at":"2026-12-29T06:03:45.771061+00:00","approved_by":"Felix","candidate_reality_id":"8b1f6295-a449-57c1-8ac3-2c85cee92773","evidence_digest":"30bc6a58b67c7f5eb0b636afe2231e68e3b04fccdc9637e5318b08e1fdb2f249","intent_id":"7f166a7d-a34b-5c03-b6e6-30eeb6b5d424","rationale":"project_status works out where the project stands and the open steps; the rest of its module renders them. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/project_status.py","source_sha256":"436342f19bbd356f0e84733f622ad2452f2c3bfbdf3d1da976396ddfdbfe01ee","symbol_kind":"function","symbol_name":"project_status","symbol_sha256":"f37a874ae13aa1e81ce7cba40deaa2414c59525319c9ae84502c9d3d72c32a54"},"intent_id":"7f166a7d-a34b-5c03-b6e6-30eeb6b5d424","maintenance_approval":{"approved_at":"2026-12-31T01:55:47.678990+00:00","approved_by":"Felix","evidence_digest":"5566620b773422f2ec37904bf9683ea02c20b0c2b0f745b215017b709e5895cd","rationale":"The symbol keeps its responsibility; it now names aio-sdlc revise for the changes a person asked for. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"6160f37e20a6e9bcad7cab5e967ce180755547b489fba9ba48ccb26bcc557fe6"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/project_status.py","source_sha256":"4c64d89714c2de8be06d5df7b05d94419f07efa27ea1b637e3575021b7e2bfbd","symbol_kind":"function","symbol_name":"project_status","symbol_sha256":"46ed967213fc3073a5a95fba52cb51897289d5aedcb7eb2202bd0d60bc157c0d"}
# aio-sdlc-node: 7f166a7d-a34b-5c03-b6e6-30eeb6b5d424
def project_status(project_path: str | Path = ".") -> dict[str, Any]:
    """Return the project's requirements by state and the open steps, in order."""

    from aio_agentic_sdlc.orchestrator_loop import is_diff_task, triage_subject_key

    root = Path(project_path)
    report: dict[str, Any] = {
        "set_up": (root / WORKSPACE_DIR).is_dir(),
        "requirements": {},
        "open": None,
        "set_aside": 0,
        "notices": [],
        "next": [],
    }
    steps = report["next"]
    if not report["set_up"]:
        steps.append(
            _step("Set the project up", [], "aio-sdlc setup --host <your agent>")
        )
        return report
    if missing := missing_runtime(str(root)):
        report["notices"].append(missing)
    if unread := unread_notice(root):
        report["notices"].append(unread)

    intention_file = root / INTENTION_DAG_FILE
    intention = (
        DAGManager.load(str(intention_file)) if intention_file.exists() else None
    )
    if intention is None or not intention.nodes:
        steps.append(
            _step(
                "Say what you want: tell your agent, or write it as Intent IR",
                [],
                "dag-tool intent create-node --help",
            )
        )
        return report

    states = {node.name: _state(node) for node in intention.nodes.values()}
    report["requirements"] = dict(
        sorted(Counter(_state(n) for n in intention.nodes.values()).items())
    )
    asked = [n.name for n in intention.nodes.values() if requested_changes(n.intent)]
    if asked:
        steps.append(
            _step(
                "An agent must rewrite these the way a person asked",
                asked,
                "aio-sdlc revise",
            )
        )
    if waiting := [
        name
        for name, state in states.items()
        if state in (ApprovalState.DRAFT.value, ApprovalState.REVIEW_REQUIRED.value)
        and name not in asked
    ]:
        steps.append(
            _step(
                "Read these requirements and approve or reject them",
                waiting,
                f"dag-tool intent-summary --file {INTENTION_DAG_FILE}",
            )
        )
    if ApprovalState.APPROVED.value not in states.values():
        return report
    if not (root / REALITY_DAG_FILE).exists():
        steps.append(
            _step("Compare the code with the requirements", [], GENERATE_REALITY)
        )
        return report

    tasks = {
        name: item
        for name, item in (load_backlog(str(root)).get("nodes") or {}).items()
        if item.get("status") != "Completed"
    }
    if finished := [
        name
        for name, item in tasks.items()
        if AWAITING_APPROVAL in item.get("blockers", [])
    ]:
        steps.append(
            _step(
                "Accept this finished work or send it back",
                finished,
                "aio-sdlc approve",
            )
        )
    held = {}
    for name, item in tasks.items():
        if name not in finished and item.get("blockers"):
            held[name] = item
            steps.append(_held_step(name, item))
    items = _triage(root, intention)
    classes = Counter(item["classification"] for item in items)
    report["set_aside"] = classes.pop("framework_tooling_drift", 0)
    classes.pop("obsolete_or_unapproved_intent", None)
    report["open"] = classes.total()
    steps += _work_steps(
        items,
        {triage_subject_key(item) for item in held.values() if is_diff_task(item)},
    )
    return report


def render_project_status(report: dict[str, Any]) -> str:
    """Render the report for a person."""

    lines = []
    if not report["set_up"]:
        lines.append("This project is not set up for the framework.")
    elif not report["requirements"]:
        lines.append("This project has no requirement yet.")
    else:
        listed = ", ".join(
            f"{count} {state.replace('_', ' ')}"
            for state, count in report["requirements"].items()
        )
        lines.append(f"Requirements: {listed}.")
        if report["open"] is not None:
            lines.append(f"Not finished: {report['open']}.")
        if report["set_aside"]:
            lines.append(
                f"Set aside: {report['set_aside']}, because the framework can't "
                "observe them yet (tooling drift)."
            )
    for notice in report["notices"]:
        lines += ["", f"Note: {notice}"]
    lines.append("")
    if not report["next"]:
        lines.append("Nothing is waiting: the code meets every approved requirement.")
        return "\n".join(lines)
    lines.append("Next:")
    for number, step in enumerate(report["next"], start=1):
        lines.append(f"{number}. {step['text']}" + (":" if step["names"] else "."))
        lines += [f"   - {name}" for name in step["names"][:MAX_NAMES]]
        if len(step["names"]) > MAX_NAMES:
            lines.append(f"   - and {len(step['names']) - MAX_NAMES} more")
        if step["command"]:
            lines.append(f"   {step['command']}")
    return "\n".join(lines)
