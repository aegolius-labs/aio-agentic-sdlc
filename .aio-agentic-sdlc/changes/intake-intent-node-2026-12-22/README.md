# Intake records Intention nodes, 2026-12-22

Builds the first ROADMAP M4 outcome on SDLC Intake Agent (`22822d50`): Intake
turns a stated want into a reviewable Intention node.

## What was missing

- The Intake role asked for a complete Intent IR payload but never listed its
  fields. The 2026-11-08 benchmark showed that a model without the list
  invents its own shape.
- No instruction said who records the node or how the person approves it, so
  an ideation request could end at a PRD that never reached the diff.
- `create_intent_node` accepted a payload that was already approved, so an
  agent could skip the approval gate.

## Decisions made on the owner's instruction

Revision 4 of the node and its triage classification name Felix as approver
under his 2026-12-22 instruction to go with Claude's recommendations
(`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`). He didn't review
either one individually.

## Not covered

No model ran. The tests show that the instructions match the tools, not how
well an agent follows them.
