# AIO Agentic SDLC Roadmap

Last updated: 2026-12-31

## Product goal

Reach the North Star in [`doc/VISION.md`](doc/VISION.md). The backlog is the
diff between the Intention DAG and the Reality DAG, and agents close that diff
autonomously within the approval gates of
[`doc/authority-model.md`](doc/authority-model.md).

## What this document is

This roadmap is a human-readable sequence over the work. It is not a second
source of intent. What the software should be lives in
`.aio-agentic-sdlc/intention-dag.yaml`, and the work is the diff computed from
it. Where an item names an Intention node, that node is authoritative and this
file only orders it. An item with no node is a proposal until the Intake path
records it as intent.

## Progress rules

- A milestone is complete only when each outcome has observable evidence: a
  merged pull request, a test, or a change record under
  `.aio-agentic-sdlc/changes/`.
- Mark an outcome `[x]` only when it was met. Use `[-]` for an outcome retired
  unmet, and say why and where it now lives. Never narrow an outcome to close
  it.
- Approving intent, approving a mapping, and recording a triage decision are
  human decisions. The roadmap never treats them as done on an agent's word.
- Update the date whenever an item changes state.

## Definition of done for the vision

The vision is reached when all of the following hold on this repository
itself:

1. Every Intention node is `approved`, `rejected` or retired. None is left at
   `review_required` by default.
2. Reconciliation can tell done from missing: every approved node is either
   confirmed against Reality or classified by triage.
3. "Done" means the node's acceptance criteria have the evidence they require,
   not only that a source mapping exists.
4. A new want stated by a person flows through Intake into approved intent,
   appears in the diff, is executed by `aio-sdlc apply`, and comes back as
   evidence, without hand-editing any state file.
5. The work projects one way to GitHub through `agentic-backlog-kit` (Seam A),
   and QA findings return through `agentic-qa-kit` as evidence, each given an
   explicit disposition by this framework (Seam B).

## What 1.0 means

The owner chose on 2026-12-18 that 1.0 is the vision, not a stable subset
of it. Version 1.0 is released when:

1. All five points of the definition of done above hold on this repository.
   That covers the open items in M1, M2 and M4, and Seam B in M5 on both
   sides, the kit's export included.
2. The install contract in [doc/install-contract.md](doc/install-contract.md)
   stops calling the project pre-1.0. From 1.0 on, a break in an entry
   point, the MCP surface, a state file or a federation seam needs a major
   version.
3. The open items in M6 are met or retired with a reason, as the progress
   rules require.

These are not part of 1.0, and stay proposals until Intake records them:
scoring inputs on intent (M4), the UI layer and consolidating the kits (Later).

Most of what is left is a human decision: approving or retiring intent,
approving mappings and recording triage decisions. An agent prepares each
one as a review packet and never records it on its own word.

## Completed foundations

- [x] Versioned, locked, journaled local state (ADR 0001).
- [x] Intent IR v1 with approval states and revision history (ADR 0002).
- [x] Evidence-gated reconciliation baseline (change record
  `evidence-gated-reconciliation`).
- [x] Approval-gated source mapping and receipts (`approval-gated-source-mapping`,
  `approved-source-mappings`, `human-readable-mapping-review`).
- [x] Legacy Intent IR migration: all 61 nodes carry Intent IR
  (`legacy-intent-ir-migration`).
- [x] Drift triage with digest-bound decisions (`drift-triage`).
- [x] DAG visualization and comparison (`dag-visualization-comparison`).
- [x] MCP SDK v2 server (`mcp-sdk-v2`).
- [x] Explicit source identity maintenance (`source-identity-maintenance`).
- [x] Seam A return channel: `dag-tool reconcile --observed-state` reads
  `abk observe` evidence.
