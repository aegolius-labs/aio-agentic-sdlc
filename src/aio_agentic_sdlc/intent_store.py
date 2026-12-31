"""Serialized, optimistic updates for Intent IR in canonical DAG files."""

import os
from datetime import datetime
from pathlib import Path

from .dag_models import Metadata, Node
from .dag_store import mutate_dag_file
from .intent_ir import (
    AmbiguityStatus,
    Approval,
    ApprovalState,
    IntentIR,
    IntentRevision,
    Provenance,
    ProvenanceType,
)
from .workspace import WORKSPACE_DIR

# The only states a person records through ``decide_intent_file``. Moving
# intent back to draft or review is a revision of its content, made with
# ``update_intent_file``.
DECISION_STATES = (ApprovalState.APPROVED, ApprovalState.REJECTED)


class IntentStoreError(ValueError):
    """Raised for an expected optimistic Intent IR mutation rejection."""


def initial_dag_metadata(
    filepath: str | Path, dag_name: str | None = None
) -> Metadata | None:
    """Return the metadata for a missing Intention DAG, or None when it exists."""

    if os.path.lexists(filepath):
        return None
    dag_path = Path(os.path.abspath(filepath))
    if not dag_path.parent.is_dir():
        raise IntentStoreError(
            f"Directory does not exist: {dag_path.parent}. Run `aio-sdlc init` first."
        )
    default_name = (
        dag_path.parent.parent.name
        if dag_path.parent.name == WORKSPACE_DIR
        else dag_path.stem
    )
    return Metadata(name=dag_name or default_name, version="1.0.0")


def create_intent_node_file(
    filepath: str | Path,
    node: Node,
    *,
    create_with: Metadata | None = None,
) -> int:
    """Atomically create one canonical DAG node with validated Intent IR.

    With ``create_with``, a missing Intention DAG is created holding only
    this node, so a fresh project needs no hand-written DAG skeleton.
    """
    if node.intent is None:
        raise IntentStoreError("canonical intent node creation requires Intent IR")
    if (
        len(node.intent.revision_history) != 1
        or node.intent.revision_history[0].revision != 1
    ):
        raise IntentStoreError(
            "new canonical intent node must contain exactly revision 1"
        )
    if node.intent.approval.state in DECISION_STATES:
        raise IntentStoreError(
            "a new intent node must be review_required or draft; a person "
            "decides it afterwards with `dag-tool intent decide`"
        )

    def create(manager):
        manager.add_node(node)
        return node.intent.revision_history[-1].revision

    return mutate_dag_file(filepath, create, create_with=create_with)


def update_intent_file(
    filepath: str | Path,
    node_id: str,
    intent: IntentIR,
    *,
    expected_revision: int,
    description: str | None = None,
) -> int:
    """Create or revise one node's Intent IR without rewriting audit history.

    A new description can go with it, unless the node is approved.

    A revision never carries a decision. An approval covers only the version
    the person saw, and only ``decide_intent_file`` records one.
    """
    if expected_revision < 0:
        raise IntentStoreError("expected_revision must be zero or greater")
    if intent.approval.state in DECISION_STATES:
        raise IntentStoreError(
            f"a revision can't be saved as {intent.approval.state.value}: it needs a "
            "new decision. Save it as review_required, then record the person's "
            "decision with `dag-tool intent decide`"
        )

    def update(manager):
        node = manager.get_node(node_id)
        current = node.intent
        current_revision = current.revision_history[-1].revision if current else 0
        if current_revision != expected_revision:
            raise IntentStoreError(
                f"stale Intent IR revision for node {node_id}: "
                f"expected {expected_revision}, found {current_revision}"
            )

        if current is None:
            if (
                len(intent.revision_history) != 1
                or intent.revision_history[0].revision != 1
            ):
                raise IntentStoreError("new Intent IR must contain exactly revision 1")
        else:
            existing_history = current.revision_history
            proposed_history = intent.revision_history
            if (
                len(proposed_history) != len(existing_history) + 1
                or proposed_history[:-1] != existing_history
            ):
                raise IntentStoreError(
                    "Intent IR revision must preserve existing revision history "
                    "and append one entry. `dag-tool intent revise` does that for you"
                )
            if proposed_history[-1].revision != current_revision + 1:
                raise IntentStoreError(
                    f"next Intent IR revision must be {current_revision + 1}"
                )

        manager.update_node(node_id, intent=intent, description=description)
        return intent.revision_history[-1].revision

    return mutate_dag_file(filepath, update)


