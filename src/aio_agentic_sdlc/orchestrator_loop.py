import asyncio
import hashlib
import os
import subprocess
from dataclasses import replace
from uuid import UUID

from aio_agentic_sdlc import core, qa_step
from aio_agentic_sdlc.agent_runtime import run_agent
from aio_agentic_sdlc.approval_gate import GATED, approval_mode, hold_for_approval
from aio_agentic_sdlc.built_work import (
    builder_words,
    built_report,
    built_rule,
    merged_report,
    record_failure,
    unnamed_in,
)
from aio_agentic_sdlc.core import AWAITING_APPROVAL
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.diffing_engine import (
    DIFF_EDGE,
    TO_BUILD,
    TO_INVESTIGATE,
    DiffingEngine,
    DiffPolicy,
)
from aio_agentic_sdlc.drift_triage import DriftTriageEngine
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    AcceptanceRefusal,
    EvidenceEvaluator,
    EvidenceLedger,
    load_evidence_ledger,
)
from aio_agentic_sdlc.state import mutate_backlog
from aio_agentic_sdlc.variance import (
    VARIANCE_RULE,
    hold_for_variance,
    release_if_revised,
    release_variance,
    variance_report,
)
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, REALITY_DAG_FILE

# Backlog-entry fields that belong to execution, not to the diff. Re-ingesting
# the diff must not reset them, or in-flight work would lose its state.
EXECUTION_FIELDS = (
    "status",
    "blockers",
    "variance",
    "qa",
    "built",
    "unproven",
    "builder_said",
)

# Actions the safe diff emits. A backlog item carrying one was cut from the
# diff, so the diff alone decides whether it is still work (ROADMAP M4).
DIFF_ACTIONS = frozenset(
    {
        "update_confirmed",
        "verify_acceptance",
        "review_mapping",
        "resolve_ambiguous_mapping",
        "investigate_intent",
        "connect_confirmed",
    }
)

# Set once an agent returns. Returning is not evidence: the task completes only
# when a later ingest no longer finds it in the diff (ROADMAP M3).
AWAITING_EVIDENCE = (
    "Awaiting evidence: an agent finished this task, so it completes only once "
    "it leaves the diff."
)

# Set instead when the agent returned and the project's files are as they were.
NO_CHANGES = (
    "No changes: an agent returned without changing any project file, so nothing "
    "was built."
)
AGENT_RETURNED = (AWAITING_EVIDENCE, NO_CHANGES, *qa_step.QA_BLOCKERS.values())


def is_diff_task(item):
    """Return whether a backlog item was cut from the safe diff."""

    return isinstance(item, dict) and item.get("action") in DIFF_ACTIONS


def triage_subject_key(task):
    """Return the drift-triage subject key for a safe diff task, or None."""

    if not isinstance(task, dict):
        return None
    evidence = task.get("evidence") or {}
    if task.get("action") == "connect_confirmed":
        relationship = evidence.get("relationship") or {}
        try:
            source = str(UUID(relationship["source_id"]))
            target = str(UUID(relationship["target_id"]))
            relation = relationship["type"]
        except (KeyError, TypeError, ValueError):
            return None
        return f"relationship:{source}:{relation}:{target}"
    canonical_id = task.get("canonical_intent_id") or evidence.get("canonical_guid")
    if not canonical_id:
        return None
    try:
        return f"intent:{UUID(str(canonical_id))}"
    except ValueError:
        return None


def intent_node(dag, task):
    """Return the Intention node a task was cut from, or None."""

    if not isinstance(task, dict):
        return None
    canonical_id = task.get("canonical_intent_id") or (task.get("evidence") or {}).get(
        "canonical_guid"
    )
    if not canonical_id:
        return None
    try:
        wanted = UUID(str(canonical_id))
        return next((n for n in dag.nodes.values() if UUID(n.id) == wanted), None)
    except ValueError:
        return None


def workspace_evidence():
    """Grade acceptance against the workspace ledger; missing means empty."""

    ledger = (
        load_evidence_ledger(EVIDENCE_LEDGER_FILE)
        if os.path.isdir(os.path.dirname(EVIDENCE_LEDGER_FILE))
        else EvidenceLedger()
    )
    return EvidenceEvaluator(ledger, project_root=".")


