# Agent definitions match the intent-first workflow, 2026-12-22

Closes the ROADMAP M2 item on the Architect (`07e7e16c`), Implementer
(`48295997`) and Intake (`22822d50`) nodes.

## What was wrong

- `.agents/agents/` had drifted from the shared role text that Codex uses. Its
  tools were named `mcp_agentic_backlog_*`, which no server provides.
- The Architect was told to add backlog tasks, so its work skipped the diff.
- The three nodes held one mechanically copied criterion each, naming steps the
  workflow no longer has. Mapping alone would have marked the first two done.

## Decisions made on the owner's instruction

Each record names Felix as approver under his 2026-12-22 instruction to go with
Claude's recommendations (`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`).
He didn't review any of them individually.

- Architect and Implementer revision 4, and Intake revision 6: new criteria that
  name their evidence.
- The mapping of each node to its agent definition, and one refreshed receipt
  for SDLC Researcher Agent.

## Not covered

- No model ran. The tests show what the instructions say and which tools an
  agent gets, not how well it follows them.
- Antigravity's CLI lists agents only after sign-in, so its loader wasn't
  exercised on these files.
