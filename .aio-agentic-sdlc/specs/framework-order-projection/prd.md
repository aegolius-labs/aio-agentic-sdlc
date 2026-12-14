---
document_type: prd
title: "Framework Order Projection"
author: "sdlc_intake"
date: "2026-12-11"
status: "Valid - Unprocessed"
---
# Framework Order Projection

## 1. Introduction

In the composed suite this framework orders the work: the backlog's scoring (base score from impact and effort, a dependency boost from what each item unblocks) decides what comes first. `dag-tool export-abk` hands agentic-backlog-kit only each task's impact and effort and copies impact into business value, so the kit recomputes a second, different Priority. GitHub then shows an order the framework never chose. The owner directed on 2026-11-11 that, when composed, the projection shows this framework's order, and decided on 2026-12-11 that the number shown is the framework's own score.

## 2. Objectives

- Export each authorized work item with the framework's own final score, computed by the same scoring the backlog uses.
- Keep the change additive to the `seam-a-work` contract so existing consumers keep working.
- Let agentic-backlog-kit show that score as Priority for exported items (kit roadmap R38).

## 3. Scope

`abk_export.py`, the `seam-a-work` contract and its shared fixture `tests/fixtures/seam-a/work.json`, documentation of the contract. The kit-side consumer belongs to agentic-backlog-kit.

## 4. Requirements

- Each exported item carries an optional `framework_score`: the final score `_compute_sorted_items` assigns to its diff tasks (the highest, when one GUID has several tasks), rounded to two decimals.
- The score is computed over the whole diff, so dependency boosts match the framework's own ordering.
- Items without a `guid` are untouched; standalone manifests are unaffected.
- `seam-a-work` moves to contract version 2, with version 1 consumers documented as ignoring the field. The fixture pins the score on both sides.

## 5. User Stories

- As a team watching the GitHub Project of a composed repository, I want Priority to reflect the order the framework computed, so the board and the framework never disagree about what comes next.

## 6. Success Metrics

- For the shared fixture, the Priority the kit would project for every exported item equals the framework's final score.
- A standalone kit manifest scores exactly as before.

## 7. Dependencies

- agentic-backlog-kit R38 (consumer: accepts `framework_score` and projects it as Priority).
- Existing Seam A export (`dag-tool export-abk`, contract `seam-a-work` v1).

## 8. Non-Functional Requirements

- Deterministic: the same DAGs, evidence and decisions give byte-identical exports.
- No new runtime dependency.

## 9. Out of Scope

- Changing how the framework scores work.
- Writing to GitHub; the kit's plan, digest and apply contract still governs every write.
- Hand-written kit items, which keep the kit's own scale.

## 10. Viability Research

Small, additive change on both sides of an existing seam. The only risk is scale mismatch between the framework score and the kit's own scores when a manifest mixes exported and hand-written items; the owner accepted that on 2026-12-11 because mixed manifests are rare in composed use. Duplicate check: no existing PRD, spec or Intention node covers Seam A ordering.

## 11. Changelog

- 2026-12-11: created from the owner's 2026-11-11 direction and 2026-12-11 decision cards.
