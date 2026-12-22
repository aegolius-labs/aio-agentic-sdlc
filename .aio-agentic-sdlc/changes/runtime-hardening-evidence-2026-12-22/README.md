# Agent Runtime and Product Hardening evidence, 2026-12-22

Every criterion of Agent Runtime Portability (`4f6cdecf`) and Product
Hardening (`82579715`) is built, so their evidence is recorded in one go, as
the owner decided on 2026-12-22. Recording it earlier would have voided their
triage decisions each time.

| Node | Result |
| --- | --- |
| Agent Runtime Portability | 6 references recorded and mapped to the `AgentRuntime` class. It is complete and leaves the diff |
| Product Hardening | 8 references recorded. No symbol carries it, so it is classified as `framework_tooling_drift` |

## Decisions made on the owner's instruction

On 2026-12-22 the owner said to go with Claude's recommendations on all
decisions until the products are usable
(`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`). Both records name him
as the approver and cite that message. He didn't review either one
individually:

- the mapping of Agent Runtime Portability to `AgentRuntime`;
- the classification of Product Hardening.

## Weak matches, stated plainly

- The lifecycle tests run each harness's real software with a simulated
  model. They say nothing about how well a real model does the work.
- `demo:two-runtime-state-compatibility` uses stand-in CLIs.
- `file:LICENSE` is `LICENSE.md` in this repository.
- `report:dogfooding-evidence` is `doc/dogfooding.md`. Whether an outside
  adopter finds it understandable is untested.
