# What using the framework on itself has shown

This repository is built with its own framework. This page is for someone
deciding whether to adopt it: what that use demonstrated, what it caught, and
what it has not shown. Every claim links to the committed record behind it.

## What it caught

| Finding | How it surfaced | Outcome |
| --- | --- | --- |
| Finished work would have been authorized again | Re-checking 28 triage items against the code found 5 that were already built but still listed as missing | Reclassified, with the reasons kept ([record](../.aio-agentic-sdlc/changes/triage-rederive-2026-12-18/README.md)) |
| One merge voided every triage decision | Adding a single unrelated node made the whole decision file stale, so triage authorized nothing | Each decision now binds to its own subject, so an unrelated change leaves it valid (same record) |
| Agents returned success without doing the work | Running one task through the real Claude Code, Codex and Antigravity software | Each runtime now lets its agent write files, or waits for it to finish ([changelog](../CHANGELOG.md), 0.56.0 and 0.57.0) |
| One MCP tool never loaded in Antigravity | Installing the plugin with the real Antigravity CLI | The server has a shorter name there ([changelog](../CHANGELOG.md), 0.57.1) |
| A model invented its own intent format | The intent benchmark rejected 7 of 8 translations | The prompt now carries the exact fields, and the next two runs passed ([report](../.aio-agentic-sdlc/changes/intent-benchmark-2026-11-08/README.md)) |

## What it demonstrates

- **Work comes from the diff.** Every item is classified before anyone may
  build it, and a person's decision is recorded with its reason
  ([decisions](../.aio-agentic-sdlc/changes/triage-rederive-2026-12-18/decisions.json)).
- **Done means evidence.** Each acceptance criterion names the evidence it
  needs, and the [ledger](../.aio-agentic-sdlc/evidence.json) says which test
  or artifact supplied it.
- **You can reproduce the loop.** `dag-tool demo` takes one requirement from
  an empty directory to an evidenced result.

## What it does not show

- **No outside adopter yet.** The only project recorded here is this one, and
  one owner made its decisions. The outside review of the demo is still open.
- **Not model quality.** The harness tests run the real software with a
  simulated model. They show that a task gets through, not how well a model
  does it. The intent benchmark is the only measurement of a real model, on
  two passing runs of one model.
- **Reality is partly blind.** Agents, containers, directories and data files
  exist but can't be matched to code, so many items are listed as tooling
  drift. Run `dag-tool triage` for the current count.
- **The process has a cost.** A change to a mapped symbol needs its receipt
  refreshed, and new evidence on an unmapped node needs a new triage decision.
