# Four requirements from the product flow map, 2026-12-24

The owner asked for a map of the whole user flow, from a stated want to
delivered work. The map showed four gaps in this framework. Claude drafted a
requirement for each, and the owner approved all four on 2026-12-24
(`cmsg_01H6h6R14w6V5U5ujGndShfcNHjfNso3xpyXDN91G95j4F`).

| Node | What it adds |
| --- | --- |
| Approval Gate, revision 6 | `aio-sdlc refuse`: finished work goes back with the criterion it misses and the reason |
| Intent Scoring Inputs | Impact and effort approved with the requirement and used by its tasks |
| QA Step | A second agent tries to break each build before a person sees it |
| Delivery Record | `aio-sdlc deliver`: which commit, pull request and release carried accepted work |

## What the owner decided

- Work that meets every criterion can't be refused. The requirement is revised.
- Only requirements with work left in the diff get impact and effort.
- The QA step is on unless a project turns it off, and a person is asked after a
  build went back twice.
- Whether a merge or a release counts as delivered is the user's choice during
  setup: merge for work that isn't published, release otherwise. The draft had
  recorded both without choosing.

## What Claude chose

- Setup suggests an answer from version tags and publishing workflows. Without a
  person to ask, it uses the suggestion and says so.
- A project set up earlier must choose before it records its first delivery.
- A failure without a reproduction, or a reply without a verdict, is not a pass.
  The task waits for a person.
- Acceptance is known only where the local backlog is, so a delivery is recorded
  on the machine where the work was accepted.

The three mappings and six refreshed receipts are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review
them individually.

## Not covered

- The new nodes have no relationships. An approved node is frozen, so nothing
  can be linked to the Orchestrator Loop or the Approval Gate without reopening
  it.
- No signed-in model has run the QA step. The harness tests use the real Claude
  Code and Antigravity with a mock model.
- Whether a merge really contains the accepted work is not checked, only that
  the commit exists.
