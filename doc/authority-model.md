# Aegolius Labs authority model

This document is the single normative statement of which repository owns which
kind of truth. It exists because three Aegolius Labs repositories overlap in
subject matter and would otherwise contradict each other:

- `aio-agentic-sdlc` — the Dual-DAG reconciliation engine and SDLC orchestrator.
  It is the end product: the framework the other repositories serve.
- `agentic-backlog-kit` (ABK) — deterministic GitHub Issues and Projects backlog
  workflows.
- `agentic-qa-kit` (AQK) — evidence-centered quality assurance workflows.

A fourth repository, `agentic-product-playbook`, is an experiment that proposes
intent. It owns no layer; see [The product playbook](#the-product-playbook).

ABK and AQK were extracted from concepts in this repository so that a developer
could use a fast, targeted, dependency-free tool without adopting the whole
framework. They remain independently installable. This document defines how all
three compose when they are used together, and it takes precedence over any
narrower statement in an individual repository.

## The authority ladder

| Layer | Artifact | Owner | Kind of truth |
| --- | --- | --- | --- |
| 1 | `.aio-agentic-sdlc/intention-dag.yaml` | `aio-agentic-sdlc` | What the software **should** be. Durable, version-controlled intent. |
| 2 | `.aio-agentic-sdlc/reality-dag.yaml` | `aio-agentic-sdlc` | What the software **is**. Regenerable observation. Evidence, not intent. |
| 3 | `.aio-agentic-sdlc/backlog.json` | `aio-agentic-sdlc` | The **work**: the evidence-gated diff between layers 1 and 2. Derived and authoritative for execution. |
| 4 | `.agentic-backlog/manifest.json` and GitHub | `agentic-backlog-kit` | A **projection** of layer 3 for human and team visibility. Never authoritative. |
| 5 | `.agentic-qa/` session ledger | `agentic-qa-kit` | **Evidence about reality**: bounded attempts, findings, reproductions, limitations. |

Authority flows strictly downward. A lower layer may never select, override, or
silently edit a higher one.

## The governing rule

> **Downstream state flows back as evidence, never as intent.**

A closed GitHub issue, a moved Project card, a green CI run, or a confirmed QA
finding is an *observation about reality*. It may inform layer 2 or layer 3. It
may never edit layer 1. Changing what the software is supposed to be is always
an explicit, approval-gated Intent IR transition performed by this framework's
own tooling.

This rule is what makes ABK's "GitHub is the operational system of record" and
this framework's "external trackers are not authoritative" both true at once.
They are statements about different layers:

- Within ABK's own scope, GitHub *is* the system of record: ABK holds no second
  live board and defers to GitHub for every managed issue's real state.
- Within the composed system, ABK's scope is layer 4. It is the record of the
  *projection*, not of the *intent*.

`doc/VISION.md` already anticipates this: remote projections are permitted as
one-way projections "whose contents cannot override locally derived work." ABK
is the sanctioned implementation of that projection.

## Composition boundaries

### aio-agentic-sdlc owns

Intent capture and approval, Intent IR, canonical GUID traceability, Reality DAG
generation, evidence-gated reconciliation, drift triage, spec promotion, and
agent orchestration across the SDLC roles.

### agentic-backlog-kit owns

Work-item hierarchy (`Initiative -> Epic -> Feature -> Story/Bug -> Task`),
deterministic Impact/Effort/Business-Value/Enabler-Value scoring, dependency-safe
capacity planning, and the digest-bound `plan -> confirm -> apply -> receipt`
contract for reconciling that work with GitHub Issues and Projects.

ABK does not decide *what* should be built. When composed, it receives work.

### Ordering the work

This framework's scoring engine orders the leaves of the diff. When composed,
that order is authoritative, and ABK's projection should show it. ABK's own
scoring decides order only when ABK is used standalone, where no layer 3
exists.

This is the owner's direction of 2026-11-11, and since 2026-12-11 the code does
it: `dag-tool export-abk` writes this framework's final score on each item as
`framework_score`, and ABK shows it as Priority instead of computing its own.
Since 2026-12-24 a requirement can carry its own impact and effort, approved with
it. One without them gets fixed values by task kind.

### agentic-qa-kit owns

Bounded QA sessions, charters, attempts, findings, controlled reproduction, and
the auditable evidence ledger. AQK does not decide disposition and does not
manage a backlog. When composed, this framework chooses each finding's
disposition (Seam B).

## Interface contracts

Two seams connect the three repositories. Each is a data contract with fixtures
held on **both** sides, so neither repository imports the other at runtime or at
test time.

### Seam A: work projection (layer 3 to layer 4)

`aio-agentic-sdlc` derived backlog item -> ABK manifest item -> GitHub.

The models share a lineage but differ deliberately:

| Concern | aio-agentic-sdlc | agentic-backlog-kit |
| --- | --- | --- |
| Graph node types | architectural (`system`, `container`, `module`, `component`, `endpoint`, `entity`, `agent`) | not modeled |
| Work item hierarchy | `Epic -> Feature -> Task/Bug` | `Initiative -> Epic -> Feature -> Story/Bug -> Task` |
| Scoring inputs | `impact`, `effort`, `category` | `impact`, `effort`, `business_value`, `enabler_value` |
| Dependencies | `requires` edges | native GitHub issue dependencies |
| Identity | canonical GUID | stable ABK item ID, plus a hidden issue-body marker |

The projection is therefore lossy in one direction by design. The canonical GUID
must be carried into the ABK item and into the GitHub issue body marker so that
a projected issue can always be traced back to its Intention DAG node.

Projection is **one-way**: what ABK writes to GitHub follows from layer 3 and
never from GitHub's own state. Since ABK's R10 (2026-10-15) that is no longer
the same as being additive. Each write it may now make either follows the
manifest or rests on evidence GitHub already holds:

- **Removing a relationship the manifest no longer declares.** A parent or
  dependency link between two manifest items is removed when the manifest
  drops it. That makes the projection *more* faithful to layer 3, not less.
  Links to issues outside the manifest are never touched. Each removal records
  how to restore it.
- **Closing a parent whose children are all closed.** This is the one closure
  ABK proposes. It rests on evidence, the closure of every child, and is bound
  to that observed state. It is never a reaction to the manifest's silence.
- **Pre-authorized Priority-only plans.** Priority is derived from layer 3, and
  GitHub cannot compute it.

Every one of these goes through ABK's plan, digest (or the engine-checked
Priority-only exemption), apply and receipt contract. ABK still never deletes
issues, archives Project items, or closes an issue because the manifest stopped
listing it. GitHub's own closure of an issue when a pull request carrying
`Closes #N` merges is evidence, and it reaches the layers above only through
the return channel below.

