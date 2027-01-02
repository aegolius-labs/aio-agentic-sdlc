"""The project as data for a user interface. Read-only.

`aio-sdlc view` prints one JSON document with every requirement, the state it is
in for a person, and what that person can do about it. A user interface shows it
and never has to read the DAGs, the evidence ledger or the backlog itself.

The document is a view: nothing in it is a source of truth, and changing
anything still goes through the commands it names. `doc/project-view.md`
describes the contract.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from aio_agentic_sdlc import __version__
from aio_agentic_sdlc.agent_runtime import missing_runtime
from aio_agentic_sdlc.built_code import BuiltCode, built_code_check
from aio_agentic_sdlc.built_work import unnamed_proof
from aio_agentic_sdlc.core import AWAITING_APPROVAL, load_backlog
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import EdgeType, NodeType
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    LEAVE,
    NEW_REQUIREMENT,
    EvidenceEvaluator,
    EvidenceLedger,
    load_evidence_ledger,
)
from aio_agentic_sdlc.intent_ir import AmbiguityStatus, ApprovalState, ProvenanceType
from aio_agentic_sdlc.intent_store import requested_changes
from aio_agentic_sdlc.orchestrator_loop import (
    AWAITING_EVIDENCE,
    is_diff_task,
    triage_subject_key,
)
from aio_agentic_sdlc.outside_findings import (
    WAITING_FINDINGS_DIR,
    finding_file,
    open_answers,
)
from aio_agentic_sdlc.plain_wording import (
    NOTICE_UNREADABLE,
    PlainWording,
    load_wording,
)
from aio_agentic_sdlc.project_status import _state, _triage, _triaged_name
from aio_agentic_sdlc.qa_step import describe_qa
from aio_agentic_sdlc.reality_dag_generator import unread_languages, unread_notice
from aio_agentic_sdlc.reconciliation import ReconciliationEngine
from aio_agentic_sdlc.seen_requirement import late_answers, seen_code
from aio_agentic_sdlc.variance import VARIANCE_BLOCKER
from aio_agentic_sdlc.workspace import (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    WORKSPACE_DIR,
)

CONTRACT = "sdlc-project-view"
CONTRACT_VERSION = 1

QUESTION = "question"
TO_APPROVE = "to_approve"
REVISING = "revising"
TO_DECIDE = "to_decide"
NOT_COMPARED = "not_compared"
QUEUED = "queued"
BUILDING = "building"
ON_HOLD = "on_hold"
TO_ACCEPT = "to_accept"
WORKING = "working"
SET_ASIDE = "set_aside"
REJECTED = "rejected"
STATES = (
    QUESTION,
    TO_APPROVE,
    REVISING,
    TO_DECIDE,
    NOT_COMPARED,
    QUEUED,
    BUILDING,
    ON_HOLD,
    TO_ACCEPT,
    WORKING,
    SET_ASIDE,
    REJECTED,
)
# The states that wait for a person, with the question to put to them.
ASKS = {
    QUESTION: "Can you answer this before it is planned?",
    TO_APPROVE: "Is this what you want?",
    TO_DECIDE: "Is this already in the code?",
    ON_HOLD: "This is on hold. How should it go on?",
    TO_ACCEPT: "This is built and checked. Do you accept it?",
}
ASK_EVIDENCE = "The agent has finished. Does the code do what you asked?"
ASK_CONFIRM = (
    "The agent has finished. Should its tests be run and recorded as proof? You decide "
    "after that whether you accept the work."
)
ASK_VARIANCE = "The agent could not build this as written. What should change?"
ASK_FINDING = "Testing found this, and no requirement covers it. Should it be fixed?"

_TRIAGED = {
    "identity_review_required": TO_DECIDE,
    "needs_classification": TO_DECIDE,
    "framework_tooling_drift": SET_ASIDE,
    "obsolete_or_unapproved_intent": SET_ASIDE,
}
# What triage found, in words for a person. A decision has its own rationale.
MAX_CODE_NAMES = 5
NOTE_ONE_YES = (
    "Nothing in the code looks like this. One yes approves it and confirms that it "
    "isn't built yet."
)
NOTE_CHANGED = "This was decided before, but something has changed since."
_NOTES = {
    "identity_review_required": "Code with a matching name exists.",
    "needs_classification": "No matching code was found.",
    "acceptance_evidence_required": "It is in the code. Not every check has its "
    "evidence yet.",
}
_STATEMENTS = (ProvenanceType.HUMAN_STATEMENT, ProvenanceType.CONVERSATION)
_PLACEHOLDER = re.compile(r"^\{(\w+)\}$")


def _action(name: str, *command: str) -> dict[str, Any]:
    """Return an action. `{name}` in its command is a value a person supplies."""

    needs = [match[1] for part in command if (match := _PLACEHOLDER.match(part))]
    return {"id": name, "command": list(command), "needs": needs}


def _task_state(task: dict[str, Any]) -> tuple[str, str | None] | None:
    """Return the state an unfinished task gives its requirement, with the reason."""

    blockers = task.get("blockers") or []
    if AWAITING_APPROVAL in blockers:
        return TO_ACCEPT, None
    if VARIANCE_BLOCKER in blockers:
        return ON_HOLD, (task.get("variance") or {}).get("report")
    if blockers:
        return ON_HOLD, " ".join(blockers)
    if task.get("status") == "In Progress":
        return BUILDING, None
    return None


def _triage_state(item: dict[str, Any]) -> tuple[str, str | None]:
    state = _TRIAGED.get(item["classification"], QUEUED)
    decided = item["decision_source"] == "explicit"
    if decided or item["subject"]["kind"] != "intent":
        return state, item["reason"]
    if "stale_decision" in item:
        return state, NOTE_CHANGED
    return state, _NOTES.get(item["classification"])


def _built_note(built: BuiltCode) -> str | None:
    """Say what the code shows, before a person approves or decides."""

    if built.names:
        shown = ", ".join(built.names[:MAX_CODE_NAMES])
        return f"Code that may already do this exists: {shown}."
    if built.unknown:
        return f"The code can't show whether this is built: {built.unknown}."
    return None


def _requirement_state(
    node: Any, task: dict[str, Any], item: dict[str, Any] | None, compared: bool
) -> tuple[str, str | None]:
    """Return the one state of a requirement. The first that fits wins."""

    approval = _state(node)
    if approval == ApprovalState.REJECTED.value:
        return REJECTED, node.intent.approval.rationale
    if changes := requested_changes(node.intent):
        return REVISING, " ".join(changes)
    if approval != ApprovalState.APPROVED.value:
        return (QUESTION if _open_questions(node) else TO_APPROVE), None
    if held := _task_state(task):
        return held
    if not compared:
        return NOT_COMPARED, None
    if item is not None:
        return _triage_state(item)
    return WORKING, None


def _open_questions(node: Any) -> list[str]:
    if node.intent is None:
        return []
    return [
        a.question for a in node.intent.ambiguities if a.status == AmbiguityStatus.OPEN
    ]


def _ask(state: str, blockers: list[str]) -> str | None:
    if state == ON_HOLD and VARIANCE_BLOCKER in blockers:
        return ASK_VARIANCE
    if state == ON_HOLD and AWAITING_EVIDENCE in blockers:
        return ASK_EVIDENCE
    return ASKS.get(state)


def _unblock(name: str, blockers: list[str]) -> list[dict[str, Any]]:
    """Offer to lift each hold that a person may lift without anything else."""

    return [
        _action("unblock", "aio-sdlc", "unblock", name, blocker)
        for blocker in blockers
        if blocker not in (AWAITING_EVIDENCE, AWAITING_APPROVAL, VARIANCE_BLOCKER)
    ]


def _actions(
    node: Any, state: str, name: str | None, blockers: list[str], unbuilt: bool
) -> list[dict[str, Any]]:
    """Return what a person can do about a requirement in this state."""

    intent_id = str(UUID(node.id))
    file = ("--file", INTENTION_DAG_FILE, "--node-id", intent_id)
    revision = node.intent.revision_history[-1].revision if node.intent else None
    expected = ("--expected-revision", str(revision))
    this = ("--project-path", ".", "--intent-id", intent_id)
    change = _action(
        "request_change",
        *("dag-tool", "intent", "request-change", *file, *expected),
        *("--change", "{change}", "--requested-by", "{person}"),
    )
    answers = [
        _action(
            "answer",
            *("dag-tool", "intent", "answer", *file, *expected),
            *("--question", question),
            *("--answer", "{answer}", "--answered-by", "{person}"),
        )
        for question in _open_questions(node)
    ]
    revise = _action(
        "revise",
        *("dag-tool", "intent", "set", *file, *expected),
        *("--payload-file", "{payload_file}"),
    )
    mapping = [
        _action("review_mapping", "dag-tool", "mapping", "review", *this),
        _action(
            "approve_mapping",
            *("dag-tool", "mapping", "approve", *this),
            *("--candidate-reality-id", "{candidate}"),
            *("--evidence-digest", "{digest}"),
            *("--approved-by", "{person}", "--rationale", "{reason}"),
        ),
    ]
    if state in (QUESTION, TO_APPROVE) and node.intent is not None:
        decisions = [
            _action(
                action,
                *("dag-tool", "intent", "decide", *file, *expected),
                *("--state", decision, "--decided-by", "{person}"),
                *("--rationale", "{reason}"),
                *(("--seen", seen_code(node)) if decision == "approved" else ()),
            )
            for action, decision in (("approve", "approved"), ("reject", "rejected"))
        ]
        if state == QUESTION:
            return [*answers, change, decisions[1]]
        if unbuilt:
            command = [*decisions[0]["command"], "--not-built"]
            decisions.insert(0, _action("approve_and_queue", *command))
        return [*decisions, change]
    if state == REVISING:
        return [_action("revise_requested", "aio-sdlc", "revise"), change]
    if state == TO_DECIDE:
        missing = _action(
            "decide_missing",
            *("dag-tool", "triage-decide", "--intention", INTENTION_DAG_FILE),
            *("--reality", REALITY_DAG_FILE, "--subject-key", f"intent:{intent_id}"),
            *("--classification", "missing_implementation"),
            *("--rationale", "{reason}", "--evidence", "{evidence}"),
            *("--decided-by", "{person}"),
        )
        return [*mapping, missing, change]
    if state == QUEUED:
        return [_action("build", "aio-sdlc", "apply"), change]
    if state == WORKING and node.intent is not None:
        return [
            _action(
                "report_problem",
                *("aio-sdlc", "reopen", intent_id, "--criterion", "{check}"),
                *("--reported-by", "{person}", "--reason", "{reason}"),
            ),
            change,
        ]
    if state == TO_ACCEPT:
        return [
            _action(
                "accept",
                *("aio-sdlc", "approve", name),
                *("--approved-by", "{person}", "--rationale", "{reason}"),
            ),
            _action(
                "send_back",
                *("aio-sdlc", "refuse", name, "--criterion", "{check}"),
                *("--refused-by", "{person}", "--reason", "{reason}"),
            ),
        ]
    if state == ON_HOLD:
        actions = [change, revise] if VARIANCE_BLOCKER in blockers else []
        if AWAITING_EVIDENCE in blockers:
            actions += mapping
        return actions + _unblock(name, blockers)
    return []


def _checks(
    node: Any, evidence: EvidenceEvaluator, confirmed: bool
) -> list[dict[str, Any]]:
    criteria = node.intent.acceptance_criteria
    graded = evidence.evaluate(node, mapped=confirmed, max_criteria=len(criteria))
    satisfied = {c["id"]: c["satisfied"] for c in graded["criteria"]}
    return [
        {"id": c.id, "statement": c.statement, "satisfied": satisfied[c.id]}
        for c in criteria
    ]


def _reported(
    intent_id: str, checks: list[dict[str, Any]], ledger: EvidenceLedger
) -> list[dict[str, Any]]:
    """Return the problems that reopened a check and that nothing has closed yet."""

    reported = []
    for check in checks:
        problems = ledger.reopenings(intent_id, check["id"])
        if check["satisfied"] or not problems:
            continue
        latest = max(p.recorded_at for p in problems)
        # A problem that new evidence closed before the latest one isn't open.
        closed = [
            r.recorded_at
            for r in ledger.records
            if (r.intent_id, r.criterion_id) == (intent_id, check["id"])
            and r.recorded_at < latest
        ]
        for problem in sorted(problems, key=lambda p: p.recorded_at):
            if closed and problem.recorded_at <= max(closed):
                continue
            person = getattr(problem, "refused_by", None)
            reported.append(
                {
                    "check": check["id"],
                    "problem": problem.title,
                    "from": "person" if person else "testing",
                    "by": person,
                    "at": problem.recorded_at.astimezone(timezone.utc).isoformat(),
                }
            )
    return reported


def _built(
    node: Any, task: dict[str, Any], evidence: EvidenceEvaluator, mapped: bool
) -> dict[str, Any] | None:
    """Return what the agent named and what QA said, for work that has returned."""

    if node.intent is None or not (task.get("built") or task.get("qa")):
        return None
    if not task.get("blockers"):
        return None
    report = task.get("built") or {"code": None, "tests": {}}
    lacking = unnamed_proof(node, task.get("built"), evidence, mapped)
    return {
        "code": report["code"],
        "tests": [
            {"check": criterion.id, "test": report["tests"][reference]}
            for criterion in node.intent.acceptance_criteria
            for reference in criterion.required_evidence
            if reference in report["tests"]
        ],
        "missing": lacking,
        "said": task.get("builder_said"),
        "qa": describe_qa(task["qa"]) if task.get("qa") else None,
    }


def _requirement(
    node: Any,
    name: str | None,
    task: dict[str, Any],
    item: dict[str, Any] | None,
    evidence: EvidenceEvaluator,
    confirmed: set[str] | None,
    built: BuiltCode | None,
) -> dict[str, Any]:
    intent_id = str(UUID(node.id))
    state, note = _requirement_state(node, task, item, confirmed is not None)
    if built is not None:
        if state == TO_APPROVE:
            note = NOTE_ONE_YES if built.absent else _built_note(built)
        elif state == TO_DECIDE and item["classification"] == "needs_classification":
            if note == _NOTES["needs_classification"]:
                note = _built_note(built) or note
    blockers = task.get("blockers") or []
    view = {
        "id": intent_id,
        "name": node.name,
        "description": node.description,
        "type": node.type.value,
        "state": state,
        "needs_you": state in ASKS,
        "ask": _ask(state, blockers),
        "note": note,
        "revision": None,
        "said": [],
        "questions": _open_questions(node),
        "answered": [],
        "late_answers": [],
        "assumptions": [],
        "checks": [],
        "reported": [],
        "built": None,
        "approval": {"state": _state(node), "by": None, "at": None},
        "actions": _actions(
            node, state, name, blockers, built is not None and built.absent
        ),
    }
    if node.intent is not None:
        approval = node.intent.approval
        view |= {
            "revision": node.intent.revision_history[-1].revision,
            "said": [
                p.statement
                for p in node.intent.provenance
                if p.source_type in _STATEMENTS
            ],
            "answered": [
                {"question": a.question, "answer": a.resolution}
                for a in node.intent.ambiguities
                if a.resolution
            ],
            "late_answers": late_answers(node) if state == TO_APPROVE else [],
            "assumptions": list(node.intent.assumptions),
            "checks": _checks(node, evidence, intent_id in (confirmed or ())),
        }
        view["reported"] = _reported(intent_id, view["checks"], evidence.ledger)
        view["built"] = _built(node, task, evidence, intent_id in (confirmed or ()))
        if AWAITING_EVIDENCE in blockers and state == ON_HOLD and view["built"]:
            # Lifting this hold puts the work up next, for another round of building.
            view["actions"].append(
                _action("build_again", "aio-sdlc", "unblock", name, AWAITING_EVIDENCE)
            )
            if not view["built"]["missing"]:
                view["ask"] = ASK_CONFIRM
                view["actions"].insert(
                    0,
                    _action(
                        "confirm_built",
                        *("aio-sdlc", "confirm", intent_id),
                        *("--confirmed-by", "{person}", "--reason", "{reason}"),
                    ),
                )
        view["approval"]["by"] = approval.approved_by
        if approval.approved_at:
            view["approval"]["at"] = approval.approved_at.isoformat()
    return view


def _add_wording(view: dict[str, Any], wording: PlainWording) -> None:
    """Add the plain wording of each text a person reads, or None without one."""

    def plain(text: str | None) -> str | None:
        return wording.of(view["id"], text)

    view["plain"] = {
        "title": plain(view["name"]),
        "summary": plain(view["description"]),
        "note": plain(view["note"]),
        "questions": [plain(question) for question in view["questions"]],
    }
    for check in view["checks"]:
        check["plain"] = plain(check["statement"])


def _other_work(
    tasks: dict[str, dict[str, Any]], items: dict[str, dict[str, Any]], known: set[str]
) -> list[dict[str, Any]]:
    """Return the unfinished work that belongs to no single requirement."""

    def entry(name, state, note, blockers=(), task=None):
        return {
            "name": name,
            "state": state,
            "needs_you": state in ASKS,
            "ask": _ask(state, blockers),
            "note": note,
            "actions": _unblock(task, blockers) if state == ON_HOLD else [],
        }

    work = []
    seen = set()
    for name, task in tasks.items():
        key = triage_subject_key(task) if is_diff_task(task) else None
        if key in known:
            continue
        item = items.get(key) if key else None
        state = _task_state(task) or (_triage_state(item) if item else (QUEUED, None))
        shown = _triaged_name(item) if item else name
        work.append(entry(shown, *state, task.get("blockers") or [], name))
        seen.add(key)
    for key, item in items.items():
        if key not in known and key not in seen:
            work.append(entry(_triaged_name(item), *_triage_state(item)))
    return work


def _finding_actions(
    root: Path, path: Path, intention: DAGManager | None
) -> list[dict[str, Any]]:
    """Return the answers a person can give to one waiting finding."""

    found = open_answers(root, path, intention) if intention else None
    if found is None:
        return []
    finding, answers = found
    file = finding_file(f"{WAITING_FINDINGS_DIR}/{path.name}")
    names = {NEW_REQUIREMENT: "request_fix", LEAVE: "leave"}
    return [
        _action(
            names[answer],
            *("dag-tool", "qa", "record", "--project-path", ".", "--findings", file),
            *("--session-id", finding["session_id"]),
            *("--finding-id", finding["finding_id"], "--disposition", answer),
            *("--reason", "{reason}", "--recorded-by", CONTRACT),
            *("--approved-by", "{person}"),
        )
        for answer in answers
    ]


def _findings(root: Path, intention: DAGManager | None) -> list[dict[str, Any]]:
    """Return the QA findings that wait in the inbox for a person's answer."""

    findings = []
    for path in sorted((root / WAITING_FINDINGS_DIR).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        severity = re.search(r"^- Severity: (.+)$", text, re.M)
        source = re.search(r"^- Finding: `(.+)`$", text, re.M)
        findings.append(
            {
                "id": source[1] if source else path.stem,
                "title": text.partition("\n")[0].lstrip("# ").strip(),
                "severity": severity[1] if severity else None,
                "ask": ASK_FINDING,
                "document": f"{WAITING_FINDINGS_DIR}/{path.name}",
                "actions": _finding_actions(root, path, intention),
            }
        )
    return findings


def _project_name(root: Path, *dags: DAGManager | None) -> str:
    """Return the name of the system in either DAG, or else the folder's name."""

    for dag in dags:
        for node in dag.nodes.values() if dag else ():
            if node.type == NodeType.SYSTEM:
                return node.name
    return root.resolve().name


def _compare(system: str) -> dict[str, Any]:
    return _action(
        "compare",
        *("dag-tool", "generate-reality", "--dir", "."),
        *("--system", system, "--output", REALITY_DAG_FILE),
    )


def _changed_at(
    node: Any, ledger: EvidenceLedger, accepted: dict[str, str]
) -> str | None:
    """Return when the requirement, its evidence or its delivery last changed."""

    if node.intent is None:
        return None
    intent_id = str(UUID(node.id))
    times = [node.intent.revision_history[-1].recorded_at]
    if node.intent.approval.approved_at:
        times.append(node.intent.approval.approved_at)
    if intent_id in accepted:
        times.append(datetime.fromisoformat(accepted[intent_id]))
    for records in (ledger.records, ledger.refusals, ledger.deliveries):
        times += [r.recorded_at for r in records if r.intent_id == intent_id]
    return max(times).astimezone(timezone.utc).isoformat()


def _requirements(
    root: Path,
    intention: DAGManager,
    reality: DAGManager | None,
    items: dict[str, dict[str, Any]],
    tasks: dict[str, dict[str, Any]],
    accepted: dict[str, str],
    system: str,
    wording: PlainWording,
) -> list[dict[str, Any]]:
    evidence = EvidenceEvaluator(
        load_evidence_ledger(root / EVIDENCE_LEDGER_FILE), project_root=root
    )
    confirmed = None
    if reality:
        confirmed = {
            str(UUID(record["intent"]["id"]))
            for record in ReconciliationEngine(intention, reality).iter_intent_records()
            if record["classification"] == "confirmed"
        }
    by_subject = {
        triage_subject_key(task): (name, task)
        for name, task in tasks.items()
        if is_diff_task(task)
    }
    depends_on = defaultdict(list)
    for edge in intention.edges:
        if edge.type == EdgeType.DEPENDS_ON:
            depends_on[str(UUID(edge.source))].append(str(UUID(edge.target)))
    unread = unread_languages(root)
    requirements = []
    for node in intention.nodes.values():
        key = f"intent:{UUID(node.id)}"
        undecided = _state(node) not in ("rejected", "approved") or key in items
        view = _requirement(
            node,
            *by_subject.get(key, (None, {})),
            items.get(key),
            evidence,
            confirmed,
            (
                built_code_check(node, intention, reality, unread)
                if reality and undecided
                else None
            ),
        )
        view["depends_on"] = sorted(depends_on[view["id"]])
        view["changed_at"] = _changed_at(node, evidence.ledger, accepted)
        _add_wording(view, wording)
        if view["state"] == NOT_COMPARED:
            view["actions"] = [_compare(system)]
        requirements.append(view)
    return requirements


def _digest(view: dict[str, Any]) -> str:
    text = json.dumps(view, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# aio-sdlc-mapping-approval: {"candidate_reality_id":"a33608ee-433c-56c7-a1b1-625a4a82ea92","identity_approval":{"approved_at":"2026-12-30T14:24:59.794974+00:00","approved_by":"Felix","candidate_reality_id":"a33608ee-433c-56c7-a1b1-625a4a82ea92","evidence_digest":"65b597ce05c4dad61e7e93cdfd0b6fa6c9bc29b7ff0926f5582d39ba0c1ca753","intent_id":"18e6b105-b69a-5ca7-a632-7fcd13e73461","rationale":"project_view builds the whole document; the rest of its module works out its parts. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/project_view.py","source_sha256":"6472ebd179826b848fb0f19a990598d5cb47ddac7a9a3be19fc49f5bc82aa3a3","symbol_kind":"function","symbol_name":"project_view","symbol_sha256":"130eb2cc84876d99805ff4e7530b969cc70df12cc3caae1fed3854b9213b860d"},"intent_id":"18e6b105-b69a-5ca7-a632-7fcd13e73461","maintenance_approval":{"approved_at":"2026-12-31T04:21:57.020463+00:00","approved_by":"Felix","evidence_digest":"cb9d0fa54f01fcd34d0162c15496f528b56013a898d95e3fdbd790f539176ad1","rationale":"The view also offers another round for a build that a person does not take. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"2ae68c139406d0c058d9976ea9cf0a8cf71c4549f71af9400eef1bdbe8dcdf5e"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/project_view.py","source_sha256":"c653ec1106d840c12439002e435a28b6793ada0cdf052177881dae1f503bb341","symbol_kind":"function","symbol_name":"project_view","symbol_sha256":"bfc24a003361d49526bf4197cc84b55518e267e708417307584571e89858d39b"}
# aio-sdlc-node: 18e6b105-b69a-5ca7-a632-7fcd13e73461
def project_view(project_path: str | Path = ".") -> dict[str, Any]:
    """Return everything a user interface shows about one project."""

    root = Path(project_path)
    set_up = (root / WORKSPACE_DIR).is_dir()
    intention, reality = (
        DAGManager.load(str(root / file)) if (root / file).is_file() else None
        for file in (INTENTION_DAG_FILE, REALITY_DAG_FILE)
    )
    items: dict[str, dict[str, Any]] = {}
    tasks: dict[str, dict[str, Any]] = {}
    accepted: dict[str, str] = {}
    notices: list[str] = []
    name = _project_name(root, intention, reality)
    wording = load_wording(root)
    if wording.unreadable:
        notices.append(NOTICE_UNREADABLE)
    if intention and reality:
        items = {
            i["audit"]["subject_key"]: i for i in _triage(root, intention, reality)
        }
    if set_up:
        for task_name, task in (load_backlog(str(root)).get("nodes") or {}).items():
            if task.get("status") != "Completed":
                tasks[task_name] = task
            elif "approval" in task and (key := triage_subject_key(task)):
                accepted[key.partition(":")[2]] = task["approval"]["approved_at"]
        found = (missing_runtime(str(root)), unread_notice(root, to_person=True))
        notices += [notice for notice in found if notice]
    requirements = (
        _requirements(root, intention, reality, items, tasks, accepted, name, wording)
        if intention
        else []
    )
    other_work = _other_work(tasks, items, {f"intent:{r['id']}" for r in requirements})
    findings = _findings(root, intention)
    counts = Counter(r["state"] for r in requirements)
    waiting = sum(entry["needs_you"] for entry in (*requirements, *other_work))
    view = {
        "contract": CONTRACT,
        "contract_version": CONTRACT_VERSION,
        "generator": f"aio-agentic-sdlc/{__version__}",
        "project": {"name": name, "set_up": set_up},
        "summary": {
            "needs_you": waiting + len(findings),
            "working": counts[WORKING],
            "building": counts[BUILDING],
            "states": {state: counts[state] for state in STATES},
        },
        "requirements": requirements,
        "other_work": other_work,
        "findings": findings,
        "notices": notices,
    }
    code_read_at = None
    if reality:
        modified = (root / REALITY_DAG_FILE).stat().st_mtime
        code_read_at = datetime.fromtimestamp(modified, timezone.utc).isoformat()
    return {
        **view,
        "digest": _digest(view),
        "code_read_at": code_read_at,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
