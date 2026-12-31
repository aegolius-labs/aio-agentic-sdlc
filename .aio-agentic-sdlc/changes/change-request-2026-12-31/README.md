# Changing a requirement in your own words, 2026-12-31

The phone page that the owner asked for on 2026-12-31 could offer "approve" and "reject",
but not "change it": revising needed a complete Intent IR. `intent.json` records the
missing part as a requirement, Requirement Change Request.

## What Claude chose

- **An approval ends when its person asks for a change.** The alternative, a second draft
  beside the approved version, would let an agent build what the person no longer wants.
- **An agent rewrites, the person decides again.** Their words are never turned into
  criteria without a new approval.
- `aio-sdlc plan` does the rewriting, because it already runs the Architect.

A finding that no requirement covers can now be answered from the project view too. That
completes Project View and Outside Finding Intake and needed no new requirement.

The acceptance criteria, the approval and the mappings are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- The view doesn't offer it while an agent is building the requirement.
- Not tried with a signed-in agent.
