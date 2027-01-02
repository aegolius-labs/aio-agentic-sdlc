"""The QA Step: a separate agent tries to break each build.

After an implementing agent returns, `aio-sdlc apply` starts a second agent. It
gets the requirement and the change, and nothing of how the change was made
except the builder's own summary. When it can break the work, the task goes back
to the builder with the reproduction, at most twice; then a person decides.

A passed check is not acceptance. This agent records no evidence and approves
nothing, and `apply` compares the approval records before and after it runs. The
step is on unless `qa_step` is `"off"` in `.aio-agentic-sdlc/config.json`
(owner decision, 2026-12-24).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aio_agentic_sdlc.config import load_config
from aio_agentic_sdlc.core import BacklogOperationError
from aio_agentic_sdlc.evidence import EVIDENCE_LEDGER_FILE
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, WORKSPACE_DIR

ON = "on"
OFF = "off"
QA_STEP_MODES = (ON, OFF)
MAX_RETURNS_TO_BUILDER = 2

PASSED = "passed"
FAILED = "failed"
UNCLEAR = "unclear"
OVERSTEPPED = "overstepped"

# The agent says whether it ran anything: a pass from reading alone is weaker.
CODE_RUN = {"CODE RUN: YES": True, "CODE RUN: NO": False}
VERDICTS = {"QA PASSED": PASSED, "QA FAILED": FAILED}

# What holds a task when only a person can say what happens next.
QA_BLOCKERS = {
    FAILED: "QA failed: a separate agent can still break this work.",
    UNCLEAR: "QA gave no verdict: nothing shows whether this work holds up.",
    OVERSTEPPED: "QA changed approval records: only a person may do that.",
}

QA_LEDGER_DIR = ".agentic-qa"
QA_SANDBOX_DIR = ".qa-sandbox"
# State that a build or a QA run may touch without changing the project's work.
OUTSIDE_THE_WORK = (".aio-agentic-sdlc", QA_LEDGER_DIR, QA_SANDBOX_DIR)
MAX_CHANGE_CHARS = 60_000
MAX_REPORT_CHARS = 12_000

QA_INSTRUCTIONS = (
    "You are the sdlc_qa agent. Another agent built the change below. "
    "Try to break it. Do not fix it."
)


@dataclass(frozen=True)
class QAResult:
    """One QA run's verdict and what the agent reported."""

    verdict: str
    report: str
    ledger_kept: bool = False
    changed_files: bool = False
    ran_code: bool | None = None
    base: str | None = None


def qa_step_enabled(project_path: str = ".") -> bool:
    """Return whether the step runs. An unknown setting fails closed."""

    mode = load_config(project_path).get("qa_step", ON)
    if mode not in QA_STEP_MODES:
        raise BacklogOperationError(
            f"config.json qa_step must be one of {', '.join(QA_STEP_MODES)}; "
            f"found {mode!r}."
        )
    return mode == ON


def read_verdict(reply: Any) -> tuple[str, str]:
    """Return the last verdict in an agent's reply, and everything else it said.

    Agents put the verdict before the details, after them, or both, so its
    place decides nothing. A failure without any detail is not one the builder
    can act on, so it counts as no verdict, as does a reply that names none.
    """

    text = reply if isinstance(reply, str) else ""
    verdict, kept = None, []
    for line in text.splitlines():
        said = _bare(line.replace("*", "")).removeprefix("VERDICT:").strip()
        if said in VERDICTS:
            verdict = VERDICTS[said]
        elif said.startswith("QA FAILED:"):  # the finding is on the same line
            verdict = FAILED
            kept.append(line)
        elif said not in CODE_RUN:
            kept.append(line)
    report = "\n".join(kept).strip()
    if len(report) > MAX_REPORT_CHARS:
        report = "(The start is left out.)\n" + report[-MAX_REPORT_CHARS:]
    if verdict is None:
        return UNCLEAR, report or "The QA agent returned no reply."
    if verdict == FAILED and not report:
        return UNCLEAR, "The QA agent reported a failure without a reproduction."
    return verdict, report


