# aio-sdlc-mapping-approval: {"candidate_reality_id":"86c0a2cb-5f50-505d-a51e-e76491cdd85d","identity_approval":{"approved_at":"2026-12-31T01:51:40.452724+00:00","approved_by":"Felix","candidate_reality_id":"86c0a2cb-5f50-505d-a51e-e76491cdd85d","evidence_digest":"3ed1584f1aae53c331d821a4f398d1384d2c90aeefe752cdc395ba56cdbb4026","intent_id":"a903a643-6f93-4227-8851-9217b72f5000","rationale":"built_work.py holds the whole confirmation: the report an agent makes, the test runs and what is recorded. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/built_work.py","source_sha256":"a6f508cead3c0563e5e8e8da1584fab77379c4d08e4516c9920cc2cb9e8cd2e4","symbol_kind":"module","symbol_name":"built_work.py","symbol_sha256":"a6f508cead3c0563e5e8e8da1584fab77379c4d08e4516c9920cc2cb9e8cd2e4"},"intent_id":"a903a643-6f93-4227-8851-9217b72f5000","maintenance_approval":{"approved_at":"2027-01-02T04:31:03.176244+00:00","approved_by":"Felix","evidence_digest":"e6e491b4ccbdecaa121aadebdd3c67611dbb570e3304e77dcc3a2ffab6667b34","rationale":"The module also keeps the building agent's own words, for the person. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"f3ccc921b925f2c1312c9301d334997afe69220b8059008313cbac8b19306f8c"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/built_work.py","source_sha256":"07a8ab34f23532e33aded808f8e665ec8cf2d459bd6dbb03cf733e5b64fbf687","symbol_kind":"module","symbol_name":"built_work.py","symbol_sha256":"07a8ab34f23532e33aded808f8e665ec8cf2d459bd6dbb03cf733e5b64fbf687"}
# aio-sdlc-node: a903a643-6f93-4227-8851-9217b72f5000
"""Built Work Confirmation: one yes turns a finished build into proven work.

An agent that returns has proven nothing. It names the code that meets the
requirement and a test for each piece of evidence, and `aio-sdlc apply` keeps
that on the task. When a person agrees, `aio-sdlc confirm` runs those tests
itself. Only if every one of them passes does it record that this code implements
the requirement, in the person's name, and the test results as evidence. The work
then waits for the person to accept it, as always.

The agent never supplies a command: it names a test, and the project's settings
or pytest decide how it is run.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from aio_agentic_sdlc import __version__, core
from aio_agentic_sdlc.built_code import read_code
from aio_agentic_sdlc.config import load_config
from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import NodeType
from aio_agentic_sdlc.drift_triage import read_decisions
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    EvidenceEvaluator,
    EvidenceLevel,
    EvidenceRecord,
    load_evidence_ledger,
    record_evidence,
    required_level,
)
from aio_agentic_sdlc.mapping import MappingApproval, MappingEngine
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator
from aio_agentic_sdlc.reconciliation import ReconciliationEngine
from aio_agentic_sdlc.state import mutate_backlog
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, WORKSPACE_DIR

CODE = "code"
BUILT_HEADING = "BUILT"
TEST_TIMEOUT_SECONDS = 600
MAX_OUTPUT_CHARS = 2000

# A path in the project, then the names inside it. No option, space or shell text.
_LOCATOR = re.compile(r"(?![-/])[^\s:\\]+(::[\w$.]+)*")
_CODE_KINDS = {
    NodeType.COMPONENT: "a class or function, as <file>::<name>",
    NodeType.ENTITY: "a class or type, as <file>::<name>",
    NodeType.MODULE: "a file, as <file>",
}


def _needs_test(reference: str) -> bool:
    return required_level(reference) == EvidenceLevel.TESTED


def built_rule(node: Any) -> str | None:
    """Return the rule that has a building agent name its code and tests."""

    if node is None or node.intent is None or node.type not in _CODE_KINDS:
        return None
    references = dict.fromkeys(
        reference
        for criterion in node.intent.acceptance_criteria
        for reference in criterion.required_evidence
        if _needs_test(reference)
    )
    lines = [
        "- When you have built it, end your reply with these lines and nothing after "
        "them. Paths start at the project's root, and a test is <file>::<test name>. "
        "Name only tests that exist and check that point. Leave out a line you can't "
        "fill in.",
        f"  {BUILT_HEADING}",
        f"  {CODE} -> the one place that implements the requirement: "
        f"{_CODE_KINDS[node.type]}",
        *(f"  {reference} -> <the test that shows it>" for reference in references),
    ]
    return "\n".join(lines)


def built_report(reply: Any) -> dict[str, Any] | None:
    """Return the code and tests an agent's reply names, or None.

    Only well-formed places count. Whether they exist is checked when they are used.
    """

    lines = reply.splitlines() if isinstance(reply, str) else []
    starts = [
        i for i, line in enumerate(lines) if line.strip(" \t#*_`:") == BUILT_HEADING
    ]
    if not starts:
        return None
    report: dict[str, Any] = {CODE: None, "tests": {}}
    for line in lines[starts[-1] + 1 :]:
        name, arrow, place = line.partition("->")
        name, place = name.strip(" \t*`-"), place.strip(" \t*`")
        if not arrow or not _LOCATOR.fullmatch(place):
            continue
        if name == CODE:
            report[CODE] = place
        else:
            report["tests"][name] = place
    return report if report[CODE] or report["tests"] else None


def builder_words(reply: Any) -> str | None:
    """Return what an agent says it built, without the report under it."""

    if not isinstance(reply, str):
        return None
    lines = reply.splitlines()
    starts = [
        i for i, line in enumerate(lines) if line.strip(" \t#*_`:") == BUILT_HEADING
    ]
    said = "\n".join(lines[: starts[-1]] if starts else lines).strip()
    # The report is often in a code block, which leaves its first fence.
    said = re.sub(r"\n?```\w*$", "", said).strip()
    return said[:MAX_OUTPUT_CHARS] or None


def merged_report(
    earlier: dict[str, Any] | None, latest: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Return what is known after another round: the latest wins, line by line."""

    if not earlier or not latest:
        return latest or earlier
    return {
        CODE: latest[CODE] or earlier[CODE],
        "tests": earlier["tests"] | latest["tests"],
    }