def decide_intent_file(
    filepath: str | Path,
    node_id: str,
    *,
    state: ApprovalState,
    decided_by: str,
    decided_at: datetime,
    rationale: str,
    expected_revision: int,
    generator_version: str,
) -> int:
    """Record a person's approval or rejection as one appended revision.

    The intent content is unchanged. Only the approval and the revision
    history move, under the same optimistic revision check as any edit.
    """
    state = ApprovalState(state)
    if state not in DECISION_STATES:
        raise IntentStoreError("an intent decision is either approved or rejected")

    def decide(manager):
        node = manager.get_node(node_id)
        current = node.intent
        if current is None:
            raise IntentStoreError(f"node {node_id} has no Intent IR to decide on")
        current_revision = current.revision_history[-1].revision
        if current_revision != expected_revision:
            raise IntentStoreError(
                f"stale Intent IR revision for node {node_id}: "
                f"expected {expected_revision}, found {current_revision}"
            )
        if current.approval.state == state:
            raise IntentStoreError(
                f"intent for node {node_id} is already {state.value}"
            )
        if state == ApprovalState.APPROVED:
            refuse_open_questions(node)
        revision = IntentRevision(
            revision=current_revision + 1,
            recorded_at=decided_at,
            actor=decided_by,
            generator_version=generator_version,
            summary=f"{state.value.capitalize()} by {decided_by}: {rationale}",
        )
        decided = current.model_copy(
            update={
                "revision_history": [*current.revision_history, revision],
                "generator_version": generator_version,
                "approval": Approval(
                    state=state,
                    approved_by=decided_by,
                    approved_at=decided_at,
                    rationale=rationale,
                ),
            }
        )
        manager.update_node(
            node_id, intent=IntentIR.model_validate(decided.model_dump())
        )
        return revision.revision

    return mutate_dag_file(filepath, decide)


def refuse_open_questions(node: Node) -> None:
    """Refuse to approve what still asks the person something."""

    waiting = [
        f"\n- {item.question}"
        for item in node.intent.ambiguities
        if item.status == AmbiguityStatus.OPEN
    ]
    if waiting:
        raise IntentStoreError(
            f"'{node.name}' can't be approved while it has open questions. Show the "
            "person the requirement and these questions, record each answer with "
            "`dag-tool intent answer`, and then ask for their decision:"
            + "".join(waiting)
        )


def answer_question_file(
    filepath: str | Path,
    node_id: str,
    *,
    question: str,
    answer: str,
    answered_by: str,
    answered_at: datetime,
    expected_revision: int,
    generator_version: str,
) -> int:
    """Record a person's answer to one open question as one appended revision.

    Nothing else changes, and nothing is approved. A decided requirement is
    refused: its answer would change what the person decided on.
    """

    if not answer.strip() or not answered_by.strip():
        raise IntentStoreError("an answer needs its words and the person who gave it")

    def resolve(manager):
        node = manager.get_node(node_id)
        current = node.intent
        if current is None:
            raise IntentStoreError(f"node {node_id} has no Intent IR to answer")
        found = current.revision_history[-1].revision
        if found != expected_revision:
            raise IntentStoreError(
                f"stale Intent IR revision for node {node_id}: "
                f"expected {expected_revision}, found {found}"
            )
        if current.approval.state in DECISION_STATES:
            raise IntentStoreError(
                f"intent for node {node_id} is already {current.approval.state.value}. "
                "Set it back to review_required with `dag-tool intent set` first, "
                "because an answer can change what was decided"
            )
        waiting = [
            a.question for a in current.ambiguities if a.status == AmbiguityStatus.OPEN
        ]
        if question not in waiting:
            listed = "".join(f"\n- {text}" for text in waiting) or " none"
            raise IntentStoreError(
                f"node {node_id} has no such open question. Open questions:{listed}"
            )
        # Two open questions with one text are one question.
        ambiguities = [
            (
                a.model_copy(
                    update={
                        "status": AmbiguityStatus.RESOLVED,
                        "resolution": answer.strip(),
                    }
                )
                if a.question == question and a.status == AmbiguityStatus.OPEN
                else a
            )
            for a in current.ambiguities
        ]
        revision = IntentRevision(
            revision=found + 1,
            recorded_at=answered_at,
            actor=answered_by.strip(),
            generator_version=generator_version,
            summary=f"{answered_by.strip()}{ANSWERED}{question} {answer.strip()}",
        )
        answered = current.model_copy(
            update={
                "ambiguities": ambiguities,
                "revision_history": [*current.revision_history, revision],
                "generator_version": generator_version,
            }
        )
        manager.update_node(
            node_id, intent=IntentIR.model_validate(answered.model_dump())
        )
        return revision.revision

    return mutate_dag_file(filepath, resolve)