The return channel carries evidence only. `abk observe` emits a versioned
`abk-observed-state` document recording, for each managed issue, its item ID,
canonical GUID, open or closed state, and observed Project `Status` and
`Sprint`. `dag-tool reconcile --observed-state <file>` reads it through
`aio_agentic_sdlc.observed_state`:

- The document must name `contract_version` 1 and match its own digest. An
  unknown version is rejected. Additive fields keep the version; removals and
  renames bump it.
- Items map to Intention nodes by canonical GUID only. An item with no GUID, or
  a GUID that names no Intention node, is reported as unmapped and is never
  matched by item ID, title or issue number.
- A mapped observation is appended to that node's reconciliation evidence as
  `github_observation`. It never changes a classification or whether approval
  is required, and it never edits the Intention DAG.

The forward direction is `dag-tool export-abk`. It writes the work that drift
triage authorizes into an ABK manifest and never calls GitHub:

- One `Task` per authorized Intention node, keyed by canonical GUID, with item
  id `SDLC-` plus the GUID's first 8 hex digits. Relationship tasks have no
  single node and are not exported.
- The title and description are written for someone who sees only the board:
  what the requirement is, and why it is open. A QA finding appears by its
  title only, and work a person sent back by the criteria it misses, without
  the person's words.
- A requirement's `depends_on` relationships become the item's `depends_on`,
  which ABK shows as "blocked by" links, wherever both have an item.
- The base manifest supplies `github`, `workflow` and `scoring`. Items without
  a `guid` pass through unchanged. GUID items are rewritten on each run except
  their `status` and `sprint`, which are the team's execution state.
- Work that leaves the diff stays with the first done status, because ABK
  never closes an issue the manifest stops listing. It is dropped once
  `--observed-state` reports its issue closed. ABK sets Status only when it
  first projects an item, so the export prints the `sync-plan --transition`
  arguments that move those existing cards, for a person to review.