def missing_tests(node: Any, evidence: EvidenceEvaluator) -> list[tuple[str, str]]:
    """Return each criterion and reference that still lacks its evidence."""

    criteria = node.intent.acceptance_criteria
    graded = evidence.evaluate(node, mapped=True, max_criteria=len(criteria))
    return [
        (criterion["id"], entry["reference"])
        for criterion in graded["criteria"]
        for entry in criterion["references"]
        if not entry["satisfied"]
    ]


def unnamed_proof(
    node: Any, report: dict[str, Any] | None, evidence: EvidenceEvaluator, mapped: bool
) -> list[str]:
    """Return what the agent's report lacks before a yes can confirm the build."""

    report = report or {CODE: None, "tests": {}}
    lacking = [] if mapped or report[CODE] else ["the code that implements it"]
    for criterion, reference in missing_tests(node, evidence):
        if not _needs_test(reference):
            lacking.append(f"{reference} for {criterion}, which only a person can give")
        elif reference not in report["tests"]:
            lacking.append(f"a test for {criterion} ({reference})")
    return lacking


def unnamed_in(node: Any, report: dict[str, Any] | None) -> list[str]:
    """Return what a building agent should have named and did not, if it reported."""

    if report is None or node.intent is None:
        return []
    return ([] if report[CODE] else [CODE]) + [
        reference
        for reference in dict.fromkeys(
            reference
            for criterion in node.intent.acceptance_criteria
            for reference in criterion.required_evidence
        )
        if _needs_test(reference) and reference not in report["tests"]
    ]


def _python(root: Path) -> str:
    """Return the project's own Python, or else the one a shell would find."""

    for name in (".venv/bin/python", ".venv/Scripts/python.exe"):
        if (root / name).is_file():
            return str(root / name)
    return shutil.which("python") or shutil.which("python3") or sys.executable