def authorized_subjects(intention_dag, reality_dag, decisions=None, evidence=None):
    """Return the triage subject keys whose implementation is authorized.

    Only approved intent that triage classifies as ``missing_implementation``
    or ``acceptance_evidence_required`` is authorized, so unapproved intent
    never reaches an implementing agent.
    """

    engine = DriftTriageEngine(intention_dag, reality_dag, evidence=evidence)
    total = max(1, len(intention_dag.nodes) + len(intention_dag.edges))
    report = engine.analyze(decisions=decisions, max_items=total)
    return {
        item["audit"]["subject_key"]
        for item in report["items"]
        if item["implementation_authorized"]
    }


def name_authorized_work(diff, authorized):
    """Mark authorized tasks, and name them after what the agent will do.

    The diff can only say that nothing matches a requirement. Once a person has
    confirmed that it is missing, the task is to build it.
    """

    if not isinstance(diff.get("nodes"), dict):
        return
    renamed = {}
    nodes = {}
    for name, task in diff["nodes"].items():
        if not isinstance(task, dict):
            nodes[name] = task
            continue
        ready = triage_subject_key(task) in authorized
        task["implementation_authorized"] = ready
        if ready and task.get("action") == "investigate_intent":
            renamed[name] = name.replace(TO_INVESTIGATE, TO_BUILD, 1)
        nodes[renamed.get(name, name)] = task
    diff["nodes"] = nodes
    for edge in diff.get("edges") or []:
        if isinstance(edge, dict) and edge.get("origin") == DIFF_EDGE:
            edge["from"] = renamed.get(edge["from"], edge["from"])
            edge["to"] = renamed.get(edge["to"], edge["to"])


def _follow_renames(items, tasks, edges=()):
    """Move a task's entry to its new name when the diff names it differently.

    A task is named after its requirement and what it asks for, so the old name
    leaves the diff when either changes. That is the same open work, not finished
    work.
    """

    if not isinstance(tasks, dict):
        return
    renamed = {
        (task.get("action"), triage_subject_key(task)): name
        for name, task in tasks.items()
        if is_diff_task(task) and triage_subject_key(task) and name not in items
    }
    for name in [n for n in items if n not in tasks]:
        item = items[name]
        if not is_diff_task(item):
            continue
        new_name = renamed.pop((item["action"], triage_subject_key(item)), None)
        if new_name is not None:
            items[new_name] = items.pop(name)
            for edge in edges:
                for end in ("source", "target", "from", "to"):
                    if edge.get(end) == name:
                        edge[end] = new_name