`tests/fixtures/seam-a/observed-state.json` and `tests/fixtures/seam-a/work.json`
are byte-identical to the kit's copies and pin both directions on this side.

### Seam B: QA evidence (layer 5 to layers 2-4)

Status: the framework side is built: contract `aqk-findings` version 1, the
fixture `tests/fixtures/seam-b/findings.json` and the `dag-tool qa` consumer.
The kit does not emit the document yet, and its byte-identical copy of the
fixture is still to come (`ROADMAP.md`, M5).

When composed, this framework chooses what happens to an AQK finding, because
only it knows whether a defect falls inside accepted intent:

- **`revert-node`** — the defect falls inside existing accepted intent. The
  correct action is to revert the responsible Intention DAG node to an open
  state so the diff regenerates the work. No new work item is created. This is
  the default inside a full `aio-agentic-sdlc` pipeline and matches the
  `sdlc_qa` role's revert logic.
- **A person answers** — the defect falls outside accepted intent. It waits in
  the inbox with its reproduction, and nothing is drafted or built from it. If
  the person wants it fixed (`new-requirement`), a requirement is drafted at
  `review_required` that quotes them and cites the finding. If they leave it
  as it is (`leave`), the reason is recorded.

This is the owner's decision of 2026-12-25. Until then such a defect went to
the board as a Bug, where this framework never built a fix, because it works
only from requirements. The governing rule holds: the finding stays evidence,
and the person's own statement is what proposes new intent.

Used standalone, AQK emits one Bug payload for ABK ingestion (`bug-handoff`).
That is its only disposition there, and it is not available here: inside a
project that uses this framework, a Bug payload would be a second record of
the same work.

This framework records which disposition it chose and why (owner decision,
2026-11-11, replacing the earlier wording that had AQK record it). AQK supplies
the evidence: the confirmed finding, its reproduction and its limitations.
Emitting a Bug payload for a defect that belongs to an existing accepted node
is a contract violation.

The kit hands confirmed findings across as an `aqk-findings` document, read
through `aio_agentic_sdlc.qa_findings`:

- The document must name `contract_version` 1 and match its own digest, the
  SHA-256 of its canonical JSON without `digest`. An unknown version is
  rejected. Additive fields keep the version; removals and renames bump it.
- Each finding carries `session_id`, `finding_id`, the kit's `source`
  (`agentic-qa-kit:session=<id>;finding=<id>`), `intent_guid`, `status`,
  `session` (`mode`, `integrity`, `target.revision`, `target.dirty`) and the
  kit's finding fields: `title`, `quality_attribute`, `severity`,
  `confidence`, `summary`, `expected`, `actual`, `oracle`, `reproduction`,
  `attempt_ids`, `evidence`, `limitations`, `acceptance_criteria` and
  `suspected_root_cause`.
- Only confirmed findings are eligible, with reproduction steps, a
  reproducibility other than `not-reproduced`, evidence and acceptance
  criteria. A finding from a session whose receipt chain is `broken` is
  rejected. A finding appears once.
- `intent_guid` is the lowercase canonical GUID of the Intention node the QA
  session was testing, or `null` when it did not know one. It is never
  inferred from a title or an id.

`dag-tool qa propose --project-path <dir> --findings <file>` is read-only. For
each finding it proposes `revert-node` when the GUID names an approved
Intention node, and `ask-person` otherwise, with the reason: `no_guid`,
`guid_not_in_intention`, `intent_waits_for_approval` or `intent_not_approved`.
An unmapped finding is reported, never guessed.

`dag-tool qa ask` puts each unanswered `ask-person` finding in
`.aio-agentic-sdlc/inbox/findings/`. `aio-sdlc plan` leaves that directory
alone, so the Architect drafts nothing from it.

`dag-tool qa record` records the chosen disposition and its reason in the
evidence ledger (`.aio-agentic-sdlc/evidence.json`, `qa_dispositions`) under
the ledger's lock. A finding takes exactly one disposition.