def _test_command(root: Path, test: str) -> tuple[list[str], bool]:
    """Return how to run one test, and whether that is pytest."""

    file = test.partition("::")[0]
    if not (root / file).resolve().is_relative_to(root.resolve()):
        raise BacklogOperationError(f"the test {test} is outside the project")
    if not (root / file).is_file():
        raise BacklogOperationError(f"the test {test} does not exist: no file {file}")
    configured = load_config(str(root)).get("test_command")
    if configured is None:
        if not file.endswith(".py"):
            raise BacklogOperationError(
                f"nothing says how to run {test}. Set `test_command` in "
                f"{WORKSPACE_DIR}/config.json, such as "
                '["npm", "test", "--", "{file}"].'
            )
        return [_python(root), "-m", "pytest", "-q", "-p", "no:cacheprovider", test], (
            True
        )
    if (
        not isinstance(configured, list)
        or not configured
        or not all(isinstance(part, str) for part in configured)
        or not any("{file}" in part or "{test}" in part for part in configured)
    ):
        raise BacklogOperationError(
            "config.json test_command must be a list of arguments, with {test} or "
            "{file} where the test goes"
        )
    command = [p.replace("{test}", test).replace("{file}", file) for p in configured]
    return [shutil.which(command[0]) or command[0], *command[1:]], False


def _failure(root: Path, test: str) -> str | None:
    """Run one test. Return why it doesn't count as passed, or None."""

    command, is_pytest = _test_command(root, test)
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=TEST_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return f"{test} did not finish in {TEST_TIMEOUT_SECONDS} seconds"
    except OSError as error:
        return f"{test} could not be started: {error}"
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        if "No module named pytest" in output:
            return (
                f"{test} could not be run: {command[0]} has no pytest. Install it, or "
                f"set `test_command` in {WORKSPACE_DIR}/config.json"
            )
        return f"{test} failed:\n{output[-MAX_OUTPUT_CHARS:]}"
    # pytest also succeeds when it skipped everything.
    if is_pytest and not re.search(r"\b[1-9]\d* passed\b", output):
        return f"{test} was not run: {output.splitlines()[-1] if output else 'skipped'}"
    return None


def _candidate(root: Path, system: str, code: str) -> str:
    """Return the Reality ID of the code an agent named."""

    path, _, symbol = code.partition("::")
    generator = RealityDAGGenerator(root_dir=str(root), system_name=system)
    generator.generate()
    name = symbol.replace("::", ".").rpartition(".")[2] or Path(path).name
    found = [
        reality_id
        for reality_id, locations in generator.source_locations.items()
        for place in locations
        if place.path == path
        and place.symbol_name == name
        and (place.symbol_kind == "module") is not bool(symbol)
    ]
    if len(found) != 1:
        problem = "is not in the code" if not found else "names more than one place"
        raise BacklogOperationError(f"{code} {problem}, so nothing was recorded")
    return found[0]


def _link(root: Path, node: Any, code: str | None, approval: MappingApproval) -> str:
    """Record that this code implements the requirement. Returns the file's path."""

    engine = MappingEngine(root, root / INTENTION_DAG_FILE)
    intent_id = str(UUID(node.id))
    if _mapped(root, node):
        if _is_stale(engine, intent_id):
            review = engine.review_receipt_refresh(intent_id)
            engine.refresh_receipt(intent_id, review["evidence_digest"], approval)
        return "the code that was already linked"
    system = DAGManager.load(str(root / INTENTION_DAG_FILE)).metadata.name
    candidate = _candidate(root, system, code)
    review = engine.review(intent_id, candidate_reality_id=candidate)
    if not review["approval"]["supported"]:
        raise BacklogOperationError(
            f"{code} can't be linked to '{node.name}': "
            + "; ".join(review["approval"]["blockers"])
        )
    engine.approve(
        intent_id,
        candidate,
        review["evidence_digest"],
        approval,
        selection_mode="explicit_observed_guid",
    )
    return code


def _is_stale(engine: MappingEngine, intent_id: str) -> bool:
    return any(
        receipt["intent_id"] == intent_id and receipt["status"] == "stale"
        for receipt in engine.check_receipts()["receipts"]
    )