def ingest_diff(decisions=None):
    """
    Loads intention/reality DAGs via DAGManager, uses DiffingEngine to calculate the diff,
    and merges the resulting tasks and edges into the local framework backlog
    using core.load_backlog and core.save_backlog, followed by core.prioritize_items.

    Each ingested task records whether drift triage authorizes its
    implementation. The backlog equals the diff: a diff task that is no longer
    in the diff completes, and a completed one that is back in the diff
    reopens. In the default `gated` approval mode a task that left the diff
    waits for `aio-sdlc approve` instead of completing (Approval Gate). Other execution state of tasks already in the backlog is kept,
    and items not cut from the diff are never touched.
    """
    intention_dag = DAGManager.load(INTENTION_DAG_FILE)
    reality_dag = DAGManager.load(REALITY_DAG_FILE)

    evidence = workspace_evidence()

    diffing_engine = DiffingEngine(
        intention_dag,
        reality_dag,
        policy=DiffPolicy.complete(intention_dag),
        evidence=evidence,
    )
    diff = diffing_engine.calculate_diff()
    name_authorized_work(
        diff, authorized_subjects(intention_dag, reality_dag, decisions, evidence)
    )
    tasks = diff.get("nodes", {})
    edges = diff.get("edges", [])

    gated = approval_mode() == GATED
    backlog = core.load_backlog() or {}

    existing_items = backlog.get("nodes", {})
    _follow_renames(existing_items, tasks, backlog.get("edges", []))
    current = set()
    for task_name, task in tasks.items() if isinstance(tasks, dict) else tasks:
        if isinstance(task, dict):
            task["id"] = task.get("id", task_name)
            task["name"] = task.get("name", task_name)
            prior = existing_items.get(task["name"])
            if isinstance(prior, dict):
                for field in EXECUTION_FIELDS:
                    if field in prior:
                        task[field] = prior[field]
            release_if_revised(task, intent_node(intention_dag, task))
            if AWAITING_APPROVAL in task.get("blockers", []):
                # Back in the diff before anyone approved it: it is work again.
                task["blockers"] = [
                    b for b in task["blockers"] if b != AWAITING_APPROVAL
                ]
                task["status"] = "Blocked" if task["blockers"] else "New"
                if qa_step.needs_new_check(task.get("qa")):
                    task.pop("qa")  # a person took the work as it was
                task["resolution"] = "reopened: the task is in the diff again"
            if task.get("status") == "Completed" and is_diff_task(task):
                task["status"] = "New"
                task["resolution"] = "reopened: the task is in the diff again"
                task.pop("qa", None)  # it was about the build that was accepted
            existing_items[task["name"]] = task
            current.add(task["name"])
        elif hasattr(task, "id"):
            existing_items[getattr(task, "name", task.id)] = task.__dict__

    for name, item in existing_items.items():
        if name in current or not is_diff_task(item):
            continue
        item["blockers"] = [
            b for b in item.get("blockers", []) if b not in AGENT_RETURNED
        ]
        release_variance(item)
        item["implementation_authorized"] = False
        if item.get("status") == "Completed":
            continue
        if any(b.startswith(qa_step.ADDED_APPROVALS) for b in item["blockers"]):
            continue  # what was added may be why it left the diff
        if gated:
            hold_for_approval(item)
        else:
            item["status"] = "Completed"
            item["resolution"] = "left the diff"

    backlog["nodes"] = existing_items

    # The diff's own edges are replaced as a whole. The rest are a person's.
    existing_edges = {
        (
            e.get("source", e.get("from")),
            e.get("target", e.get("to")),
            e.get("relation"),
        ): e
        for e in backlog.get("edges", [])
        if e.get("origin") != DIFF_EDGE
    }
    for edge in edges:
        if isinstance(edge, dict) and ("source" in edge or "from" in edge):
            src = edge.get("source", edge.get("from"))
            tgt = edge.get("target", edge.get("to"))
            existing_edges.setdefault((src, tgt, edge.get("relation")), edge)
        elif hasattr(edge, "source") and hasattr(edge, "target"):
            existing_edges[(edge.source, edge.target, None)] = edge.__dict__

    backlog["edges"] = list(existing_edges.values())

    core.save_backlog(backlog, operation="backlog.ingest-diff")
    core.prioritize_items()


def reopening_findings(task, node, ledger=None):
    """Return the QA findings and refusals that reopened this task's criteria.

    One is left out once evidence was recorded after it and then a later finding
    or a new wording reopened the criterion: the defect was already dealt with.
    Without a ``ledger``, the workspace's evidence ledger is read.
    """

    unverified = (task.get("evidence") or {}).get("unverified_criteria") or []
    if node is None or not unverified:
        return []
    intent_id = str(UUID(str(node.id)))
    if ledger is None:
        ledger = workspace_evidence().ledger
    findings = []
    criteria = {c.id: c for c in node.intent.acceptance_criteria} if node.intent else {}
    for criterion_id in unverified:
        subject = (intent_id, criterion_id)
        reopenings = ledger.reopenings(*subject)
        if not reopenings:
            continue
        latest = max(d.recorded_at for d in reopenings)
        proven = [
            r.recorded_at
            for r in ledger.records
            if (r.intent_id, r.criterion_id) == subject
            and (
                r.recorded_at < latest
                or (criterion_id in criteria and not r.is_about(criteria[criterion_id]))
            )
        ]
        findings += [
            d for d in reopenings if not any(d.recorded_at < at for at in proven)
        ]
    return findings


