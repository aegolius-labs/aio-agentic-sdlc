---
schema: "product-playbook-brief/v1"
project: "release-notes-helper"
generated: "2026-12-25"
stage: mvp
profile: internal-tool
problem: "Release notes are written by hand from merged pull requests, take an hour per release and miss changes."
segment: "The four maintainers of one team's three repositories."
riskiest_assumption: "Maintainers will publish generated notes after a light edit instead of rewriting them."
gate:
  result: go
  decided: "2026-12-10"
  record: "gates/2026-12-10-poc.md"
decisions:
  - id: "0001"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0001"
    title: "Problem statement and target segment"
    stage: poc
    risk: value
    evidence: practitioner
    status: accepted
    statement: "Problem: hand-written release notes take an hour and miss changes. Segment: the team's four maintainers."
    depends_on: []
  - id: "0002"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0002"
    title: "Riskiest assumption and stop or pivot rule"
    stage: poc
    risk: value
    evidence: strong
    status: accepted
    statement: "Go if at least three of four releases ship generated notes with under ten minutes of editing; stop otherwise."
    depends_on: ["0001"]
  - id: "0003"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0003"
    title: "Cheapest experiment"
    stage: poc
    risk: value
    evidence: practitioner
    status: accepted
    statement: "Generate notes by script for the next four releases and time the edits."
    depends_on: ["0002"]
  - id: "0004"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0004"
    title: "Data sensitivity class"
    stage: poc
    risk: viability
    evidence: practitioner
    status: accepted
    statement: "Class: none. It reads public pull request titles and labels only."
    depends_on: []
  - id: "0006"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0006"
    title: "Core workflow and not-now list"
    stage: mvp
    risk: usability
    evidence: moderate
    status: accepted
    statement: "Core workflow: draft the notes when a release tag is pushed and open them for editing. Not now: changelog formats other than Markdown."
    depends_on: ["0003"]
  - id: "0007"
    source: "agentic-product-playbook:project=release-notes-helper;decision=0007"
    title: "Architecture"
    stage: mvp
    risk: feasibility
    evidence: moderate
    status: proposed
    statement: "One command-line tool run by the existing release workflow, using the platform's REST API client."
    depends_on: ["0006"]
---

# Product brief: release-notes-helper

## Where it stands

MVP stage, internal-tool profile. The PoC gate passed on 2026-12-10
(`gates/2026-12-10-poc.md`).

## Problem and segment

Release notes are written by hand from merged pull requests, take an hour per
release and miss changes. The segment is the four maintainers of one team's
three repositories.

## Riskiest assumption

Maintainers will publish generated notes after a light edit instead of
rewriting them.

## Decisions

| Id | Decision | Stage | Risk | Evidence | Status | Builds on |
| --- | --- | --- | --- | --- | --- | --- |
| 0001 | Problem statement and target segment | PoC | value | practitioner | accepted | |
| 0002 | Riskiest assumption and stop or pivot rule | PoC | value | strong | accepted | 0001 |
| 0003 | Cheapest experiment | PoC | value | practitioner | accepted | 0002 |
| 0004 | Data sensitivity class | PoC | viability | practitioner | accepted | |
| 0006 | Core workflow and not-now list | MVP | usability | moderate | accepted | 0003 |
| 0007 | Architecture | MVP | feasibility | moderate | proposed | 0006 |

Decision 0005 (prototype type) was superseded and is left out.

## Not decided yet

MVP items with no record: data model, security floor, quality level,
activation and retention, pricing test.
