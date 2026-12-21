---
document_type: prd
title: "Durable Triage Decisions"
author: "sdlc_intake"
date: "2026-12-21"
status: "Valid - Unprocessed"
---
# Durable Triage Decisions

## 1. Introduction

Triage authorizes implementation only through the owner's explicit decisions. Each decision file binds to one plan digest computed over the whole Intention DAG, the whole Reality DAG and the whole evidence ledger.

Any change to any of them makes every decision stale at once, and `dag-tool triage --decisions` refuses the file.

This happened after the owner's 2026-11-05, 2026-11-08 and 2026-12-11 changes: each time all decisions had to be re-derived and re-approved, and until then triage authorized no work. The owner chose on 2026-12-21 to make decisions durable per subject (ROADMAP M2).

## 2. Objectives

- A decision stays valid while the facts it was made about are unchanged, whatever else changes.
- A decision whose own subject changed is reported stale for that subject alone, and the subject returns to `needs_classification`.
- Decision files written before this change keep working.

## 3. Scope

- A subject digest per triage subject: for an intent item, the canonical Intention node, its diff task and, when acceptance grading is on, the evidence recorded for it; for a relationship item, the edge, its two endpoint nodes and its diff task.
- Decision set schema version 2, where each decision carries the subject digest it was made against, and `triage-decide` writing it.
- The triage report naming every stale decision with the subject it belongs to.

## 4. Requirements

1. `dag-tool triage --decisions` accepts schema version 2 and applies each decision whose `subject_digest` matches the current subject.
2. A decision whose `subject_digest` does not match is not applied. Its subject is reported as `needs_classification` with the stale decision named, and the rest of the file still applies.
3. A decision for a subject that no longer exists is reported, not silently dropped.
4. Schema version 1 files keep their whole-plan digest check unchanged.
5. `dag-tool triage-decide` records version 2 decisions bound to the subject digest of the current state, and still refuses to record against a subject it cannot find.
6. Nothing about which classifications authorize implementation changes.

## 5. User Stories

- As the owner, I record a decision once and it survives unrelated merges, so triage keeps authorizing the work I approved.
- As the owner, when a node I decided about changes, I am asked again about that node only.

## 6. Success Metrics

- Adding an unrelated Intention node, or recording unrelated evidence, leaves every existing decision applied (test).
- Editing one decided node's intent re-opens exactly that subject (test).

## 7. Dependencies

- `drift_triage.py` (`DriftTriageEngine`, `TriageDecisionSet`).
- `dag-tool triage-decide`.
- ADR 0003 evidence ledger, when acceptance grading is on.

## 8. Non-Functional Requirements

- Digests are computed from canonical JSON, independent of YAML order and line endings, like the plan digest today.
- No new runtime dependency.

## 9. Out of Scope

- Changing which classifications authorize implementation.
- Recording any decision on the owner's behalf: a decision is still a person's.
- Durable mapping review digests, which are a separate mechanism.

## 10. Viability Research

Not needed: the change stays within the existing triage engine and its canonical digest helpers.

## 11. Changelog

- 2026-12-21: created from the owner's decision card and approved by the owner the same day.