def _describe_finding(finding):
    """Return the work-order lines that hand one finding or refusal to the agent."""

    if isinstance(finding, AcceptanceRefusal):
        return [
            f"- {finding.criterion_id} is not met. {finding.refused_by} refused the "
            f"work: {finding.reason}"
        ]
    lines = [f"- {finding.title} (breaks {finding.criterion_id}; {finding.source})"]
    if finding.defect is None:
        lines.append(f"  Why it was reopened: {finding.reason}")
        return lines
    defect = finding.defect
    lines += [
        f"  Summary: {defect.summary}",
        f"  Expected: {defect.expected}",
        f"  Actual: {defect.actual}",
    ]
    if defect.preconditions:
        lines.append(f"  Preconditions: {'; '.join(defect.preconditions)}")
    if defect.steps:
        lines.append("  Steps to reproduce:")
        lines += [f"    {n}. {step}" for n, step in enumerate(defect.steps, start=1)]
    return lines


def work_order(task, intention_dag=None, *, rules=True):
    """Return the prompt an implementing agent receives for one task.

    Without ``rules`` it describes the task and its requirement for QA, and
    asks for nothing.

    A diff task names its canonical intent only by GUID. The agent needs the
    intent itself, so the work order carries the node's name, description,
    provenance and acceptance criteria with their required evidence, plus the
    rules that keep approval with people. Nothing here is new intent: it is
    copied from the approved Intention node.
    """

    task_desc = (
        task.get("description", "")
        if isinstance(task, dict)
        else getattr(task, "description", str(task))
    )
    lines = [f"Execute this task: {task_desc}" if rules else f"Task: {task_desc}"]
    node = None
    if isinstance(task, dict) and triage_subject_key(task):
        try:
            dag = intention_dag or DAGManager.load(INTENTION_DAG_FILE)
            node = intent_node(dag, task)
        except (OSError, ValueError):
            node = None
    if node is not None:
        if task.get("action") == "investigate_intent":
            # Only authorized work gets here: a person already decided that the
            # implementation is missing, so there is nothing left to investigate.
            lines = [
                (
                    "Implement the approved requirement below. A person confirmed "
                    "that nothing implemented it when this work was authorized."
                    if rules
                    else "The change was made to implement this approved requirement."
                )
            ]
        findings = []
        if task.get("action") == "verify_acceptance":
            unverified = (task.get("evidence") or {}).get("unverified_criteria") or []
            lines = [
                "The approved requirement below has code, but nothing yet proves "
                f"these acceptance criteria: {', '.join(unverified)}. "
                + (
                    "Make the code meet them, and write the tests that show it."
                    if rules
                    else "The change was made to meet them."
                )
            ]
            findings = reopening_findings(task, node)
        if findings:
            lines += ["", "This work was finished once, and then sent back:"]
            for finding in findings:
                lines += _describe_finding(finding)
            if rules:
                lines.append(
                    "For each one: if the code is already right and only a test is "
                    "missing, add that test, leave the code alone and say so. "
                    "Otherwise, first write a test that fails because of it, then fix "
                    "the code. The earlier tests passed with the problem in place, so "
                    "they do not show that it is fixed."
                )
        if rules and (lacking := unnamed_in(node, task.get("built"))):
            lines += [
                "",
                "An earlier build of this is in the project, and its report did not "
                f"name {', '.join(lacking)}. Look at what is there first. Add what is "
                "missing, or name it if it exists, and give the whole report again.",
            ]
        if rules and task.get("unproven"):
            lines += [
                "",
                "An earlier build of this is in the project, and a person could not "
                "confirm it with the code and tests that its report named:",
                task["unproven"],
                "Find out why and fix it. If the report named the wrong code or test, "
                "name the right one.",
            ]
        lines += ["", f"Requirement: {node.name} ({node.type.value})"]
        if node.description:
            lines.append(f"Description: {node.description}")
        if node.intent is not None:
            for source in node.intent.provenance:
                lines.append(f"Stated as: {source.statement}")
            for assumption in node.intent.assumptions:
                lines.append(f"Assumption: {assumption}")
            for asked in node.intent.ambiguities:
                if asked.resolution:
                    lines.append(f"Decided: {asked.question} {asked.resolution}")
            lines.append("Acceptance criteria:")
            for criterion in node.intent.acceptance_criteria:
                evidence = ", ".join(criterion.required_evidence)
                lines.append(
                    f"- {criterion.id}: {criterion.statement} "
                    f"(required evidence: {evidence})"
                )
    if not rules:
        return "\n".join(lines)
    lines += [
        "",
        "Rules:",
        "- Change source code and tests only. Never edit files under "
        ".aio-agentic-sdlc/ by hand.",
        "- Do not approve intent, mappings, triage decisions or evidence: "
        "those are human decisions recorded through dag-tool.",
        "- The task is done only when it leaves the diff, once a person has "
        "approved the source mapping and the required evidence is recorded.",
        "- Run the tests if you can. If a command is denied, do not retry it or "
        "look for a way around it: finish, and say what you could not run.",
        VARIANCE_RULE,
    ]
    if rule := built_rule(node):
        lines.append(rule)
    return "\n".join(lines)


