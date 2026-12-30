# Report a problem with accepted work, 2026-12-30

A person could send work back only before accepting it. A defect that showed up later
needed a QA finding, so a user interface had no way to take a plain problem report.

`intent.json` is the revision of Approval Gate that adds GATE-AC5. `aio-sdlc reopen`
implements it.

## What Claude chose

- The report goes on Approval Gate, because it has the same effect as a refusal: the
  criterion reopens, and the evidence that missed the problem can't close it again.
- It is stored as a refusal in the evidence ledger, so the ledger format is unchanged.
- The report must name a criterion. A problem that breaks none is a new requirement.

The approval and the mapping refreshes are recorded under the owner's 2026-12-22
instruction to go with Claude's recommendations. He didn't review them individually.