- `revert-node` needs the approved node, one of its acceptance criteria
  (`--criterion-id`) and a named approver (`--approved-by`). It reopens that
  criterion: evidence recorded before the disposition no longer counts for it,
  so the node returns to the diff as `verify_acceptance` work that triage
  authorizes. It ends when evidence recorded after the disposition meets every
  reference of the criterion again. Approved intent is not touched; the node
  is open because its acceptance evidence no longer holds (ADR 0003).
- `new-requirement` needs the person (`--approved-by`) and their words
  (`--reason`). It drafts one Intention node, whose GUID follows from the
  finding, and approves nothing. It is refused when an approved requirement
  covers the finding, or when the named one still waits for approval.
- `leave` needs the person and their reason, and reopens nothing. The finding
  is not raised again. A later session that reports the same defect is a new
  finding, because findings are never matched by title.
- Ledgers from before 0.64.0 may hold `bug-handoff`. It still loads.

## The product playbook

`agentic-product-playbook` is stage and decision guidance for the Intake side:
it helps the agents that scaffold a project and create its DAG work out what
must be decided first. It is an experiment at its own proof-of-concept stage.

- It owns no layer of the ladder. It sits upstream of layer 1 and may propose
  intent, at `review_required` with `human_statement` or `conversation`
  provenance. It never approves intent. A person approves every node through
  this framework's tooling.
- The order it prescribes becomes dependency edges between Intention nodes,
  not scores.
- It stays a separate repository joined by a data contract, Seam C. The owner had
  left this open on 2026-11-11. It follows the recommendation of both
  repositories, under the owner's 2026-12-22 instruction to take recommendations.
  The contract also fits one product built from several repositories.

### Seam C: the product brief

The playbook writes `.product-playbook/brief.md`. Its YAML front matter follows
`product-playbook-brief/v1`: where the project stands, and each current decision
with its `source`, `status`, `statement` and `depends_on`.

`dag-tool propose-brief` reads it. The fixture `tests/fixtures/seam-c/brief.md` is
held byte-identical in both repositories.

- An unknown schema, field or value, an unknown dependency or a cycle is refused.
  Additive fields need a change on both sides.
- Nothing is written without `--write`, and a person picks the decisions that ask
  for software. "Run an experiment" is a decision, not a requirement.
- Each picked decision becomes one Intention node at `review_required`, with an
  open question about how the software shows it. `accepted` is the playbook's
  status. It makes the provenance a `human_statement`, and it approves nothing.
- `depends_on` becomes dependency edges.
- The node's GUID follows from `source`. A later brief revises a node that still
  waits. It never changes an approved or rejected one, and says so instead.

## Standalone use

Each repository remains independently valid and installable:

- **ABK alone** — GitHub is the system of record outright. Layers 1-3 do not
  exist. This is the fast, targeted, zero-dependency configuration.
- **AQK alone** — the evidence ledger stands on its own; `bug-handoff` is the
  only disposition available.
- **This framework alone** — layers 4 and 5 are simply absent.

Standalone use is a supported product configuration, not a degraded mode. This
is deliberately why the kits were not merged into this repository: both keep a
zero-runtime-dependency standard-library implementation, while this framework
carries a substantial dependency set. Merging would impose that dependency set
on the targeted use case that motivated the extraction.

## One product, several repositories

The owner decided on 2026-12-25 that the repositories can ship as one product: a
plugin assembled from a pinned release of each. Only the packaging changes. Each
repository still owns its layer, keeps its own releases and stays installable on
its own, and nothing is edited in the assembled plugin.

`aio-sdlc setup` is the shared entry point. It sets up this framework, records
which kits a person wants, and gives the install command for a missing one. It
never writes to GitHub: the board comes from ABK's own confirmed plan.

## Revisiting this decision

Federation is the current decision, not a permanent one. The owner raised
consolidation again on 2026-11-11, including archiving the kits and merging
them here, and kept federation for now. Consolidation into this repository
should be reconsidered when any **two** of the following hold:

1. The Seam A or Seam B contract requires breaking changes more often than
   quarterly, indicating the boundary is not real.
2. The same scoring, cycle-detection, or hierarchy-validation defect is fixed
   independently in two repositories more than twice.
3. No standalone installation of ABK or AQK occurs over a six-month period,
   indicating the targeted use case is hypothetical.

Until then, the cost of federation is this document and the two contract fixture
sets. That cost is lower than a rewrite, and it preserves ABK's published
release and both kits' dependency-free guarantee.
