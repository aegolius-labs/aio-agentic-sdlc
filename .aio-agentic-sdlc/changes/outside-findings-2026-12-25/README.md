# Outside Finding Intake, 2026-12-25

The product flow map showed a gap: a confirmed bug that no requirement covers
went to the GitHub board, and this framework never built a fix. Claude drafted
three requirements for the gaps that were left. The owner chose to build this
one now on a decision card (`cmsg_01H6h6R14w6V5U5ujGndShfcDcdVyWUmQ141DBn6Ckx4Dn`)
and left the other two, one setup for all products and learning from real use,
on hold.

`intent.json` is the draft that was recorded and then approved.

## What the owner decided

- These bugs go through Intake, not straight to the board. This changes Seam B in
  `doc/authority-model.md`.
- A person can want the fix, or leave the bug as it is with a reason.

## What Claude chose

- The questions wait in `inbox/findings/`, because `aio-sdlc plan` gives the
  inbox itself to the Architect, who would draft from them.
- The tool drafts the requirement from the finding's expected behavior and the
  person's words. The person or Intake can revise it before approval.
- `bug-handoff` is removed here instead of kept as an override, so there is one
  record of the work.
- A finding whose requirement still waits for approval gets no second one.

The mapping and the refreshed receipts are recorded under the owner's 2026-12-22
instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- `agentic-qa-kit` can't export the findings document yet (its roadmap item Q17,
  held until 2027-01-11). Until then the skill takes such a bug through Intake by
  hand.
- A later session that finds the same defect reports a new finding, so a person
  may be asked again. Findings are never matched by title.
