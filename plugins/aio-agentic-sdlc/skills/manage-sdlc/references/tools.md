# Tool map

Tool names may be namespaced by the host. Match them by the operation names below.

| Intent | MCP operation | CLI fallback |
| --- | --- | --- |
| Get next work | `get_next_task` | `agb next` |
| Add work | `add_task` | `agb add ...` |
| Update work | `update_task` | `agb update ...` |
| Change status | `update_task_status` | `agb status ...` |
| Remove work | `remove_task` | `agb remove ...` |
| Reprioritize | `prioritize_backlog` | `agb prioritize` |
| Add blocker | `block_task` | `agb block ...` |
| Generate framework document | `generate_document` | No manual-file fallback |
| Check PRD overlap | `check_duplicate_prd` | Use the Python API if MCP is unavailable; needs the `semantic` extra |
| Validate GUID links | `validate_traceability` | Use the Python API if MCP is unavailable |
| Generate Reality DAG | `generate_reality` | `dag-tool generate-reality ...` |
| Reconcile DAG identity evidence | `reconcile_dags` | `dag-tool reconcile ...` |
| Grade acceptance evidence | `reconcile_dags` with `include_acceptance` | `dag-tool reconcile --evidence .aio-agentic-sdlc/evidence.json ...` |
| Record acceptance evidence | CLI only | `dag-tool evidence record --project-path ... --intent-id ... --criterion-id ... --reference ... --level ...` |
| Visualize or compare canonical DAGs | `visualize_dag` | `dag-tool visualize --project-path ... --view ...` |
| Triage reconciliation drift | `triage_reconciliation_drift` | `dag-tool triage ...` |
| Record a person's triage decision | CLI only | `dag-tool triage-decide --subject-key intent:<guid> --classification ...` |
| Propose requirements from a product brief | CLI only | `dag-tool propose-brief --project-path . [--decision <id> --write]` |
| Show where the project stands and what comes next | CLI only | `aio-sdlc status` |
| Give a user interface the whole project as JSON | CLI only | `aio-sdlc view` |
| Draft a requirement from a person's words with a separate agent | CLI only, for a user interface. Draft it yourself when you talk with the person | `aio-sdlc propose "<their words>"` |
| Show the project as a page where the person answers | CLI only, the person starts it | `aio-sdlc ui` |
| Run the next authorized task | CLI only | `aio-sdlc apply` |
| Prove a finished build with its own tests, once a person agrees | CLI only | `aio-sdlc confirm <guid> --confirmed-by ... --reason ...` |
| List or accept finished work | CLI only | `aio-sdlc approve ["<task name>" --approved-by ... --rationale ...]` |
| Send finished work back | CLI only | `aio-sdlc refuse "<task name>" --criterion ... --refused-by ... --reason ...` |
| Report a problem with a requirement that works | CLI only | `aio-sdlc reopen "<requirement>" --criterion ... --reported-by ... --reason ...` |
| List accepted work, or record where it went | CLI only | `aio-sdlc deliver ["<task name>" --commit ... --recorded-by ...]` |
| Record how the framework is used, once a person opted in | CLI only | `aio-sdlc usage <enable\|disable\|purge\|feedback\|report\|publish>` |
| Explain one requirement from want to evidence | CLI only | `dag-tool trace --intent-id ...` |
| Export authorized work for GitHub | CLI only | `dag-tool export-abk ...` |
| Read QA findings and record what happens to each | CLI only | `dag-tool qa propose ...`, `dag-tool qa ask ...`, `dag-tool qa record ...` |
| Review a source mapping | `review_mapping` | `dag-tool mapping review ...` |
| Approve an exact reviewed mapping | `approve_mapping` | `dag-tool mapping approve ...` |
| Review a confirmed mapping receipt | `review_mapping_receipt` | `dag-tool mapping receipt review ...` |
| Refresh an exact reviewed receipt | `refresh_mapping_receipt` | `dag-tool mapping receipt refresh ...` |
| Create intent node | `create_intent_node` | `dag-tool intent create-node ...` |
| Change some texts of a requirement | CLI only | `dag-tool intent revise ...` |
| Replace a whole Intent IR | `set_intent` | `dag-tool intent set ...` |
| Record a person's answer to an open question | CLI only | `dag-tool intent answer ...` |
| Record what a person wants changed | CLI only | `dag-tool intent request-change ...` |
| Have a separate agent work those changes in | CLI only | `aio-sdlc revise` |
| Word a requirement for a person | CLI only | `dag-tool wording missing`, then `dag-tool wording set --file ...` |
| See whether any code looks like a requirement | CLI only | `dag-tool intent find-code --node-id ...` |
| Record a person's approval or rejection of intent | CLI only | `dag-tool intent decide ... [--not-built]`. An approval first prints what to show them, then needs `--seen <code>` |
| Relate two intent nodes | CLI only | `dag-tool edge add ...` |
| Inventory legacy intent | Not yet exposed | `dag-tool intent inventory ...` |
| Plan legacy Intent IR migration | Not yet exposed | `dag-tool intent plan-migration ...` |
| Apply legacy Intent IR migration | Not yet exposed | `dag-tool intent apply-migration ...` |
| Validate Intent IR | `validate_intent` | `dag-tool validate-intent --file ...` |
| Review Intent IR | `review_intent` | `dag-tool intent-summary --file ...` |
| Check Intention DAG consistency | `check_intent_consistency` | `dag-tool check-consistency --file ...` |
| Promote accepted spec | `promote_spec` | No manual-move fallback |