async def execute_task_with_agent(task, sent_back=""):
    """Run the task on the configured runtime and return the agent's reply.

    ``sent_back`` carries the QA report when an earlier build failed its check.

    The runtime is chosen by configuration (see ``agent_runtime``), so the
    loop has no dependency on any one vendor's SDK.
    """

    return await run_agent(
        "You are the sdlc_orchestrator. Please execute the following task.",
        work_order(task) + sent_back,
    )


def project_fingerprint():
    """Return a digest of the project's files, or None outside a Git work tree.

    The framework's own state is left out: the loop changes it on every run.
    """

    def git(*args):
        return subprocess.run(
            ["git", *args], capture_output=True, check=True, timeout=60
        ).stdout

    scope = ["--", ".", *(f":(exclude){name}" for name in qa_step.OUTSIDE_THE_WORK)]
    digest = hashlib.sha256()
    try:
        digest.update(git("rev-parse", "HEAD"))
        digest.update(git("diff", "--binary", "HEAD", *scope))
        untracked = git("ls-files", "-z", "--others", "--exclude-standard", *scope)
        for name in sorted(filter(None, untracked.split(b"\0"))):
            digest.update(name)
            with open(os.fsdecode(name), "rb") as handle:
                digest.update(hashlib.sha256(handle.read()).digest())
    except (OSError, subprocess.SubprocessError):
        return None
    return digest.hexdigest()


async def _check(task, base, reply):
    """Have a separate agent check the build that is in the project now."""

    built = project_fingerprint()
    result = await qa_step.check_build(
        work_order(task, rules=False), base, reply, run_agent
    )
    return replace(result, changed_files=built != project_fingerprint())


def _outcome(result, returns):
    """Return the blocker and the record that one finished check leaves."""

    blocker = qa_step.QA_BLOCKERS.get(result.verdict, AWAITING_EVIDENCE)
    return blocker, qa_step.qa_record(result, returns)


def _is_unchallenged(task):
    """Return whether an earlier build is there that nothing has failed yet."""

    built = isinstance(task, dict) and bool(task.get("built"))
    return built and not task.get("unproven")


async def _build_and_check(task):
    """Build one task and check it. Returns (variance report, blocker, QA record)."""

    check = qa_step.qa_step_enabled()
    base = qa_step.snapshot()
    result, returns, sent_back = None, 0, ""
    earlier = task.get("qa") if isinstance(task, dict) else None
    if check and qa_step.needs_new_check(earlier):
        # The build is there and only its check is missing, so check it first.
        base = earlier.get("base") or base
        result = await _check(task, base, "")
        if result.verdict != qa_step.FAILED:
            return None, *_outcome(result, returns)
        returns = 1
        sent_back = qa_step.returned_work(result.report)
    elif earlier and earlier["verdict"] == qa_step.FAILED:
        # A person let work go on that QA could still break: say what broke it.
        sent_back = qa_step.returned_work(earlier["report"])
    while True:
        before = project_fingerprint()
        reply = await execute_task_with_agent(task, sent_back)
        report = variance_report(reply)
        if report is not None:
            return report, None, None
        renamed = _record_built(task, reply)
        built = project_fingerprint()
        if before is not None and before == built:
            sound = not earlier or earlier["verdict"] == qa_step.PASSED
            if result is None and sound and (renamed or _is_unchallenged(task)):
                # The build was there already, and only its report was wrong.
                if renamed:
                    record_failure(task["name"], None)
                return None, AWAITING_EVIDENCE, earlier
            if result is None:
                # Nothing was built, so what QA said about the work still stands.
                return None, NO_CHANGES, earlier
            # Sent back, and the builder stands by its work: a person decides.
            disputed = f"{result.report}\n\nThe builder changed nothing and replied:\n"
            result = replace(result, report=disputed + str(reply or "").strip()[-2000:])
            break
        if isinstance(task, dict) and task.get("unproven"):
            record_failure(task["name"], None)
        if not check:
            return None, AWAITING_EVIDENCE, None
        result = await _check(task, base, reply)
        if result.verdict != qa_step.FAILED:
            break
        if returns == qa_step.MAX_RETURNS_TO_BUILDER:
            break
        returns += 1
        sent_back = qa_step.returned_work(result.report)
    return None, *_outcome(result, returns)


