"""Impact and effort that a person approves with the requirement.

The scoring engine orders the backlog by impact and effort. Both are judgments
about the requirement, so they belong to its Intent IR and are approved with it,
not typed into tasks afterwards (owner direction, 2026-11-11). A requirement
without them stays valid: its tasks keep the diff's fixed values, and the review
of that requirement says so.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ScoringInputs(BaseModel):
    """The two numbers the scoring engine takes, on the backlog's 1 to 5 scale."""

    model_config = ConfigDict(extra="forbid", strict=True)

    impact: int = Field(ge=1, le=5)
    effort: int = Field(ge=1, le=5)


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-24T22:09:10.538277+00:00","approved_by":"Felix","candidate_reality_id":"f7a7e719-45e7-5d87-ac22-f64b875fdf69","evidence_digest":"c211f729b22d286030dd70a666a1614bce1c1bc8cfad14a0227ba0f09675f3a6","intent_id":"25780500-4ed1-53f5-b437-8789b6b0a471","rationale":"score_task gives a task the impact and effort of the requirement it was cut from, which is what this node is for. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/intent_scoring.py","source_sha256":"068c8cc1a6597e54cc27a290a6b5a163a5ca1cdaf48870bacd63e3c76d17cc73","symbol_kind":"function","symbol_name":"score_task","symbol_sha256":"78964e94616f37d664f2657b1cf176bbd5d2331f1e90c4683e12cfcdc17c5328"}
# aio-sdlc-node: 25780500-4ed1-53f5-b437-8789b6b0a471
def score_task(task: dict[str, Any], node: Any) -> dict[str, Any]:
    """Give one diff task its requirement's numbers, if it has them."""

    scoring = node.intent.scoring if node.intent is not None else None
    if scoring is not None:
        task.update({"impact": scoring.impact, "effort": scoring.effort})
    return task


def describe_scoring(intent: Any) -> str:
    """Return the review line that shows the numbers or that they are missing."""

    if intent.scoring is None:
        return (
            "Scoring: missing. Its tasks use fixed values until impact and effort "
            "(1 to 5) are approved with the requirement."
        )
    return f"Scoring: impact {intent.scoring.impact}, effort {intent.scoring.effort}"