def _mapped(root: Path, node: Any) -> bool:
    intention = DAGManager.load(str(root / INTENTION_DAG_FILE))
    return any(
        UUID(record["intent"]["id"]) == UUID(node.id)
        and record["classification"] == "confirmed"
        for record in ReconciliationEngine(
            intention, read_code(root)
        ).iter_intent_records()
    )


def record_failure(name: str, why: str | None) -> None:
    """Keep why a build could not be confirmed on its task, or drop it."""

    def mutate(data: dict[str, Any]) -> tuple[None, bool]:
        item = (data.get("nodes") or {}).get(name)
        if item is None or item.get("unproven") == why:
            return None, False
        item.pop("unproven", None)
        if why is not None:
            item["unproven"] = why
        return None, True

    mutate_backlog(".", operation="backlog.unproven", mutator=mutate)


def confirm_build(
    intent_id: str, *, confirmed_by: str, confirmed_at: datetime, reason: str
) -> dict[str, Any]:
    """Prove a finished build with its own tests, on a person's yes.

    Nothing is recorded unless every named test passes. Runs in the project's
    folder. Giving the same yes again after an interruption picks up the rest.
    """

    from aio_agentic_sdlc.orchestrator_loop import (
        AWAITING_EVIDENCE,
        ingest_diff,
        triage_subject_key,
    )

    confirmed_by, reason = confirmed_by.strip(), reason.strip()
    if not confirmed_by or not reason:
        raise BacklogOperationError("a confirmation needs a named person and a reason")
    root = Path(".").resolve()
    guid = str(UUID(intent_id))
    intention = DAGManager.load(str(root / INTENTION_DAG_FILE))
    node = next((n for n in intention.nodes.values() if UUID(n.id) == UUID(guid)), None)
    if node is None or node.intent is None:
        raise BacklogOperationError(f"There is no requirement {guid}.")

    def task() -> tuple[str, dict[str, Any]] | None:
        nodes = (core.load_backlog() or {}).get("nodes") or {}
        return next(
            (
                (name, item)
                for name, item in nodes.items()
                if triage_subject_key(item) == f"intent:{guid}"
                and item.get("status") != "Completed"
            ),
            None,
        )

    found = task()
    if found is None or AWAITING_EVIDENCE not in found[1].get("blockers", []):
        raise BacklogOperationError(
            f"No agent has finished '{node.name}', so there is no build to confirm."
        )
    report = found[1].get("built") or {CODE: None, "tests": {}}
    evidence = EvidenceEvaluator(
        load_evidence_ledger(root / EVIDENCE_LEDGER_FILE), project_root=root
    )
    if lacking := unnamed_proof(node, report, evidence, _mapped(root, node)):
        raise BacklogOperationError(
            f"The agent did not name {'; '.join(lacking)}. Nothing was recorded."
        )
    wanted = missing_tests(node, evidence)
    tests = list(dict.fromkeys(report["tests"][ref] for _, ref in wanted))
    if failed := [why for test in tests if (why := _failure(root, test))]:
        record_failure(found[0], "\n".join(failed))
        raise BacklogOperationError(
            "Nothing was recorded, because not every test passed. " + "\n".join(failed)
        )

    approval = MappingApproval(
        approved_by=confirmed_by, approved_at=confirmed_at, rationale=reason
    )
    try:
        linked = _link(root, node, report[CODE], approval)
    except BacklogOperationError as error:
        record_failure(found[0], str(error))
        raise
    record_failure(found[0], None)
    read_code(root, save=True)
    for criterion, reference in wanted:
        test = report["tests"][reference]
        record_evidence(
            root / EVIDENCE_LEDGER_FILE,
            intention,
            EvidenceRecord(
                intent_id=guid,
                criterion_id=criterion,
                reference=reference,
                level=EvidenceLevel.TESTED,
                locator=test,
                summary=f"Passed when {confirmed_by} confirmed the build.",
                recorded_by=f"aio-agentic-sdlc/{__version__}",
                recorded_at=confirmed_at,
            ),
            project_root=root,
        )
    decisions, _ = read_decisions(None)
    ingest_diff(decisions)
    left = task()
    return {
        "name": node.name,
        "code": linked,
        "tests": tests,
        "task": left[0] if left else None,
        "blockers": left[1].get("blockers", []) if left else [],
    }