def _record_qa(name, record):
    """Keep the last check on the task, or drop one that no longer applies."""

    def mutate(data):
        item = (data.get("nodes") or {}).get(name)
        if item is None or (record is None and "qa" not in item):
            return None, False
        item.pop("qa", None)
        if record is not None:
            item["qa"] = record
        return None, True

    mutate_backlog(".", operation="backlog.qa", mutator=mutate)


def _record_built(task, reply):
    """Keep the code and tests that a building agent named, on its task.

    Returns whether an earlier report on it changed.
    """

    report, said = built_report(reply), builder_words(reply)
    if report is None and said is None:
        return False

    def mutate(data):
        item = (data.get("nodes") or {}).get(task["name"])
        if item is None:
            return False, False
        if said is not None:
            item["builder_said"] = said
        if report is None:
            return False, said is not None
        earlier = item.get("built")
        item["built"] = merged_report(earlier, report)
        return earlier is not None and earlier != item["built"], True

    return mutate_backlog(".", operation="backlog.built", mutator=mutate)


def unfinished_diff_tasks():
    """Return the names of diff tasks that are not completed."""

    nodes = (core.load_backlog() or {}).get("nodes") or {}
    return [
        name
        for name, item in nodes.items()
        if is_diff_task(item) and item.get("status") != "Completed"
    ]


def _is_authorized(item):
    return item.get("implementation_authorized") is True


async def main_loop(decisions=None):
    """
    1. Invokes ingest_diff().
    2. Fetches the highest-priority unblocked task that triage authorizes
       for implementation via core.get_next_item().
    3. Sets task status to 'In Progress' via core.set_status().
    4. Awaits execute_task_with_agent(task), and has a separate agent check
       the build (see ``qa_step``), which may send it back to the builder.
    5. Blocks the task as awaiting evidence. A run that fails leaves it ready. An
       agent returning is not evidence; the next ingest completes the task
       only if it has left the diff. If no project file changed, the blocker
       says so instead. If the agent returned a variance report,
       the task is held with that report instead (see ``variance``).

    Returns the executed task's name, or None when nothing is authorized.
    """
    ingest_diff(decisions)

    task, _warning = core.get_next_item(where=_is_authorized)
    if not task:
        return None

    task_name = task.get("name") if isinstance(task, dict) else None
    if not task_name:
        # Malformed task without a name, we cannot process or mark it blocked
        return None

    # get_next_item returns a scheduling summary; the work order needs the
    # full diff task, which carries its canonical intent GUID.
    full_task = ((core.load_backlog() or {}).get("nodes") or {}).get(task_name)
    if isinstance(full_task, dict):
        task = {**full_task, **task}

    core.set_status(task_name, "In Progress")
    approvals = qa_step.recorded_approvals()

    try:
        report, blocker, qa = await _build_and_check(task)
        if report is None:
            _record_qa(task_name, qa)
            core.add_blocker(task_name, blocker)
        else:
            node = None
            if triage_subject_key(task):
                node = intent_node(DAGManager.load(INTENTION_DAG_FILE), task)
            hold_for_variance(task_name, report, node)
    except Exception as e:
        # Nothing holds the task, so the next apply takes it again.
        core.set_status(task_name, "New")
        raise e
    finally:
        if added := qa_step.added_approvals(approvals):
            core.add_blocker(task_name, added)
    return task_name


if __name__ == "__main__":
    asyncio.run(main_loop())