def _bare(line: str) -> str:
    """Return a line without the Markdown an agent may put around it."""

    return line.strip(" \t#*_`:.").upper()


def read_code_run(reply: Any) -> bool | None:
    """Return whether the agent says it ran the code, or None if it doesn't say."""

    lines = reply.splitlines() if isinstance(reply, str) else []
    said = (CODE_RUN.get(_bare(line)) for line in reversed(lines))
    return next((ran for ran in said if ran is not None), None)


def _git(*args: str, index: str | None = None) -> bytes:
    env = os.environ | ({"GIT_INDEX_FILE": index} if index else {})
    return subprocess.run(
        ["git", *args], capture_output=True, check=True, timeout=60, env=env
    ).stdout


def snapshot() -> str | None:
    """Keep the project's files as a Git tree, or return None without Git.

    Work that nobody committed yet is part of it, so that a later build is compared
    with what was there and not with the last commit. Neither the index, a branch nor
    a file of the project changes.
    """

    try:
        own = Path(os.fsdecode(_git("rev-parse", "--git-path", "index")).strip())
        with tempfile.TemporaryDirectory() as folder:
            index = str(Path(folder) / "index")
            if own.is_file():  # so that Git hashes only what changed
                shutil.copy2(own, index)
            _git("add", "--all", "--", ".", index=index)
            return _git("write-tree", index=index).decode("ascii").strip()
    except (OSError, subprocess.SubprocessError):
        return None


def describe_change(base: str | None) -> str:
    """Return the project's difference from ``base`` as text for the QA agent."""

    now = snapshot()
    if base is None or now is None:
        return (
            "There is no Git history to compare with. Find the change by reading the "
            "code that meets the requirement."
        )
    scope = ["--", ".", *(f":(exclude){name}" for name in OUTSIDE_THE_WORK)]
    try:
        change = (
            _git("diff", "--no-ext-diff", base, now, *scope)
            .decode("utf-8", "replace")
            .strip()
        )
    except (OSError, subprocess.SubprocessError):
        return "The change could not be listed. Read the code instead."
    if len(change) > MAX_CHANGE_CHARS:
        change = (
            change[:MAX_CHANGE_CHARS]
            + "\n(The change is longer than this. Read the rest in the project.)"
        )
    return change or "No file differs from before the build. Read the code instead."


def qa_order(requirement: str, change: str, builder_reply: Any) -> str:
    """Return the prompt the QA agent receives for one build."""

    summary = builder_reply.strip()[-4000:] if isinstance(builder_reply, str) else ""
    return "\n".join(
        [
            requirement,
            "",
            "The change, compared with the project just before the build:",
            change,
            "",
            "What the building agent said about it. Treat this as a claim to check, "
            "not as evidence:",
            summary or "(nothing)",
            "",
            "Rules:",
            "- Check each acceptance criterion. Try inputs, orders and states that "
            "the builder's own tests leave out.",
            "- Do not change source code or tests. Put scratch files in "
            f"{QA_SANDBOX_DIR}/ and remove them when you finish.",
            "- Do not approve anything and do not record evidence. Never edit files "
            "under .aio-agentic-sdlc/ or the aio-sdlc comments in source files.",
            "- If agentic-qa-kit's skills are available, use them and keep the "
            f"session in {QA_LEDGER_DIR}/. If they are not, work without them.",
            "- If a command is denied, do not look for a way around it. Say what you "
            "could not run.",
            "- Report a failure only for a criterion that is not met, and only with a "
            "reproduction: the exact input or command, what should happen, and what "
            "happens instead.",
            "- Reply in this order. First your report: the reproduction of each "
            "failure, or else what you checked and what you could not check. Then a "
            "line that says only CODE RUN: YES if you ran the code or its tests, or "
            "CODE RUN: NO if you only read them. Then a last line that says only "
            "QA PASSED or QA FAILED.",
        ]
    )


def returned_work(report: str) -> str:
    """Return the work-order lines that send a failed build back."""

    return "\n".join(
        [
            "",
            "A separate QA agent checked your build and could break it:",
            report,
            "",
            "First write a test that fails because of this, then fix the code. If the "
            "report is wrong, change nothing and say why.",
        ]
    )