ANSWERED = " answered: "
_CHANGE_ASKED = " asked for a change: "


def requested_changes(intent: IntentIR | None) -> list[str]:
    """Return the changes a person asked for that no revision has worked in yet."""

    if intent is None or intent.approval.state != ApprovalState.DRAFT:
        return []
    asked = []
    for revision in reversed(intent.revision_history):
        _, mark, words = revision.summary.partition(_CHANGE_ASKED)
        if not mark:
            break
        asked.insert(0, words)
    return asked


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-31T01:40:26.150830+00:00","approved_by":"Felix","candidate_reality_id":"1b323f67-7749-5451-ad25-bed01a393aed","evidence_digest":"f4227729eaca47cdbcdca602a85d7054343155766c815b24728e9ff1a8eee687","intent_id":"42c15e4f-0378-42de-8833-95b8bab9101d","rationale":"request_change_file records the person's words and takes the approval back; plan has the agent rewrite. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/intent_store.py","source_sha256":"b1fc68c51497500f0f284ad1c03c87f309cc51252892a4f3e6d7beb8be02088c","symbol_kind":"function","symbol_name":"request_change_file","symbol_sha256":"00fe7462444d0508f081803ab540ecbe88f49afdf378b4d63248aaa2823817b1"}
# aio-sdlc-node: 42c15e4f-0378-42de-8833-95b8bab9101d
def request_change_file(
    filepath: str | Path,
    node_id: str,
    *,
    change: str,
    requested_by: str,
    requested_at: datetime,
    expected_revision: int,
    generator_version: str,
) -> int:
    """Record in a person's words what a requirement should say instead.

    The words become provenance, and the requirement goes back to draft until
    someone revises it. An approval or rejection no longer holds: the person has
    just said that they want something else. Nothing rewrites the criteria here.
    """

    change, requested_by = " ".join(change.split()), requested_by.strip()
    if not change or not requested_by:
        raise IntentStoreError("a change needs its words and the person who wants it")

    def request(manager):
        node = manager.get_node(node_id)
        current = node.intent
        if current is None:
            raise IntentStoreError(f"node {node_id} has no Intent IR to change")
        found = current.revision_history[-1].revision
        if found != expected_revision:
            raise IntentStoreError(
                f"stale Intent IR revision for node {node_id}: "
                f"expected {expected_revision}, found {found}"
            )
        said = Provenance(
            source_type=ProvenanceType.HUMAN_STATEMENT,
            reference=f"{requested_by}, {requested_at.isoformat()}",
            statement=change,
        )
        revision = IntentRevision(
            revision=found + 1,
            recorded_at=requested_at,
            actor=requested_by,
            generator_version=generator_version,
            summary=f"{requested_by}{_CHANGE_ASKED}{change}",
        )
        changed = current.model_copy(
            update={
                "provenance": [*current.provenance, said],
                "revision_history": [*current.revision_history, revision],
                "generator_version": generator_version,
                "approval": Approval(state=ApprovalState.DRAFT),
            }
        )
        manager.update_node(
            node_id, intent=IntentIR.model_validate(changed.model_dump())
        )
        return revision.revision

    return mutate_dag_file(filepath, request)
