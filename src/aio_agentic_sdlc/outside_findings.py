"""Outside Finding Intake: a person decides about a defect that no requirement covers.

A confirmed QA finding that names no approved requirement is evidence, and
evidence never becomes intent on its own. It waits in the inbox, with its
reproduction, until a person answers (owner decision, 2026-12-25):

- `new-requirement`: they want it fixed. A requirement is drafted at
  `review_required`. It quotes the person and cites the finding, and it needs
  their approval like any other.
- `leave`: they leave it as it is. The reason is recorded, and the finding is
  not raised again.

The documents wait in their own inbox directory, because `aio-sdlc plan` gives
every document in the inbox itself to the Architect, who would draft from it.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

from aio_agentic_sdlc import __version__
from aio_agentic_sdlc.archiver import PRDArchiver
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Node, NodeType
from aio_agentic_sdlc.dag_store import guarded_file_path
from aio_agentic_sdlc.evidence import (
    ASK_PERSON,
    EVIDENCE_LEDGER_FILE,
    LEAVE,
    NEW_REQUIREMENT,
    EvidenceLedger,
    QADisposition,
    load_evidence_ledger,
)
from aio_agentic_sdlc.intent_ir import IntentIR
from aio_agentic_sdlc.intent_store import create_intent_node_file
from aio_agentic_sdlc.qa_findings import (
    FindingsError,
    find_finding,
    findings_digest,
    load_findings,
    propose_dispositions,
    propose_one,
    record_disposition,
)
from aio_agentic_sdlc.workspace import (
    ARCHIVE_DIR,
    INBOX_DIR,
    INTENTION_DAG_FILE,
)

WAITING_FINDINGS_DIR = f"{INBOX_DIR}/findings"
OPEN_INTENT = "intent_waits_for_approval"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50].strip("-")


def requirement_id(source: str) -> str:
    """Return the GUID of the requirement that would come from one finding."""

    return str(uuid5(NAMESPACE_URL, source))


def waiting_document(finding: dict[str, Any]) -> str:
    """Return the project path of the document that asks about one finding."""

    key = requirement_id(finding["source"])[:8]
    slug = _slug(finding["title"]) or "finding"
    return f"{WAITING_FINDINGS_DIR}/{slug}-{key}.md"


def finding_file(document: str) -> str:
    """Return the path of the finding itself, beside the document that asks about it."""

    return document.removesuffix(".md") + ".json"


def _only(document: dict[str, Any], finding: dict[str, Any]) -> str:
    """Return a findings document that holds one finding, as text."""

    one = {k: v for k, v in document.items() if k != "digest"} | {"findings": [finding]}
    one["digest"] = findings_digest(one)
    return json.dumps(one, indent=2, ensure_ascii=False) + "\n"


def open_answers(
    root: Path, document: Path, intention: DAGManager
) -> tuple[dict[str, Any], list[str]] | None:
    """Return a waiting finding and the answers a person can give to it.

    None means that the finding wasn't kept beside its document, as before
    0.75.0, or can't be read. `dag-tool qa ask` writes it again.
    """

    file = root / finding_file(document.relative_to(root).as_posix())
    try:
        (finding,) = load_findings(file)["findings"]
    except (OSError, ValueError):
        return None
    waits = propose_one(finding, intention)["reason_code"] == OPEN_INTENT
    return finding, [LEAVE] if waits else [NEW_REQUIREMENT, LEAVE]


def _question(finding: dict[str, Any], proposal: dict[str, Any]) -> str:
    reproduction = finding["reproduction"]
    lines = [
        f"# {finding['title']}",
        "",
        "QA confirmed this defect, and no approved requirement covers it. "
        + proposal["reason"],
        "",
        f"- Severity: {finding['severity']}",
        f"- Finding: `{finding['source']}`",
        "",
        finding["summary"],
        "",
        f"**Expected:** {finding['expected']}",
        "",
        f"**Actual:** {finding['actual']}",
        "",
        "## Reproduction",
        "",
        *(f"- Before: {text}" for text in reproduction.get("preconditions") or []),
        *(f"{n}. {step}" for n, step in enumerate(reproduction["steps"], start=1)),
        "",
        "## What do you want?",
        "",
    ]
    command = (
        f"dag-tool qa record --project-path . "
        f"--findings {finding_file(waiting_document(finding))} "
        f"--session-id {finding['session_id']} --finding-id {finding['finding_id']}"
    )
    if proposal["reason_code"] == OPEN_INTENT:
        lines += [
            f"The requirement '{proposal['node_name']}' may cover it once it is "
            "approved. Decide that first, then run `dag-tool qa propose` again. Or "
            "leave the defect as it is:",
        ]
    else:
        lines += [
            "To have it fixed, say so in your own words. That drafts a requirement, "
            "which you approve like any other:",
            "",
            "```bash",
            f"{command} --disposition {NEW_REQUIREMENT} \\",
            '  --reason "<your words>" --recorded-by <identity> --approved-by <you>',
            "```",
            "",
            "If an approved requirement does cover it, have the QA session name that "
            "requirement and export the finding again.",
            "",
            "Or leave it as it is, and it is not raised again:",
        ]
    lines += [
        "",
        "```bash",
        f"{command} --disposition {LEAVE} \\",
        '  --reason "<why>" --recorded-by <identity> --approved-by <you>',
        "```",
        "",
    ]
    return "\n".join(lines)


# aio-sdlc-mapping-approval: {"candidate_reality_id":"cef05c0d-12b8-5bb4-9d65-7a455d1efb75","identity_approval":{"approved_at":"2026-12-25T05:06:22.222493+00:00","approved_by":"Felix","candidate_reality_id":"cef05c0d-12b8-5bb4-9d65-7a455d1efb75","evidence_digest":"f04bb9dabfb5983b16b03b3ac3ff14c2f7cba6bc9ba6beabfe9bfdf9b085cfa6","intent_id":"f4cee19c-5137-5b4a-b54e-39bd3e4cf89e","rationale":"ask_about_outside_findings puts each defect outside approved intent in front of a person; the rest of its module carries out the answer. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/outside_findings.py","source_sha256":"9210bdee743f20315ee0049a2e268f6537880bbc8164529c41f8ca64490d4233","symbol_kind":"function","symbol_name":"ask_about_outside_findings","symbol_sha256":"ef21385a1f553ead02f7eaccce5727409a8d84e0e13c11e6fa92d6d2224ea966"},"intent_id":"f4cee19c-5137-5b4a-b54e-39bd3e4cf89e","maintenance_approval":{"approved_at":"2026-12-31T01:40:45.191621+00:00","approved_by":"Felix","evidence_digest":"48b4f65dfe7d9892719a0203da52df96ae658efe22274b450a1a0499a7d8fa7f","rationale":"The symbol keeps its responsibility; it now also keeps the finding beside its document. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"e64f37f6373037e3ae72ec467c862759cce59f4916ddb38a9d6cda283e8e9327"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/outside_findings.py","source_sha256":"eacd5f387dbe4b66845dbd7d950284e40d05990e2e50e39119641b355d3a32d3","symbol_kind":"function","symbol_name":"ask_about_outside_findings","symbol_sha256":"f2086946a8abd0c24cb7cdf3ad355839e2951758bbb305f5ec74d4bd3ed9baf9"}
# aio-sdlc-node: f4cee19c-5137-5b4a-b54e-39bd3e4cf89e
def ask_about_outside_findings(
    project_root: str | Path, document: dict[str, Any]
) -> list[str]:
    """Put each unanswered outside finding in the inbox. Returns the documents."""

    root = Path(project_root)
    report = propose_dispositions(
        document,
        DAGManager.load(str(root / INTENTION_DAG_FILE)),
        ledger=load_evidence_ledger(root / EVIDENCE_LEDGER_FILE),
    )
    waiting = []
    for finding, proposal in zip(document["findings"], report["findings"], strict=True):
        if proposal["proposed_disposition"] != ASK_PERSON or proposal["recorded"]:
            continue
        relative = waiting_document(finding)
        path = guarded_file_path(root / relative, create_parent=True)
        path.write_text(_question(finding, proposal), encoding="utf-8")
        kept = guarded_file_path(root / finding_file(relative))
        kept.write_text(_only(document, finding), encoding="utf-8")
        waiting.append(relative)
    return waiting


def draft_requirement(
    finding: dict[str, Any],
    *,
    words: str,
    person: str,
    drafted_at: datetime,
    name: str | None = None,
    node_type: str = NodeType.COMPONENT.value,
) -> Node:
    """Return the requirement a person asked for, waiting for their approval."""

    node_id = requirement_id(finding["source"])
    generator = f"aio-agentic-sdlc/{__version__}"
    test = _slug(finding["title"]) or "finding"
    return Node(
        id=node_id,
        type=NodeType(node_type),
        name=name or finding["title"],
        description=finding["expected"],
        intent=IntentIR.model_validate(
            {
                "provenance": [
                    {
                        "source_type": "human_statement",
                        "reference": f"{person}, {drafted_at.isoformat()}",
                        "statement": words,
                    },
                    {
                        "source_type": "document",
                        "reference": finding["source"],
                        "statement": f"{finding['title']}: {finding['actual']}",
                    },
                ],
                "assumptions": [
                    "The criterion is the behavior the QA session expected. Check "
                    "that it says what you want before you approve it."
                ],
                "confidence": 0.6,
                "acceptance_criteria": [
                    {
                        "id": f"QA-{node_id[:8].upper()}-AC1",
                        "statement": finding["expected"],
                        "required_evidence": [f"test:{test}"],
                    }
                ],
                "revision_history": [
                    {
                        "revision": 1,
                        "recorded_at": drafted_at,
                        "actor": "sdlc_intake",
                        "generator_version": generator,
                        "summary": f"Drafted from {finding['source']}, because "
                        f"{person} wants it fixed.",
                    }
                ],
                "responsible_agent": "sdlc_intake",
                "generator_version": generator,
                "approval": {"state": "review_required"},
            }
        ),
    )


def _require_answerable(
    ledger: EvidenceLedger, source: str, proposal: dict[str, Any]
) -> None:
    """Refuse a new requirement where one exists or the finding is settled."""

    settled = next((d for d in ledger.qa_dispositions if d.source == source), None)
    if settled is not None:
        raise FindingsError(f"{source} already has disposition {settled.disposition}")
    if proposal["reason_code"] == "inside_accepted_intent":
        raise FindingsError(
            f"'{proposal['node_name']}' already covers this and is approved. Use "
            "revert-node: a new requirement would be a second record of the same work."
        )
    if proposal["reason_code"] == OPEN_INTENT:
        raise FindingsError(
            f"'{proposal['node_name']}' waits for approval and may cover this. Decide "
            "on that requirement first."
        )


def answer_finding(
    project_root: str | Path,
    document: dict[str, Any],
    *,
    session_id: str,
    finding_id: str,
    disposition: str,
    reason: str,
    recorded_by: str,
    recorded_at: datetime,
    approved_by: str | None,
    name: str | None = None,
    node_type: str = NodeType.COMPONENT.value,
) -> QADisposition:
    """Record a person's answer, and draft the requirement if they want one.

    The draft is written first: its id follows from the finding, so an
    interrupted answer can be given again without a second draft.
    """

    if disposition not in (NEW_REQUIREMENT, LEAVE):
        raise FindingsError(f"{disposition} does not answer an outside finding")
    if not (approved_by or "").strip() or not reason.strip():
        raise FindingsError(
            f"{disposition} needs approved_by and a reason: a person decides it, in "
            "their own words"
        )
    root = Path(project_root)
    dag_path = root / INTENTION_DAG_FILE
    intention = DAGManager.load(str(dag_path))
    finding = find_finding(document, session_id, finding_id)
    drafted = None
    if disposition == NEW_REQUIREMENT:
        ledger = load_evidence_ledger(root / EVIDENCE_LEDGER_FILE)
        _require_answerable(ledger, finding["source"], propose_one(finding, intention))
        node = draft_requirement(
            finding,
            words=reason.strip(),
            person=approved_by.strip(),
            drafted_at=recorded_at,
            name=name,
            node_type=node_type,
        )
        drafted = node.id
        if not any(UUID(known) == UUID(node.id) for known in intention.nodes):
            create_intent_node_file(dag_path, node)
            intention = DAGManager.load(str(dag_path))
    record = record_disposition(
        root / EVIDENCE_LEDGER_FILE,
        document,
        intention,
        session_id=session_id,
        finding_id=finding_id,
        disposition=disposition,
        reason=reason,
        recorded_by=recorded_by,
        recorded_at=recorded_at,
        approved_by=approved_by,
        drafted_intent_id=drafted,
        project_root=root,
    )
    waited = waiting_document(finding)
    for relative in (waited, finding_file(waited)):
        asked = guarded_file_path(root / relative, create_parent=True)
        if asked.is_file():
            PRDArchiver(str(root / ARCHIVE_DIR)).archive(str(asked))
    return record
