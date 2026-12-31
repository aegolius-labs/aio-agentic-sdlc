# aio-sdlc-mapping-approval: {"candidate_reality_id":"9d490c4f-a918-59d6-9ba9-e7ddf1254361","identity_approval":{"approved_at":"2026-12-31T03:35:52.007730+00:00","approved_by":"Felix","candidate_reality_id":"9d490c4f-a918-59d6-9ba9-e7ddf1254361","evidence_digest":"d969950ee9539abe8c92d5da67b928290464cab9e3980816af2b2d9907873f78","intent_id":"e135a0ee-0122-434b-9a3e-baf44d47efa6","rationale":"seen_requirement.py makes the code and the text that comes before an approval. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/seen_requirement.py","source_sha256":"9a6c9b81221c6177ced52e1dcd45820a305dedd68de91c41524491455bd42ad5","symbol_kind":"module","symbol_name":"seen_requirement.py","symbol_sha256":"9a6c9b81221c6177ced52e1dcd45820a305dedd68de91c41524491455bd42ad5"},"intent_id":"e135a0ee-0122-434b-9a3e-baf44d47efa6","maintenance_approval":{"approved_at":"2026-12-31T05:26:49.496191+00:00","approved_by":"Felix","evidence_digest":"8cd97ab46588ca48639898103872e2401bef8bbde3c78a06cd73e160a1ac7be1","rationale":"Only the wording around the printed text changed. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"114982740292a611a807e6961c4763b63e4e5478a95be2bd9894ac2b2a833145"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/seen_requirement.py","source_sha256":"44ba1363d14b9764eb7f50bf976a3c316b1401a5f8c161323c68df2601d7a665","symbol_kind":"module","symbol_name":"seen_requirement.py","symbol_sha256":"44ba1363d14b9764eb7f50bf976a3c316b1401a5f8c161323c68df2601d7a665"}
# aio-sdlc-node: e135a0ee-0122-434b-9a3e-baf44d47efa6
"""An approval covers the text a person saw, so the text comes before the approval.

An agent told to "mark them approved" recorded approvals of requirements that the
person had never seen. So the first `dag-tool intent decide --state approved` records
nothing. It prints the requirement with a code for exactly this text, and only a call
with that code records the approval. A user interface that shows the requirement gets
the code from the project view.

An agent can still pass the code without showing anything. No tool can know what a
person saw. But it can no longer approve a text without having it in front of it.
"""

from __future__ import annotations

import hashlib
import json

from aio_agentic_sdlc.dag_models import Node
from aio_agentic_sdlc.intent_ir import AmbiguityStatus
from aio_agentic_sdlc.intent_scoring import describe_scoring
from aio_agentic_sdlc.intent_store import ANSWERED

CODE_LENGTH = 8
RULE = "-" * 40


def seen_code(node: Node) -> str:
    """Return the code of what a person decides on. Any change to it changes the code."""

    intent = node.intent.model_dump(
        mode="json", exclude={"approval", "generator_version", "responsible_agent"}
    )
    text = json.dumps([node.name, node.description, intent], sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:CODE_LENGTH]


def late_answers(node: Node) -> list[str]:
    """Return the answers given since the requirement itself was last written."""

    late = []
    for revision in reversed(node.intent.revision_history):
        if ANSWERED not in revision.summary:
            break
        late.append(revision.summary.partition(ANSWERED)[2])
    return late[::-1]


def requirement_text(node: Node) -> str:
    """Render what a person decides on, without history or identifiers."""

    intent = node.intent
    lines = [node.name]
    if node.description:
        lines.append(node.description)
    lines += ["", "Asked for:", *(f"- {item.statement}" for item in intent.provenance)]
    lines += ["", "It is done when:"]
    lines += [f"- {item.statement}" for item in intent.acceptance_criteria]
    if intent.assumptions:
        lines += ["", "Assumed, not asked:", *(f"- {a}" for a in intent.assumptions)]
    answered = [a for a in intent.ambiguities if a.status == AmbiguityStatus.RESOLVED]
    if answered:
        lines += ["", "Answered:"]
        lines += [f"- {a.question} {a.resolution or ''}".rstrip() for a in answered]
    if intent.scoring:
        lines += ["", describe_scoring(intent)]
    return "\n".join(lines)


def ask_first(node: Node, given: str | None) -> str:
    """Render what to show the person before their approval can be recorded."""

    lines = ["Nothing was recorded yet. An approval covers only what the person saw."]
    if given is not None:
        lines = [f"Nothing was recorded: {given} is not the code of this text."]
    lines += ["", RULE, requirement_text(node), RULE, ""]
    if late := late_answers(node):
        lines += [
            "Answered after the requirement was last written. If the answer adds a "
            "rule that 'It is done when' doesn't have, revise the requirement first "
            "with `dag-tool intent revise`:",
            *(f"- {answer}" for answer in late),
            "",
        ]
    lines += [
        "Put the text between the lines in your reply, word for word. The person "
        "can't see this output. Then ask for their yes to it and for the name to "
        "record. Never take the name from Git, an account or an email address. A yes "
        "from before they saw this text doesn't count, and neither does a name alone. "
        "A yes needs no reason, so don't ask for one. After their yes, run the command "
        "again with the name as --decided-by, their reason as --rationale if they gave "
        f"one, and --seen {seen_code(node)}",
    ]
    return "\n".join(lines)