- [x] `aio-sdlc apply` executes only triage-authorized work (#132).

## M1: Intent review

Goal: the diff can authorize work. As of 2026-12-22, 48 nodes are approved, 16
are rejected and none is left at `review_required`.

- [x] Review every `review_required` node: approve, revise or retire each.
  The grouped proposal is in
  [doc/reviews/intent-review-2026-10-15.md](doc/reviews/intent-review-2026-10-15.md).
  The owner's review in #145 left 45 of the 62 nodes approved and 6 rejected;
  that review deferred 11. On 2026-12-22 the Variance Report Router was
  revised, approved and built, and the other 10 were rejected with a reason
  each. A rejected node can be proposed again
  (`.aio-agentic-sdlc/changes/deferred-intent-2026-12-22/`).
- [x] Resolve the nodes that contradict other documents: the licensing and
  EULA nodes against `COMMERCIAL.md`, and the QA swarm nodes against the
  authority model's layer 5. Rejected or revised in #145.
- [x] Replace the mechanically copied acceptance criteria on approved nodes
  with criteria that name their required evidence. All 27 are done
  (`.aio-agentic-sdlc/changes/evidence-criteria-2026-12-22/`), so a mapping
  alone no longer counts as finished work.
- [x] Intention DAG self-consistency check as a new read-only tool (#12).

## M2: Mapping coverage

Goal: reconciliation resolves most nodes in both directions. As of
2026-11-08, 18 of 62 nodes were confirmed against 373 Reality nodes. Reality
has 437 nodes since TypeScript observation (#170, measured 2026-11-11).

- [x] Map every approved node that has an implementation, through the
  read-only review and approval flow. The owner's 2026-11-08 packet mapped 8
  and classified the rest (`changes/mapping-triage-2026-11-08/`).
- [x] Refresh stale mapping receipts after source edits, and make the stale
  state visible in CI so it does not accumulate. `dag-tool mapping receipt
  check` reports every stale receipt, and CI fails on one.
- [x] Emit `depends_on` relationships for component endpoints in the Reality
  parser, or record them as a permanent observation limit. Imports between
  modules are observed; dependencies of a class or function are a permanent
  limit (`doc/mapping-review.md`).
- [x] Observe agents, containers, directories and data files, or record them
  as a permanent observation limit. Agent definitions and whole modules can be
  mapped since 0.59.0. Directories, data files, systems and containers are a
  permanent limit (`doc/mapping-review.md`).
- [x] Map the agent and module nodes that this unblocked: SDLC Researcher
  Agent, AST Visitor and QA Evidence Intake.
- [x] Bring three agent definitions and their Intention nodes back in line, then
  map them. The Architect, Implementer and Intake nodes now state what the
  intent-first workflow asks of each (`changes/agent-definitions-2026-12-22/`).
- [x] Make triage decisions durable per subject, so an owner's decision isn't
  re-derived each time the whole-DAG digest changes. Intention node Durable
  Triage Decisions (`363bbc93`), proposed through Intake and approved by the
  owner on 2026-12-21 (PRD `specs/durable-triage-decisions/`), built in
  #186.

## M3: Evidence decides done

Intention node: Explicit Evidence Model (`6b1b3459`).

- [x] Completion distinguishes declared, mapped, structural, tested,
  behaviorally verified and approved evidence (ADR 0003).
- [x] A confirmed node whose acceptance criteria lack their required evidence
  stays in the diff as a `verify_acceptance` task, which triage authorizes
  for approved intent as `acceptance_evidence_required`.
- [x] `apply` marks a task complete only on evidence, not because an agent
  call returned. A finished agent call leaves the task blocked as awaiting
  evidence until it leaves the diff.
- [x] A person approves finished work before it completes (Approval Gate,
  `40566eb0`; Operational Modes Config, `7b029abd`). Work that leaves the
  diff waits for `aio-sdlc approve`; `approval_mode: bypass` in
  `config.json` completes it on its own for continuous delivery.

## M4: The closed loop

Intention nodes: Intent Translation Benchmark (`d64fbc3a`), Closed-loop
Reference Demo (`cb02a996`).

- [x] Intake turns a stated want into a reviewable Intention node through the
  Intent IR tools (SDLC Intake Agent, `22822d50`). The shared skill carries the
  exact payload, how to record it and how the person decides, and the tools
  refuse a new node that is already approved. How well a signed-in agent
  follows it is not measured yet.
- [x] The backlog equals the diff: tasks that leave the diff leave the
  execution queue instead of accumulating, and a completed task that
  reappears in the diff reopens.
- [x] A fresh checkout reproduces one requirement through intent,
  implementation, tests, evidence and approval. `dag-tool demo`, with an
  integration test, and CI runs it from the installed wheel. Its traceability
  report still needs an outside reader's review (DEMO-AC2).
- [x] Scoring inputs belong to intent. An Intention node can carry impact and
  effort, approved with the rest of its intent, and the diff gives them to each
  task cut from it (owner direction, 2026-11-11; approved 2026-12-24). A node
  without them keeps the fixed values, and its review says so.
- [x] A separate agent tries to break each build before a person sees it (QA
  Step), a person can send finished work back (Approval Gate), and accepted
  work records where it went (Delivery Record). The owner approved all three on
  2026-12-24. On 2026-12-25 a signed-in Claude as the QA agent caught the planted
  bugs and passed the correct builds. The builder was scripted, so a whole loop
  with a real builder is still to be run.
- [x] Intake reads the decisions of `agentic-product-playbook` (Seam C).
  `dag-tool propose-brief` proposes a requirement for each decision a person
  picks, at `review_required`, and never approves one. The playbook stays a
  separate repository; see
  [doc/authority-model.md](doc/authority-model.md#seam-c-the-product-brief).
- [x] A versioned golden corpus measures intent translation.
  `dag-tool benchmark-intent` and corpus v2 (14 requests) exist, and two
  models were measured on it on 2026-12-25. Both pass, so it guards against a
  translator that gets worse but doesn't rank models. The owner
  approved the corpus and its thresholds on 2026-12-25 on Claude's
  recommendation (BENCHMARK-AC1).
- [x] One yes is enough when nothing matching is built (Built Code Check,
  `d26af797`; owner decision, 2026-12-30). If any code looks like the
  requirement, or the code can't show it, the person is still asked.

## M5: Federation seams

- [x] Seam A forward direction: export derived work as an
  `agentic-backlog-kit` manifest carrying canonical GUIDs, with fixtures held
  on both sides. `dag-tool export-abk`, contract `seam-a-work` v1.
- [ ] Seam B: a QA finding inside accepted intent reverts the responsible
  node (`revert-node`) through an approval-gated transition. A finding outside
  it waits for a person, who wants a requirement for it or leaves it (Outside
  Finding Intake, `f4cee19c`; owner decision, 2026-12-25, replacing the Bug
  payload). This framework chooses the disposition
  when it consumes a finding and records it with the reason (owner decision,
  2026-11-11). `agentic-qa-kit` supplies the evidence and does not choose.
  The framework side is built: contract `aqk-findings` v1, its fixture and
  `dag-tool qa propose` and `qa record`. A recorded `revert-node` reopens one
  acceptance criterion of the node, so it returns to the diff, and needs a
  named approver. Still open: the kit's export of the document and its copy
  of the fixture.
- [x] Intention node Framework Order Projection (`fbd086a7`), approved by the
  owner on 2026-12-11 (PRD `specs/framework-order-projection/`). `export-abk`
  writes `framework_score` on every exported item, contract `seam-a-work` v2;
  the kit side is agentic-backlog-kit R38. The
  framework's order is the order the projection shows; the owner chose on
  2026-12-11 that the number shown is the framework's own score. When
  composed, GitHub should display the order this framework computed instead
  of a second ranking computed by `agentic-backlog-kit` (owner direction,
  2026-11-11).

- [x] One setup for the framework and the kits (Product Setup, `3ce32f67`;
  owner decision, 2026-12-25). `aio-sdlc setup` says which kits are present,
  records which ones a person wants or declines, and prints the install command
  for a missing one. It installs nothing and never writes to GitHub.

## M6: Portability and hardening

Intention nodes: Agent Runtime Portability (`4f6cdecf`), Cross-language
Ontology Portability (`15302505`), Product Hardening (`82579715`).

- [x] Agent invocation sits behind a runtime adapter (`agent_runtime`):
  `antigravity` or any agent CLI through `command`, chosen by configuration.
  `google-antigravity` is now an optional extra.
- [ ] Each target harness advances one task through its lifecycle through
  the adapter. Claude Code, the first target, has its own `claude-code`
  runtime, and `tests/test_claude_code_lifecycle.py` takes one task from
  selection to completion through it (2026-12-21).
  `tests/test_two_runtime_state.py` hands one project's state from the
  `claude-code` runtime to another harness's CLI and back (2026-12-22).
  `tests/test_harness_lifecycle.py` runs the same loop through the real Claude
  Code CLI, Codex CLI and Antigravity SDK, with a local server in place of the
  model (RUNTIME-AC2, RUNTIME-AC3). How well each model does the work is a
  separate question, which only signed-in runs answer. The same file checks that
  Claude Code's own permissions keep an agent out of the framework's state.
- [x] Python and TypeScript parsers emit the same core ontology.
  `tests/test_typescript_parser.py` checks one project written in both
  languages (`tests/fixtures/mixed-python-typescript`) and GUID traceability
  across them. `dag-tool mapping` reviews, approves, checks and refreshes
  receipts in TypeScript source with `//` comments, bound to the symbol like
  Python ones (2026-12-21). The owner accepted the seven node types and eight
  edge types as language-neutral on 2026-12-25, which completes the node.
  JavaScript is read by the same parser since 0.68.0, and `generate-reality`
  names the files in languages that no parser reads yet.
- [x] A clean environment installs and validates the CLI, MCP server and all
  three host plugins through documented contracts. On Linux, Windows and macOS, CI
  installs the wheel alone and runs `dag-tool doctor`, which performs a real
  MCP handshake. On Linux it also installs the Claude Code, Codex and
  Antigravity plugins into empty profiles and starts the MCP server each one
  declares (HARDENING-AC1, HARDENING-AC3) ([install contract](doc/install-contract.md),
  [recovery](doc/recovery.md)).
- [x] Agents report defects in the framework itself through the shared
  `report-aegolius-bug` skill, once a person has allowed it (owner request,
  2026-12-25). It has no Intention node: the skill is a copy of the one in
  [aegolius-labs/.github](https://github.com/aegolius-labs/.github/blob/main/docs/bug-reports.md)
  and changes no framework code. A report is evidence for a maintainer, never
  intent.
- [x] Opt-in usage evidence under the organization's
  [usage evidence contract](https://github.com/aegolius-labs/.github/blob/main/docs/usage-evidence.md)
  (Usage Evidence, [doc/usage-evidence.md](doc/usage-evidence.md)). `dag-tool`,
  `aio-sdlc` and the MCP server append one event per command in a project that
  opted in, and nothing from the project itself. Usage is evidence about this
  framework as a product, never intent. The owner approved the route on
  2026-11-07.

## Later, not sequenced

- A UI layer that ties the suite together. The owner wants one (2026-11-11), and
  asked for a first version to test on a phone (2026-12-31). `aio-sdlc ui` is that
  version: a page over `aio-sdlc view` that records a person's answers, takes an
  idea and starts a build (Project Page and Idea Intake, [doc/ui.md](doc/ui.md),
  [doc/project-view.md](doc/project-view.md)). Changing a plan and finishing a
  build work from the page too.
  Whether the final form is this page, an integration into another tool or a mix
  is still open. It is a view over the
  layers in [doc/authority-model.md](doc/authority-model.md), so what it shows
  never becomes intent except through Intake. The `TUI Dashboard` node
  was rejected as premature, not as the answer: the chosen form comes back as
  new intent.
- Consolidating the kits into this repository. The owner raised it on
  2026-11-11. Federation stays the decision until the conditions in
  [doc/authority-model.md](doc/authority-model.md#revisiting-this-decision)
  hold. Shipping them as one plugin doesn't need it (owner decision,
  2026-12-25).
