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
) -> int:
    """Create or revise one node's Intent IR without rewriting audit history.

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
                    "and append one entry"
                )
            if proposed_history[-1].revision != current_revision + 1:
                raise IntentStoreError(
                    f"next Intent IR revision must be {current_revision + 1}"
                )

        manager.update_node(node_id, intent=intent)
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
            summary=f"{answered_by.strip()} answered: {question} {answer.strip()}",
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
