"""Built Code Check: may code that does this already exist?

A person who approves a requirement is told whether any code looks like it. When
none does, their one yes also confirms that it isn't built yet, and it can be
built. In every other case only the approval is recorded and they are asked
separately, because an absent match alone proves nothing.

The check is wider than reconciliation, which matches the exact name and type.
Here the words of the name are enough, whatever the type, since a false match only
costs the person one more question.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Node, NodeType
from aio_agentic_sdlc.dag_store import dag_file_lock, guarded_dag_path
from aio_agentic_sdlc.drift_triage import (
    DriftClassification,
    DriftTriageEngine,
    default_decisions_file,
    record_triage_decision,
)
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    EvidenceEvaluator,
    load_evidence_ledger,
)
from aio_agentic_sdlc.intent_ir import ApprovalState
from aio_agentic_sdlc.intent_store import IntentStoreError, decide_intent_file
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator, unread_languages
from aio_agentic_sdlc.reconciliation import normalize_node_name
from aio_agentic_sdlc.workspace import (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    WORKSPACE_DIR,
)

# What the code reader emits. Nothing it returns could show another type.
_READABLE = (NodeType.COMPONENT, NodeType.MODULE, NodeType.ENTITY, NodeType.AGENT)
_SMALL_WORDS = frozenset(
    "a an and as at be by for from in into is it its my of on or our that the their "
    "this to with your".split()
)
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[^\W\d_A-Z]+|\d+")


@dataclass(frozen=True)
class BuiltCode:
    """What the code shows about one requirement."""

    names: tuple[str, ...] = ()
    unknown: str | None = None

    @property
    def absent(self) -> bool:
        """Whether nothing in the code looks like the requirement."""

        return not self.names and self.unknown is None


def _words(name: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(name)} - _SMALL_WORDS


def _alike(first: str, second: str) -> bool:
    """Whether two words share a stem, such as print and printer."""

    short, long = sorted((first, second), key=len)
    if len(short) < 3:
        return short == long
    kept = len(short) if len(short) < 6 else len(short) - 2
    return long.startswith(short[:kept])


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-30T16:52:54.215661+00:00","approved_by":"Felix","candidate_reality_id":"403d70ab-edf6-5dd3-9d22-faeab13960c6","evidence_digest":"0797b00e5f6b51132fb163572f42a7c63302b92e676d9c0a21d7529f074b4990","intent_id":"d26af797-7b47-4aff-84a3-cf0bc631ad78","rationale":"built_code_check decides whether any code looks like a requirement; the rest of its module acts on the answer. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/built_code.py","source_sha256":"72aad299cc6867799b6cca0916626c9d1f21d8071257f82df581e0b914f7ed67","symbol_kind":"function","symbol_name":"built_code_check","symbol_sha256":"5f521fe1d46491d1f4954a5584d4fc5ddff1e77abe92e5e41efa70795091581e"}
# aio-sdlc-node: d26af797-7b47-4aff-84a3-cf0bc631ad78
def built_code_check(
    node: Node, intention: DAGManager, reality: DAGManager, unread: Iterable[str] = ()
) -> BuiltCode:
    """Return the code that may already do what the requirement says."""

    requirements = {str(UUID(node_id)) for node_id in intention.nodes}
    observed = {str(UUID(node_id)): n for node_id, n in reality.nodes.items()}
    if (linked := observed.get(str(UUID(node.id)))) is not None:
        return BuiltCode((linked.name,))
    wanted, exact = _words(node.name), normalize_node_name(node.name)
    names = sorted(
        {
            code.name
            for code_id, code in observed.items()
            # Code that belongs to another requirement was already decided on.
            if code_id not in requirements
            and code.type != NodeType.SYSTEM
            and (
                normalize_node_name(code.name) == exact
                or (
                    wanted
                    and all(
                        any(_alike(w, c) for c in _words(code.name)) for w in wanted
                    )
                )
            )
        }
    )
    if names:
        return BuiltCode(tuple(names))
    if unread := sorted(unread):
        return BuiltCode(unknown=f"code in {', '.join(unread)} isn't read yet")
    if node.type not in _READABLE:
        return BuiltCode(unknown=f"the code can't show a {node.type.value}")
    if not wanted:
        return BuiltCode(unknown="its name has no word to look for")
    return BuiltCode()


def _project_of(intention_file: str | Path) -> Path:
    root = Path(intention_file).absolute().parent.parent
    if Path(intention_file).absolute() != root / INTENTION_DAG_FILE:
        raise IntentStoreError(f"the requirement must be in {INTENTION_DAG_FILE}")
    return root


def read_code(root: Path, *, save: bool = False) -> DAGManager:
    """Read the project's code as it is now, and keep that if asked to."""

    target = root / REALITY_DAG_FILE
    name = root.name
    if target.is_file():
        known = DAGManager.load(str(target)).nodes.values()
        name = next((n.name for n in known if n.type == NodeType.SYSTEM), name)
    reality = RealityDAGGenerator(root_dir=str(root), system_name=name).generate()
    if save:
        with dag_file_lock(str(target)) as guarded:
            reality.save(str(guarded_dag_path(guarded)))
    return reality


def find_built_code(intention_file: str | Path, node_id: str) -> BuiltCode:
    """Look for a requirement in the code as it is now. Writes nothing."""

    root = _project_of(intention_file)
    intention = DAGManager.load(str(intention_file))
    return built_code_check(
        intention.get_node(node_id), intention, read_code(root), unread_languages(root)
    )


def approve_unbuilt(
    intention_file: str | Path,
    node_id: str,
    *,
    decided_by: str,
    decided_at: datetime,
    rationale: str,
    expected_revision: int,
    generator_version: str,
) -> tuple[int, BuiltCode]:
    """Record one yes: the approval, and that nothing implements it yet.

    The code is read again first. The second record is made only if nothing in it
    looks like the requirement. Otherwise the approval stands alone.
    """

    root = _project_of(intention_file)
    reality = read_code(root, save=True)
    revision = decide_intent_file(
        intention_file,
        node_id,
        state=ApprovalState.APPROVED,
        decided_by=decided_by,
        decided_at=decided_at,
        rationale=rationale,
        expected_revision=expected_revision,
        generator_version=generator_version,
    )
    intention = DAGManager.load(str(intention_file))
    node = intention.get_node(node_id)
    found = built_code_check(node, intention, reality, unread_languages(root))
    if not found.absent:
        return revision, found
    evidence = EvidenceEvaluator(
        load_evidence_ledger(root / EVIDENCE_LEDGER_FILE), project_root=root
    )
    engine = DriftTriageEngine(intention, reality, evidence=evidence)
    try:
        record_triage_decision(
            engine,
            default_decisions_file(root / WORKSPACE_DIR),
            subject_key=f"intent:{UUID(node.id)}",
            classification=DriftClassification.MISSING_IMPLEMENTATION,
            rationale=(
                f"One yes by {decided_by} approved revision {expected_revision} and "
                "confirmed that it isn't built yet. The code was read for that "
                "answer, and nothing in it looks like this requirement."
            ),
            evidence=[
                REALITY_DAG_FILE,
                f"{INTENTION_DAG_FILE}, revision {revision} of {UUID(node.id)}",
            ],
            decided_by=decided_by,
            decided_at=decided_at,
        )
    except (OSError, ValueError) as error:
        return revision, BuiltCode(unknown=f"that could not be recorded ({error})")
    return revision, found
