# Criteria that name their evidence, 2026-12-22

Part of ROADMAP M1. Eleven approved, mapped nodes held one mechanically copied
criterion each, which only repeated the description. Its evidence was the
mapping itself, so these nodes left the diff without anything showing that they
worked.

## What changed

- Each node now has one or two criteria that state what the component does
  today, each with a test recorded as evidence.
- Seven descriptions were corrected where they overstated or misdescribed the
  component. For example, the Reality graph is generated on request, not in
  real time.
- The Traceability Validator didn't do what its node said, so the code was
  fixed. It never read the source, skipped specs in subfolders, and reported
  every unrequested piece of code. On this repository that was 495 errors, none
  of them a broken link. It now reports none.

## Decisions made on the owner's instruction

Each record names Felix as approver under his 2026-12-22 instruction to go with
Claude's recommendations (`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`).
He didn't review any of them individually.

- The revised criteria and descriptions of the eleven nodes.
- One refreshed mapping receipt, for the Traceability Validator.
- Two triage decisions recorded again as tooling drift, because the criteria
  changed: the Reality DAG Generator "contains" the AST Visitor and the Parser
  Factory. It uses them from other modules, which isn't containment.

## Not covered

- 14 specs name no Intention node. The validator lists them for information.
- 16 approved nodes still hold a copied criterion. None of them is mapped.
- The Researcher's criterion checks its instructions and tools. No model ran.
