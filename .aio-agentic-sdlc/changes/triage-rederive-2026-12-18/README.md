# Triage decisions re-derived, 2026-12-18

Status: recorded. The owner approved all 28 proposals on 2026-12-21; they are
in `decisions.json` at `schema_version` 2.

## Why

The owner's 2026-11-08 decisions (`../mapping-triage-2026-11-08/`) bind to
the whole-DAG plan digest. The Framework Order Projection node (#180) and its
evidence (#181) changed that digest on 2026-12-11, so `dag-tool triage
--decisions` refuses the file as stale and triage authorizes no
implementation. That record says to re-derive the decisions when this
happens. `dag-tool triage-decide` refuses to re-bind a stale file silently.

## What this packet proposes

`proposed-decisions.json` re-checks each of the 28 items that triage lists as
`needs_classification` today against the current code:

- **20 unchanged.** Same classification and reason as on 2026-11-08.
- **5 reclassified** from `missing_implementation` to
  `framework_tooling_drift`, because the work was built after 2026-11-08 and
  only the mapping can't follow it: Approval Gate and Operational Modes Config
  (ROADMAP M3), Canonical GUID Extractor (#169), Intent Translation
  Benchmark (corpus v1; its approval stays the owner's review) and QA Evidence
  Intake (#173; the owner chose this on 2026-12-21). Keeping them
  `missing_implementation` would authorize redoing finished work.
- **2 reasons updated**, classification kept: Cross-language Ontology
  Portability and Product Hardening.
- **1 new node**, Durable Triage Decisions (#185, #186), proposed as
  `framework_tooling_drift`: it is built and tested, but its responsibility
  spans the decision model and the triage engine, so no single symbol can be
  mapped.

That leaves 3 items authorized as `missing_implementation`: Cross-language
Ontology Portability, Agent Runtime Portability and Product Hardening.

## How it gets recorded

On the owner's approval, each proposal is recorded with `dag-tool
triage-decide` into `decisions.json` in this directory, with the owner as
`decided_by` and the approval time as `decided_at`. Since #186 that file is
written at `schema_version` 2: each decision binds to its own subject, so
later merges void only the decisions whose subject changed, and triage lists
those under "Decisions to revisit".
