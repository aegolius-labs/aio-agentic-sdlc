# aio-sdlc-mapping-approval: {"approved_at":"2026-12-31T04:51:08.570735+00:00","approved_by":"Felix","candidate_reality_id":"7a2f42c7-2898-50a2-af6f-0626cbde03dc","evidence_digest":"c99b311e4745e7117f82abfe0ac59a740453b56d60c51599b55f0b387293bff1","intent_id":"7ea9143c-1713-41c8-93e7-987e986315fb","rationale":"intent_revision.py makes the next revision from only what changed. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/intent_revision.py","source_sha256":"9a870ed11620f4a3675ef071b5e022f0f55b20171595f47f88f53917e87a5e21","symbol_kind":"module","symbol_name":"intent_revision.py","symbol_sha256":"9a870ed11620f4a3675ef071b5e022f0f55b20171595f47f88f53917e87a5e21"}
# aio-sdlc-node: 7ea9143c-1713-41c8-93e7-987e986315fb
"""Change some texts of a requirement and leave the bookkeeping to the framework.

An agent that adds one check with `dag-tool intent set` has to write the whole payload
again, with its history. In a trial every agent got that wrong at least once, and one
made up a time. Here it says only what changes.
"""

from __future__ import annotations

from datetime import datetime

from aio_agentic_sdlc.intent_ir import (
    AcceptanceCriterion,
    Approval,
    ApprovalState,
    IntentIR,
    IntentRevision,
    Provenance,
    ProvenanceType,
)


class IntentRevisionError(ValueError):
    """The change doesn't fit the requirement as it is."""


def _known(kind: str, wanted: list[str], present: list[str]) -> None:
    if missing := [text for text in wanted if text not in present]:
        raise IntentRevisionError(
            f"no {kind} {missing[0]!r}. There is: "
            + ("; ".join(repr(text) for text in present) or "none")
        )


def revised_intent(
    intent: IntentIR,
    *,
    summary: str,
    at: datetime,
    generator_version: str,
    add_checks: tuple[str, ...] = (),
    change_checks: tuple[tuple[str, str], ...] = (),
    remove_checks: tuple[str, ...] = (),
    add_assumptions: tuple[str, ...] = (),
    remove_assumptions: tuple[str, ...] = (),
    words: str | None = None,
) -> IntentIR:
    """Return the next revision, which a person still has to approve.

    A check with a new text gets a new id, so evidence for the old text never counts
    for the new one.
    """

    if len(changed := dict(change_checks)) != len(change_checks):
        raise IntentRevisionError("change each check only once")
    ids = [check.id for check in intent.acceptance_criteria]
    _known("check", [*changed, *remove_checks], ids)
    _known("assumption", list(remove_assumptions), intent.assumptions)
    if both := set(changed) & set(remove_checks):
        raise IntentRevisionError(f"{min(both)} can't be both changed and removed")

    number = intent.revision_history[-1].revision + 1
    fresh = 0

    def check(text: str) -> AcceptanceCriterion:
        nonlocal fresh
        fresh += 1
        name = f"R{number}-AC{fresh}"
        return AcceptanceCriterion(
            id=name, statement=text, required_evidence=[f"test:{name.lower()}"]
        )

    checks = [
        check(changed[old.id]) if old.id in changed else old
        for old in intent.acceptance_criteria
        if old.id not in remove_checks
    ]
    checks += [check(text) for text in add_checks]
    if not checks:
        raise IntentRevisionError("a requirement needs at least one check")
    said = []
    if words:
        said = [
            Provenance(
                source_type=ProvenanceType.HUMAN_STATEMENT,
                reference=f"revision {number}, {at.isoformat()}",
                statement=words,
            )
        ]
    revision = IntentRevision(
        revision=number,
        recorded_at=at,
        actor=intent.responsible_agent,
        generator_version=generator_version,
        summary=summary,
    )
    kept = [a for a in intent.assumptions if a not in remove_assumptions]
    changes = {
        "provenance": [*intent.provenance, *said],
        "assumptions": [*kept, *add_assumptions],
        "acceptance_criteria": checks,
        "revision_history": [*intent.revision_history, revision],
        "generator_version": generator_version,
        "approval": Approval(state=ApprovalState.REVIEW_REQUIRED),
    }
    return IntentIR.model_validate(intent.model_copy(update=changes).model_dump())
