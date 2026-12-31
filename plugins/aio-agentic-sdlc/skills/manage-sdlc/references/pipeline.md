# Delivery pipeline

## 1. Intake

Identify the authoritative input: direct prompt, `.aio-agentic-sdlc/inbox/`,
`.aio-agentic-sdlc/changes/`, `.aio-agentic-sdlc/specs/`, or the agentic
backlog. For new requirements, follow [roles/intake.md](roles/intake.md). Do not invent missing
product decisions when they would materially change scope.

Record the result as an Intention node at `review_required`, and ask the person to approve it, as
[intent-node.md](intent-node.md) describes. Unapproved intent authorizes no implementation.

## 2. Architecture and planning

Follow [roles/architect.md](roles/architect.md). Ground the breakdown in the accepted PRD and fresh
research. Create structural dependency nodes before detailed just-in-time task specs. Use the
framework tools for documents and DAG state.

If the approved node is already one piece an agent can build and test alone, it is the breakdown. Skip
this step and say so.

## 3. Reality reconciliation

Follow [roles/cartographer.md](roles/cartographer.md). Generate the Reality DAG, validate GUID
traceability, run evidence-gated identity reconciliation, classify drift, and route the repair.
Only identical canonical GUIDs are confirmed. Exact structural matches remain approval-required
candidates, and unmatched Reality observations are unclassified rather than deletion candidates:

- Reality drift: accepted intent is not implemented; route to the implementer.
- Intention drift: code exists without accepted intent; route to the architect for validation.
- Tooling drift: the framework cannot represent or detect the state; record a framework blocker.

When `generate_reality` says that a language is not read yet, search that code for each unmatched
requirement before you ask the person anything. Tell them what you found. Code that already does the
work is `framework_tooling_drift`, not `missing_implementation`.

When one yes already covered both the approval and that nothing is built (`intent decide --not-built`),
the decision is recorded: don't ask again, and go to implementation.

Run `triage_reconciliation_drift` before any implementation work. Show the person each item that
needs a decision, with its subject key, and ask whether the implementation is really missing. After
they answer, record it with `dag-tool triage-decide`. A decision goes stale when its node or that
node's evidence changes, and triage then says so. Only items classified as
`missing_implementation` with `implementation_authorized: true` may proceed to implementation.
Route `obsolete_or_unapproved_intent` to Intake/Architecture and
`framework_tooling_drift` to framework maintenance; never convert either into product code work.

When reconciliation yields exactly one supported structural candidate, run `visualize_dag` with
`view=comparison` and present a human or Mermaid comparison before asking for identity approval.
Then run `review_mapping` and present its human decision brief. Ask an authorized human whether the
implementation responsibility, public surface, documentation, and related-test evidence justify
linking the candidate to the Intention node. Visualization, structural matching, and test references
are not behavioral proof, so defer is the default. Only after an explicit identity-linkage decision
may `approve_mapping` atomically add the canonical source marker and audit receipt. GUIDs and the
digest are audit inputs, and any changed digest, intent, or source requires a new review and
approval.

## 4. Implementation

Run `aio-sdlc apply`. It uses the decisions that `triage-decide` recorded, puts the diff
into the backlog, takes the highest-priority authorized task and gives it to the agent runtime in
`.aio-agentic-sdlc/config.json`. The backlog holds no work from the diff until the first `apply`, so
`get_next_task` finds nothing before it. The runtime can take minutes. If the agent returns a
variance report, `apply` holds the task and puts the report in the inbox. Run `aio-sdlc plan` to have
the architect propose a revision. If `apply` says that no project file changed, nothing was built: read
the agent's reply and remove the cause before you unblock the task.

When the build returns, `apply` starts a second agent that tries to break it. If that agent can, the
task goes back to the builder with the reproduction, at most twice. After that, or without a clear
verdict, the task is blocked and `apply` prints the report: show it to the person and let them decide.
Without a verdict, unblocking the task has the next `apply` check the same build again.
`"qa_step": "off"` in `config.json` turns the step off. Turn it off only when the person asks.

The implementing agent follows [roles/implementer.md](roles/implementer.md): a red-green-refactor
loop and the smallest coherent change.

## 5. Static and runtime validation

Run [roles/linter.md](roles/linter.md), then [roles/qa.md](roles/qa.md). Route actionable failures
back to implementation and repeat. Do not promote a spec while validation is failing.

The check that `apply` runs covers one task. It is not this step: it sees one change, and it may have
been unable to run commands. If the `agentic-qa-kit` skills are available, use them for the QA
session, so that attempts and findings are kept as evidence. [federation.md](federation.md) says what to do
with a finding.

## 6. Acceptance and delivery

After QA passes, look at `built` for the requirement in `aio-sdlc view`. If its `missing` is empty,
show the person the code and the tests that the building agent named. When they agree, run
`aio-sdlc confirm <guid> --confirmed-by ... --reason "<their words>"`. It runs those tests, links the
code and records the evidence, so go to step 4. Otherwise:

1. Run `generate_reality` again, then review the mapping as in step 3. The person decides whether
   this code implements the node.
2. Record the evidence each acceptance criterion asks for with `dag-tool evidence record`, and run
   `generate_reality` again. Pick the level that the evidence shows: `tested` for an automated test,
   `behaviorally_verified` for a run of the real software end to end, `structural` for a file that
   exists, and `approved` for a judgment that a named person made.
3. Run `aio-sdlc apply` again. Work whose mapping and evidence are complete
   leaves the diff and waits for the person, unless `approval_mode` is `bypass`. This run also
   starts the next authorized task, if there is one.
4. Run `aio-sdlc approve` to list what waits. Show the person the result and its evidence. After
   they accept it, record that with `aio-sdlc approve "<task name>" --approved-by ... --rationale ...`.
   If they say that it misses a criterion, record that with `aio-sdlc refuse "<task name>"
   --criterion <id> --refused-by ... --reason "<their words>"` and return to step 4: the next `apply`
   gives an agent the reason. If it meets every criterion and they want something else, it is not a
   refusal. Revise the requirement, as [intent-node.md](intent-node.md) describes.
   If they report a problem with work they accepted earlier, find the criterion it breaks, confirm it
   with them, and record it with `aio-sdlc reopen "<requirement>" --criterion <id> --reported-by ...
   --reason "<their words>"`. A problem that breaks no criterion is a new requirement.
5. Run `dag-tool trace --intent-id <guid>` for the path from the stated want to its evidence.
6. Have the cartographer promote the accepted spec with the MCP tool, if there is one.
7. Follow [roles/scribe.md](roles/scribe.md) for user-facing documentation.
8. Follow [roles/devops.md](roles/devops.md) only for VCS actions authorized by the user.
9. When the accepted work is committed and merged, record where it went with `aio-sdlc deliver
   "<task name>" --commit <sha> --pull-request <link> --recorded-by ...`. Where a release counts as
   delivery, run it again with `--release <version>` once it is out. This only records: it never
   pushes, merges or releases. The record is written to `.aio-agentic-sdlc/evidence.json`, so that
   file needs a commit of its own afterwards.
10. Report artifacts, state transitions, and validation evidence.

To show the work on GitHub, follow [federation.md](federation.md).