Always pass an absolute `project_path` to tools that accept it. For `generate_document`, also pass
the absolute project root so its containment checks apply to the target repository instead of the
MCP process location. The fixed `backlog://current` and `backlog://hierarchy-rules` resources do
not accept a project path; they resolve against the MCP server's launch directory. Prefer the
project-aware tools when that directory is not the target repository.

Treat warnings and MCP error results as failed operations. Expected domain, validation, and
guarded-path failures preserve a bounded explanatory message; unexpected failures are sanitized.
Re-read state after a write before claiming success. Do not fall back to manual edits for protected
state.

Run drift triage after safe reconciliation and before creating or selecting implementation work.
Review-required, draft, rejected, or missing Intent IR cannot authorize implementation. Explicit
triage decisions must match their subject's current facts and include concrete evidence, an actor,
and a timezone-aware timestamp. Only `missing_implementation` on approved intent may be routed to the
implementer; tooling drift goes to the framework, and obsolete or unapproved intent goes back to
Intake/Architecture.

Use `visualize_dag` for read-only `intention`, `reality`, or `comparison` views; no raw-YAML review
is required. Prefer name-first `human` output for a concise brief, `mermaid` for a graph, and `json`
for complete limits, totals, truncation, and evidence. Keep `max_items`, `max_edges`, and
`max_candidates` bounded. Exact source locations are available only when fresh in-memory Reality
generation exactly matches the loaded canonical Reality DAG; visualization does not establish
behavioral verification.

Mapping is a review-first approval gate for observed Python, TypeScript and JavaScript classes, functions and modules, and agent definitions. Before
asking for identity approval, present a human or Mermaid `comparison` from `visualize_dag`, then run
`review_mapping` immediately before presenting the decision. The decision brief must show intended
responsibility and acceptance criteria, actual symbol documentation and public API, related tests,
and unresolved gaps. Test references are not proof, and mapping approval links identity rather than
approving behavior, requirements, or Intent. Show GUIDs and the digest last as audit inputs.

Omitting `candidate_reality_id` keeps automatic name matching. For a differently named symbol, pass
one exact current observed Reality GUID to `review_mapping`; if the human approves that exact
digest, pass the same candidate and `selection_mode="explicit_observed_guid"` to `approve_mapping`.
Never trust or invent source metadata outside the fresh report.

For one confirmed marker with a stale adjacent receipt, call `review_mapping_receipt` and present
its read-only maintenance brief. Call `refresh_mapping_receipt` only after an authorized human
separately approves that exact fresh digest. Refresh preserves the marker and replaces only the
receipt. The evidence hashes the whole annotation-neutral file, so unrelated same-file edits also
make a receipt stale.

Every candidate or receipt digest requires separate human approval; one approval never authorizes
another digest. Reviews do not mutate source or canonical state. Never approve ambiguous,
unsupported, stale, or mismatched evidence, and never fall back to manual marker or receipt edits.