def _digest_files(paths) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(str(path).encode("utf-8", "surrogateescape"))
        digest.update(
            hashlib.sha256(path.read_bytes()).digest() if path.is_file() else b"-"
        )
    return digest.hexdigest()


def approval_records() -> str:
    """Digest what records a decision: intent, evidence and mapping receipts."""

    digest = _digest_files([Path(INTENTION_DAG_FILE), Path(EVIDENCE_LEDGER_FILE)])
    try:
        receipts = subprocess.run(
            ["git", "grep", "--untracked", "-hI", "-e", "aio-sdlc-mapping-approval:"]
            + ["-e", "aio-sdlc-node:", "--", ".", f":(exclude){QA_SANDBOX_DIR}"],
            capture_output=True,
            timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        receipts = b""
    return digest + hashlib.sha256(receipts).hexdigest()


DECISIONS_FILE = f"{WORKSPACE_DIR}/changes/decisions.json"
ADDED_APPROVALS = "Approvals were added"


def _digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def recorded_approvals() -> Counter[tuple[str, str]]:
    """Return what lets work go on or count as done, as (where, what).

    Moving code with its receipt changes nothing here, and neither does removing it.
    """

    found: Counter[tuple[str, str]] = Counter()
    try:
        content = Path(INTENTION_DAG_FILE).read_text(encoding="utf-8")
        for node in (yaml.safe_load(content) or {}).get("nodes") or []:
            intent = node.get("intent") or {}
            if (intent.get("approval") or {}).get("state") in ("approved", "rejected"):
                found[f"requirement '{node['name']}'", _digest(node)] += 1
    except FileNotFoundError:
        pass
    except (AttributeError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
        found[INTENTION_DAG_FILE, "unreadable"] += 1
    for file in (EVIDENCE_LEDGER_FILE, DECISIONS_FILE):
        try:
            kept = json.loads(Path(file).read_text(encoding="utf-8"))
            for entries in kept.values():
                for entry in entries if isinstance(entries, list) else ():
                    found[file, _digest(entry)] += 1
        except FileNotFoundError:
            pass
        except (AttributeError, OSError, ValueError):
            found[file, "unreadable"] += 1
    try:
        receipts = subprocess.run(
            ["git", "grep", "--untracked", "-hI", "-e", "aio-sdlc-mapping-approval:"]
            + ["--", ".", f":(exclude){WORKSPACE_DIR}", f":(exclude){QA_SANDBOX_DIR}"],
            capture_output=True,
            timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        receipts = b""
    for line in receipts.decode("utf-8", "replace").splitlines():
        found["a mapping approval in the source code", line.strip()] += 1
    return found


def added_approvals(before: Counter[tuple[str, str]]) -> str | None:
    """Return the blocker for what was approved since ``before``, if anything was.

    It doesn't say who did it: a person can use the command line during a build.
    """

    added = sorted({where for where, _what in recorded_approvals() - before})
    if not added:
        return None
    return (
        f"{ADDED_APPROVALS}: while the agents worked, this was added or changed: "
        f"{'; '.join(added)}. If you did that yourself, go on. If not, undo it "
        "first, because it counts from now on. `git diff` shows it."
    )


def _qa_ledger() -> str:
    root = Path(QA_LEDGER_DIR)
    return _digest_files(sorted(p for p in root.rglob("*") if p.is_file()))


# aio-sdlc-mapping-approval: {"candidate_reality_id":"6b7136f5-dc0e-5551-9b35-2a3cb951e43e","identity_approval":{"approved_at":"2026-12-24T22:09:13.864133+00:00","approved_by":"Felix","candidate_reality_id":"6b7136f5-dc0e-5551-9b35-2a3cb951e43e","evidence_digest":"b5967550e9bc51fd88e09c82fbb2cad89799f92bf91b5b461d7cf43482fb9f35","intent_id":"7657a312-1f10-53c0-9846-5908c803f7d1","rationale":"check_build gives the QA agent its order, reads its verdict and checks that it changed no approval record. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/qa_step.py","source_sha256":"722dc5e482385a2d50daf8403c2851e826c4e97c33206d985bad49ffb952db0d","symbol_kind":"function","symbol_name":"check_build","symbol_sha256":"fd2c8c971e4578f6a8ccfe76a3ad61697034fce826b34a6ac719f41e3c0adc86"},"intent_id":"7657a312-1f10-53c0-9846-5908c803f7d1","maintenance_approval":{"approved_at":"2026-12-25T02:04:19.939233+00:00","approved_by":"Felix","evidence_digest":"c89a78cab57533c55cc3e12eba2d5bddef8bdec3b1ec1a18a59cd69a703e1494","rationale":"check_build now also keeps the commit it compared with; it is still the QA step. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"db00fd1976a4cff8e003f2f75c50217302413fd312aaa5299d12ec1e6423385f"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/qa_step.py","source_sha256":"8683016ec542ece6222e0683d447bc122404b3b3dc50634e65666baaad4873af","symbol_kind":"function","symbol_name":"check_build","symbol_sha256":"8b57e0719ff1bde4f691663ffb34bbfff317f6ff44502410c4c612075ed25812"}
# aio-sdlc-node: 7657a312-1f10-53c0-9846-5908c803f7d1
async def check_build(
    requirement: str, base: str | None, builder_reply: Any, run_agent: Any
) -> QAResult:
    """Have a separate agent check one build. Never raises for its failure."""

    records, ledger = approval_records(), _qa_ledger()
    order = qa_order(requirement, describe_change(base), builder_reply)
    ran_code = None
    try:
        reply = await run_agent(QA_INSTRUCTIONS, order)
        verdict, report = read_verdict(reply)
        ran_code = read_code_run(reply)
    except Exception as error:  # the build stands; only its check is missing
        verdict, report = UNCLEAR, f"The QA agent did not finish: {error}"
    if approval_records() != records:
        verdict = OVERSTEPPED
        report = (
            "The Intention DAG, the evidence ledger or a mapping receipt changed "
            "while the QA agent ran. Review that change before anything else.\n\n"
            + report
        )
    return QAResult(
        verdict,
        report,
        ledger_kept=_qa_ledger() != ledger,
        ran_code=ran_code,
        base=base,
    )


def needs_new_check(record: dict[str, Any] | None) -> bool:
    """Return whether the last check left a build without a usable verdict."""

    return bool(record) and record["verdict"] in (UNCLEAR, OVERSTEPPED)


def qa_record(result: QAResult, returns: int) -> dict[str, Any]:
    """Return what the backlog keeps about the last check of a task."""

    return {
        "verdict": result.verdict,
        "report": result.report,
        "returned_to_builder": returns,
        "evidence_ledger": QA_LEDGER_DIR if result.ledger_kept else None,
        "changed_files": result.changed_files,
        "ran_code": result.ran_code,
        "base": result.base,
    }


def describe_qa(record: dict[str, Any]) -> str:
    """Return the check as plain sentences for a person."""

    opening = {
        PASSED: "A separate QA agent looked for a failure and found none.",
        FAILED: "A separate QA agent can still break the work.",
        UNCLEAR: "The QA agent gave no verdict.",
        OVERSTEPPED: "The QA agent changed approval records, which it may not do.",
    }[record["verdict"]]
    if record["verdict"] in (PASSED, FAILED):
        opening += {
            True: " It says it ran the code or its tests.",
            False: " It only read the code and ran nothing.",
            None: " It did not say whether it ran the code.",
        }[record.get("ran_code")]
    returns = record["returned_to_builder"]
    if returns:
        times = "once" if returns == 1 else f"{returns} times"
        opening += f" The work went back to the builder {times}."
    if record["evidence_ledger"]:
        opening += f" Its evidence ledger is in {record['evidence_ledger']}/."
    else:
        opening += " No evidence ledger was kept: agentic-qa-kit was not used."
    if record["changed_files"]:
        opening += " Project files changed while it ran: review them."
    return opening
