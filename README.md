# aio-agentic-sdlc

An agentic SDLC framework whose backlog is the computed diff between an Intention DAG (what the software should be) and a Reality DAG (what it is). A person states what they want, the framework records it as approved intent, and agents work the diff until Reality satisfies it. See [doc/VISION.md](doc/VISION.md) for the goal and [ROADMAP.md](ROADMAP.md) for how far it has come.

To use it on your own project, follow [Your first requirement](doc/getting-started.md).

The diff's work items are held in a strict, deterministic JSON backlog instead of Markdown files that an LLM must re-prioritize. A deterministic Impact/Effort/Dependency scoring engine orders them: it calculates recursive dependency scores, sorts topologically so prerequisites come first, and generates human-readable Markdown exports.

Two companion kits federate with the framework and also work on their own: [agentic-backlog-kit](https://github.com/aegolius-labs/agentic-backlog-kit) projects the work one way onto GitHub Issues and Projects, and [agentic-qa-kit](https://github.com/aegolius-labs/agentic-qa-kit) returns QA evidence. [doc/authority-model.md](doc/authority-model.md) defines how they compose.

## Architectural Highlights

The `aio-agentic-sdlc` framework includes several built-in features that ensure deterministic, secure, and traceable agentic operations:

- **Canonical GUID Traceability**: Node IDs map natively and consistently across your PRDs, codebase comments, and DAG structures.
- **QA Sandbox Convention**: The `sdlc_qa` role is instructed to keep its scratch files, logs and temporary scripts under a gitignored `.qa-sandbox/<session-id>/` folder, which Reality generation skips. This is a rule the role follows, not an enforced isolation boundary.
- **MCP Server Integration**: The official Python MCP SDK v2 `MCPServer` exposes the Agentic Backlog server over stdio with 24 tools, two resources, and one prompt; the two additive tools maintain source-identity receipts.
- **Versioned Local State**: The execution backlog uses explicit schema and revision numbers, atomic replacement, stale-writer protection, and a local transaction audit log.
- **Auditable Intent IR**: Intention nodes can preserve source provenance, assumptions, ambiguities, confidence, evidence-bound acceptance criteria, revision history, and approval state in a strict versioned schema.
- **Evidence-Gated Reconciliation**: GUID matches are confirmed deterministically, structural matches remain review candidates, and unmatched Reality observations never become deletion work by default.
- **Read-Only DAG Visualization**: Name-first human, safe Mermaid, and JSON views compare bounded Intention and Reality evidence without exposing raw YAML or mutating framework state.
- **Approval-Aware Drift Triage**: Safe-plan work is withheld from implementation until accepted intent, Reality observability, and digest-bound classification evidence agree.
- **SDLC Scribe Agent**: An automated Scribe agent executes before the DevOps agent steps to ensure user-facing documentation (like this README) stays perfectly aligned with the codebase's true reality.

## Licensing

This project is source-available, not open source. Noncommercial use is granted under the
**PolyForm Noncommercial License 1.0.0**; see [LICENSE.md](LICENSE.md).

Any use in or for a for-profit operation requires a separate paid commercial license from
Aegolius Labs. See [COMMERCIAL.md](COMMERCIAL.md).

## Installation & Configuration

Because `aio-agentic-sdlc` is an agentic-first toolkit, the easiest way to install and integrate the MCP Server into your IDE (VS Code, Cursor, Windsurf, Claude Desktop) is by using `uvx` to fetch the server directly from GitHub. This requires **zero local installation**.

The package supports `mcp>=2.0.0,<3`; the reviewed development lock resolves MCP 2.0.0. The
launcher remains stdio-based, so existing host configuration does not need a transport change for
the SDK v2 migration.

Semantic PRD search (`check_duplicate_prd`) is an optional extra because it pulls in
`sentence-transformers`, torch and `sqlite-vec`, which would otherwise dominate every first start. Install it with
`uvx --from "aio-agentic-sdlc[semantic] @ git+https://github.com/aegolius-labs/aio-agentic-sdlc" aio-agentic-sdlc-mcp`;
without it, the other tools work and that one reports how to enable it.

Semantic PRD search also requires Python's SQLite extension-loading support for `sqlite-vec`.
Some macOS Python builds omit it; installing the Python package alone does not add that support.
Use a UV-managed interpreter (`uvx --managed-python --python 3.12 --from
"aio-agentic-sdlc[semantic] @ git+https://github.com/aegolius-labs/aio-agentic-sdlc" aio-agentic-sdlc-mcp`) or another
extension-capable Python build. For development, select it with
`uv sync --managed-python --python 3.12 --frozen --group dev`. CI uses this managed runtime on
all three platforms and exercises real SQLite vector queries; it does not skip semantic search.
See the [SQLite requirement](https://alexgarcia.xyz/sqlite-vec/python.html#macos-blocks-sqlite-extensions-by-default)
and [UV interpreter selection](https://docs.astral.sh/uv/concepts/python-versions/#requiring-or-disabling-managed-python-versions).

### Codex plugin

Codex users can install the repository-scoped plugin from `.agents/plugins/marketplace.json`. It
packages the `manage-sdlc` workflow skill and starts this project's MCP server through UV. See the
[Codex plugin guide](doc/codex-plugin.md) for the architecture, local installation, migration map,
and validation commands.

### Antigravity plugin

Antigravity users can run `agy plugin install https://github.com/aegolius-labs/aio-agentic-sdlc`.
It installs the same `manage-sdlc` skill and MCP server. See the
[Antigravity plugin guide](doc/antigravity-plugin.md).

Every plugin also carries `report-aegolius-bug`. With your permission, asked once, an agent files
defects in this framework with its maintainers. See
[bug reports from agents](https://github.com/aegolius-labs/.github/blob/main/docs/bug-reports.md).

Add the following to your IDE's `mcp.json` or equivalent configuration file:

```json
"mcpServers": {
  "aio-agentic-sdlc": {
    "command": "uvx",
    "args": [
      "--from",
      "git+https://github.com/aegolius-labs/aio-agentic-sdlc",
      "aio-agentic-sdlc-mcp"
    ]
  }
}
```

The two fixed resources, `backlog://current` and `backlog://hierarchy-rules`, read the repository
that was the MCP server's working directory when it started. Tools that accept `project_path`
should receive an absolute repository path and are the safer choice when one server may address a
different checkout. See the [Codex plugin guide](doc/codex-plugin.md#mcp-sdk-v2-runtime-contract)
for the verified protocol contract and validation commands.

### Global Installation (Optional)

If you plan to use the CLI frequently and prefer not to type the full `uvx` GitHub URL every time, you can permanently install the CLI globally using `uv`:

```bash
uv tool install git+https://github.com/aegolius-labs/aio-agentic-sdlc
```

Once installed, you can invoke the CLI natively:

```bash
agb init
dag-tool doctor
```

[Your first requirement](doc/getting-started.md) goes on from here.

*(Note: `aio-agentic-sdlc` can also be used if you prefer the full name)*

`aio-sdlc ui` shows your projects as a page in your browser and records your answers. It works on a
phone too. `aio-sdlc ui --sample <empty folder>` gives you a made-up project to try. See
[the page](doc/ui.md).

`init` asks for a hierarchy and a validation mode only when it runs in a
terminal. An agent or script gets the defaults (simple hierarchy, flex
validation) without a prompt, or can choose them explicitly:

```bash
agb init --hierarchy deep --validation strict
agb init --yes   # never prompt, even in a terminal
```

The backlog starts empty, because work comes from the diff. `init` imports only
tasks you already listed in Open-Spec or Spec-Kit files, and `--empty` skips
those too. It also writes a short skill for agents that lack the plugin, and a
`.gitignore` for the local state.

To set up the companion kits in the same step, use `setup` instead. It runs `init`
with the defaults, says which kits are installed, and prints the install commands
for a missing one. It installs nothing itself and never writes to GitHub:

```bash
agb setup --host claude-code --use agentic-backlog-kit --decline agentic-qa-kit
```

### Choosing an Agent Runtime

`aio-sdlc apply` and the document step of `aio-sdlc plan` hand work to an agent.
For `plan`, the agent only replies with the requirements it found in a document, and
the framework writes them, so it needs no permission to run a command.
Which agent runs it is configuration, so you install only what your host needs.
`aio-sdlc setup --host claude-code` or `--host codex` sets it when nothing is set.
To change it, edit `.aio-agentic-sdlc/config.json`:

```json
{ "runtime": "claude-code" }
```

- `claude-code` runs Claude Code headless: `claude -p --permission-mode
  acceptEdits`, with the instructions and task on stdin. A headless run denies
  every tool call that needs approval, so the permission mode is what lets the
  agent edit files in the project. Other shell commands and network access
  stay denied, and so is any change under `.aio-agentic-sdlc/`. By default the
  agent can't run the project's tests. To let it, list the exact commands:
  `"agent_commands": ["npm test"]`. Arguments may follow a listed command. This
  also means that code the agent wrote runs on your machine without asking you.
- `codex` runs Codex headless: `codex exec --sandbox workspace-write -`, with
  the same input. Codex's default sandbox is read-only, so the flag is what
  lets the agent write in the project. Network access stays off. Codex runs
  only inside a Git repository.
- `command` runs any other agent CLI with the instructions and task on stdin.
  `runtime_command` is its argv, for example `["my-agent", "run", "-"]`. The
  CLI must be able to edit files without asking. This is also how you
  [run the agent on a local model](doc/local-models.md) through Unsloth or Ollama.
- `antigravity` uses the Google Antigravity SDK. It's an optional extra:
  `uv tool install 'aio-agentic-sdlc[antigravity] @ git+https://github.com/aegolius-labs/aio-agentic-sdlc'`.
  When that SDK is installed and nothing is configured, it's the default.

`AIO_SDLC_RUNTIME` and `AIO_SDLC_RUNTIME_COMMAND` override the file for one
shell. The MCP server and every other command need no runtime. A runtime only
does the work: a task still completes only once it leaves the diff.

### Migrating an Existing Checkout

Before using a project created with the former root-level layout, run:

```bash
aio-sdlc migrate-state
```

The command moves recognized framework state into `.aio-agentic-sdlc/`: root
`backlog.json`, `.aio-agentic-sdlc.json`, `intention-dag.yaml`,
`reality-dag.yaml`, and the former `.aio-sdlc` audit/legacy state. The retired
GitHub configuration is removed while hierarchy and validation settings are
preserved with local mode enforced. Each moved file is recorded with hashes in
the canonical audit log before backlog schema migration continues.

Migration fails without choosing a winner when both old and new paths exist,
when a source is a symlink, or when its content is not a valid framework
artifact. Normal state commands also fail with a migration instruction instead
of silently starting an empty backlog. Generic host directories such as
`specs/`, `changes/`, `archive/`, `inbox/`, and `research-spikes/` are never
claimed automatically. The migrator bridges the former and current state and mapping locks,
discards known obsolete lock files after release, removes `.aio-sdlc/` when it
is empty, and reports rather than deletes any unknown entries that remain.

### Zero-Install Execution (via uvx)

If you prefer not to install the CLI globally, you can execute commands entirely on-the-fly directly from GitHub:

```bash
uvx --from git+https://github.com/aegolius-labs/aio-agentic-sdlc agb init
uvx --from git+https://github.com/aegolius-labs/aio-agentic-sdlc agb export
```

### Check the installation

```bash
dag-tool doctor
```

`doctor` is read-only. It confirms the entry points are installed, performs a
real MCP handshake with the installed server, and loads the project's state
files when run inside a project. It exits 1 on any failure. The
[installation and release contract](doc/install-contract.md) lists what stays
stable across releases, and [recovery procedures](doc/recovery.md) explain each
refusal the tooling can give and how to recover. [What using the framework
on itself has shown](doc/dogfooding.md) covers what it caught and what is still
unproven.

To help the maintainers see how the framework is used, a project can opt in to a
local record of command names and outcomes ([usage evidence](doc/usage-evidence.md)).
It is off by default.

### Check the node markers

```bash
dag-tool guids
```

`guids` lists every Intention GUID the project's files claim: the
`# aio-sdlc-node:` comments in Python and `// aio-sdlc-node:` comments in
TypeScript and JavaScript, read with Tree-Sitter so a marker
inside a string never counts, and `metadata.node_id` or `aio-sdlc-node` in the
frontmatter of agent definitions under `.agents/agents/`. It exits 1 when a
marker is not a UUID, a GUID is claimed twice, or a GUID is not an Intention
DAG node. It is read-only and never writes a marker.

## See the whole loop in one command

`dag-tool demo` builds a throwaway project and takes one requirement through
the full loop with the public commands: Intake records a want as intent, you
approve it, triage asks whether the implementation is missing and you decide,
`aio-sdlc apply` hands the authorized task to an agent, you approve which code
implements it, the tests run and their result is recorded as evidence, you
accept the result, the task leaves the diff, and you approve its completion.

```bash
uv run dag-tool demo --directory ./loop-demo --approver "Your Name"
```

It stops at each of the five approval gates and asks you, and records your
name on each approval. It ends by writing `TRACEABILITY.md`, a plain-language
report of the requirement from the stated want to its evidence. The agent is
a scripted stand-in by default, so the demo needs no model access; pass
`--agent-command "claude -p --permission-mode acceptEdits"` to have Claude
Code do the implementation.
`--yes` approves every gate without asking, for unattended runs only.

The same commands work on your own project:

```bash
uv run dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision 1
# That prints the requirement and a code. Approve exactly that text:
uv run dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision 1 --seen <code> --not-built \
  --decided-by "Your Name"
# Only when some code looks like the requirement, so that yes covered the approval alone:
uv run dag-tool triage-decide --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --subject-key intent:<guid> --classification missing_implementation \
  --rationale "Nothing implements it yet." --evidence src/ \
  --decided-by "Your Name"
uv run dag-tool trace --intent-id <guid>
```

### The Approval Gate

Work that leaves the diff does not complete on its own. Its task waits,
blocked as awaiting approval, until a person approves it:

```bash
uv run aio-sdlc approve                      # list the work awaiting approval
uv run aio-sdlc approve "<task name>" --approved-by "Your Name" \
  --rationale "The evidence is recorded and the result is what we wanted."
```

The approval is recorded on the task. Setting the status to `Completed` or
removing the blocker by hand is refused. For continuous delivery, set
`"approval_mode": "bypass"` in `.aio-agentic-sdlc/config.json` and work
completes as soon as it leaves the diff. Any other value is refused.

If the work misses an acceptance criterion, send it back with your reason:

```bash
uv run aio-sdlc refuse "<task name>" --criterion <id> --refused-by "Your Name" \
  --reason "It leaves out refunded invoices."
```

The requirement returns to the diff, and the evidence that missed the problem
can't close it again.

A problem that shows up after you accepted the work is reported the same way, by the
requirement's name:

```bash
uv run aio-sdlc reopen "<requirement>" --criterion <id> --reported-by "Your Name" \
  --reason "Refunded invoices are missing since the new export."
```

### The QA Step

After an agent builds a task, `aio-sdlc apply` starts a second agent that tries
to break it. A failure with a reproduction goes back to the builder, at most
twice, and then to you. The second agent can't approve anything. It costs at
least one more agent run for each task. To turn it off, set `"qa_step": "off"` in
`.aio-agentic-sdlc/config.json`.

### The Delivery Record

`aio-sdlc deliver "<task name>" --commit <sha> --recorded-by "Your Name"`
records which commit carries accepted work, optionally with `--pull-request` and
`--release`. `init` asks whether a merge or a release counts as delivered in your
project and stores the answer as `delivered_when` in `config.json`. A project set
up before 0.62.0 adds it there, as `"merge"` or `"release"`.

### Triage decisions

`triage-decide` binds each decision to a digest of its own subject: the
Intention node or relationship, its safe action and the evidence recorded for
it. The decision stays valid until that subject changes. Then triage reports
it under "Decisions to revisit" and asks for that subject alone again, so an
old decision is never re-bound to a new state. Decision files from before
this (`schema_version` 1) still bind to the whole plan digest.
Generate Reality from the project root (`dag-tool generate-reality --dir .
--system "<Intention DAG name>"`): mapping review observes the same root, so
the Reality GUIDs then agree.

## Measure intent translation

A versioned golden corpus of 14 requests says what a faithful translation
into Intent IR must contain. `dag-tool benchmark-intent` scores translations
against it for omissions, inventions, dependency errors, unjustified
completion (self-approval or self-resolved ambiguity), stability across runs,
and correction after feedback. Matching is deterministic keyword matching, so
no model judges a model.

```bash
uv run dag-tool benchmark-intent run --agent-command "claude -p" --output runs/1
uv run dag-tool benchmark-intent run --agent-command "claude -p" --output runs/2
uv run dag-tool benchmark-intent score --translations runs/1 --translations runs/2
```

`score` exits 1 when a threshold in the corpus fails. CI scores the packaged
reference translations and a negative control for every metric; it doesn't
call a model.

## Spec-Driven Development (SDD)

`aio-agentic-sdlc` utilizes its own Spec-Driven Development (SDD) framework to bridge the gap between high-level architectural planning and deterministic code execution.

Instead of relying on token-heavy LLM context windows or external integrations, the framework strictly enforces:

- **Intention DAG (I-DAG)**: A graph-based structural representation of planned features and dependencies.
- **Reality DAG (R-DAG)**: A deterministic reflection of the actual codebase logic.
  Python, TypeScript and JavaScript are observed in one shared ontology:
  modules, classes, functions and methods, with `contains` and `depends_on`
  edges. TypeScript-only concepts such as interfaces, type aliases, enums and
  `.d.ts` files are not observed, and a `// aio-sdlc-node: <uuid>` comment marks
  identity the way `# aio-sdlc-node:` does in Python. `dag-tool mapping`
  reviews and approves symbols in all three. `dag-tool generate-reality` names the
  source files in other languages, because their code looks missing to the framework.
- **Canonical Traceability**: PRDs in `.aio-agentic-sdlc/specs/` are anchored to both DAGs using `aio-sdlc-node` GUID tags, allowing subagents to detect architectural drift and execute Just-In-Time (JIT) TDD loops from explicit evidence.

Intent IR can be validated strictly or reviewed without reading raw YAML:

```bash
uv run dag-tool intent create-node --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --type component --name "Capability" --payload-file intent.json
uv run dag-tool validate-intent --file .aio-agentic-sdlc/intention-dag.yaml
uv run dag-tool intent-summary --file .aio-agentic-sdlc/intention-dag.yaml
uv run dag-tool check-consistency --file .aio-agentic-sdlc/intention-dag.yaml
```

`check-consistency` reports internal contradictions in the Intention DAG without mutating it:
duplicate or overlapping nodes, approval states that contradict across relationships, inverted or
ambiguous containment, open ambiguities on approved intent, and acceptance criteria that only
restate the description. Findings are advisory; `--strict` exits non-zero on error-severity
findings. Whether two prose statements contradict in meaning is not judged.

Use `--allow-partial` during migration while legacy nodes do not yet contain Intent IR. Strict
validation remains the default.

Legacy DAGs can be compiled and migrated without hand-editing canonical YAML:

```bash
uv run dag-tool intent inventory --project-path . --max-items 100
uv run dag-tool intent plan-migration --project-path . \
  --recorded-at <timezone-aware-iso-timestamp> \
  --actor <actor> \
  --generator-version <version> \
  --output .aio-agentic-sdlc/changes/legacy-intent-ir-migration/plan.json
uv run dag-tool intent apply-migration --project-path . \
  --plan-file .aio-agentic-sdlc/changes/legacy-intent-ir-migration/plan.json
```

The deterministic compiler preserves exact legacy descriptions and relationship evidence. It
does not infer semantic completeness: every migrated payload retains an open ambiguity and the
`review_required` approval state. Apply is all-or-nothing and rejects stale plans or protected
output paths before changing canonical state. It also recompiles the expected plan, so editing and
re-digesting a valid payload cannot bypass the deterministic compiler. Source identities hash the
validated DAG content model rather than checkout bytes, so equivalent LF and CRLF files share one
identity. Inventory, planning, migration, single-node Intent updates, structural DAG commands, and
legacy ID migration coordinate on the same per-DAG lock.

Reconcile identity evidence before creating an execution backlog:

```bash
uv run dag-tool reconcile \
  --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --max-items 100 \
  --max-candidates 20
uv run dag-tool diff \
  --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --max-tasks 100 \
  --max-candidates 20
uv run dag-tool triage \
  --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --max-items 100
```

Inspect the same canonical workspace without reading raw DAG YAML:

```bash
uv run dag-tool visualize --project-path /absolute/project \
  --view comparison --max-items 100 --max-edges 200 --max-candidates 20 \
  --format human
uv run dag-tool visualize --project-path /absolute/project \
  --view comparison --focus-node <guid> --depth 1 --format mermaid
```

Visualization is read-only and available through the equivalent `visualize_dag` MCP tool. Human
output leads with names and classifications; Mermaid uses synthetic identifiers and escaped,
bounded labels. Use JSON to inspect complete totals, truncation, reconciliation details, and exact
source locations. Source locations are included only when fresh in-memory Reality generation
exactly matches the loaded canonical Reality DAG, and visualization never claims behavioral
verification. See [DAG visualization and comparison](doc/dag-visualization.md) for view semantics,
bounds, self-dogfood commands, and the mapping-review workflow.

Reconciliation and safe diffing are read-only. Safe diffing is the default: it asks for mapping review or additional
implementation evidence rather than interpreting a missing GUID as permission to create or delete
code. The historical structural algorithm requires the explicit `--mode legacy-structural` option.
Both top-level records and nested candidate identities are bounded while complete totals and
truncation metadata remain visible. Report output refuses to overwrite DAG, backlog, audit, or lock
state.

Triage is also read-only. It automatically withholds draft, review-required, rejected, or missing
Intent IR as `obsolete_or_unapproved_intent`; it does not turn those nodes into coding work.
Relationships whose endpoint intent is unapproved are withheld, and relationship shapes the
Reality parser cannot emit are classified as `framework_tooling_drift`. Remaining approved gaps
require a `TriageDecisionSet` whose digest matches the exact validated Intention and Reality
content. Only an explicit `missing_implementation` decision on approved intent is marked actionable.
The default human view presents names and reasons first and leaves GUIDs and hashes in its final
audit section. Use `--format json` for automation, `--decisions <file>` for explicit classifications,
and `--output <file>` for an atomically written derived report.

Map one unique class, function, module or agent definition only through a fresh review followed by a separate human
approval. Automatic name matching remains the default:

```bash
uv run dag-tool mapping review --project-path /absolute/project --intent-id <guid>
# Machine consumers can request the complete report explicitly:
uv run dag-tool mapping review --project-path /absolute/project --intent-id <guid> --format json
uv run dag-tool mapping approve --project-path /absolute/project --intent-id <guid> \
  --candidate-reality-id <reviewed-guid> --evidence-digest <reviewed-digest> \
  --approved-by <identity> \
  --rationale "Why this exact source symbol is the intended identity boundary"
```

When the intended responsibility and implementation symbol have different names, nominate an
exact GUID from the current Reality observations during review and replay that selection mode only
after a human approves the resulting digest:

```bash
uv run dag-tool mapping review --project-path /absolute/project --intent-id <guid> \
  --candidate-reality-id <observed-reality-guid>
uv run dag-tool mapping approve --project-path /absolute/project --intent-id <guid> \
  --candidate-reality-id <reviewed-guid> --evidence-digest <reviewed-digest> \
  --selection-mode explicit_observed_guid \
  --approved-by <identity> \
  --rationale "Why this exact source symbol is the intended identity boundary"
```

Find stale receipts first. `check` is read-only, scans every Python source, and exits 1 when a
receipt is stale or no longer validates (`--warn-only` reports without failing, and
`--format github` emits pull request annotations):

```bash
uv run dag-tool mapping receipt check --project-path /absolute/project
```

Review and refresh a stale receipt for an already confirmed marker as another two-step decision:

```bash
uv run dag-tool mapping receipt review --project-path /absolute/project --intent-id <guid>
uv run dag-tool mapping receipt refresh --project-path /absolute/project --intent-id <guid> \
  --evidence-digest <reviewed-digest> \
  --approved-by <identity> \
  --rationale "Why the refreshed evidence preserves this source identity"
```

Review regenerates Reality in memory and defaults to a human decision brief. The brief puts the
intended responsibility, acceptance criteria, relationships, implementation documentation, public
API, and related tests ahead of GUIDs and hashes. Related tests are references, not proof; mapping
approval links source identity and does not approve the Intent IR or claim behavioral completion.
The machine report and its digest bind the reviewed intent semantics and the exact source evidence
without changing canonical state. Approval repeats that review under a dedicated lock, rejects
stale or ambiguous evidence, atomically inserts the canonical marker and audit receipt, and rolls
back unless a fresh scan confirms the intended GUID at the same symbol.

Explicit candidate review and receipt review are read-only. Each exact digest requires its own
human approval; approval of one candidate or receipt never authorizes another. Receipt refresh
preserves the canonical marker and replaces only its adjacent receipt. A receipt binds to its
mapped symbol's own source, decorators included, so editing the rest of the file leaves it fresh
and any edit inside the symbol makes it stale. Receipts written before 2026-11-09 bind to the whole
file until refreshed. See [what can be mapped](doc/mapping-review.md#what-can-be-mapped). Use these tools or their
Python API equivalents—never insert, replace, or repair mapping markers and receipts manually.

### Projecting work to GitHub (Seam A)

`agentic-backlog-kit` shows the work on GitHub Issues and Projects. Export the
work that drift triage authorizes into the kit's manifest, then plan and apply
it with the kit as usual:

```bash
uv run dag-tool export-abk \
  --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --base-manifest backlog/manifest.json --output backlog/manifest.json
```

The export never calls GitHub. Pass `--observed-state` with an `abk observe`
document so finished items drop out once their issues are closed. The contract
is in `doc/authority-model.md`.

### Choosing the disposition of QA findings (Seam B)

`agentic-qa-kit` supplies confirmed findings as evidence; this framework
chooses what happens to each. Propose, then record what a person chose:

```bash
uv run dag-tool qa propose --project-path . --findings findings.json
uv run dag-tool qa record --project-path . --findings findings.json \
  --session-id <session> --finding-id <finding> --disposition revert-node \
  --criterion-id <criterion> --reason "Why" --recorded-by <identity> \
  --approved-by <person>
```

`revert-node` reopens one acceptance criterion of an approved node, so the
node returns to the diff until fresh evidence meets it. It never edits the
Intention DAG.

A defect that no approved requirement covers waits for a person:

```bash
uv run dag-tool qa ask --project-path . --findings findings.json
```

Each such finding goes to `.aio-agentic-sdlc/inbox/findings/` with its
reproduction and the two answers. `new-requirement` drafts a requirement that
quotes the person and still needs their approval. `leave` records why the defect
stays. The contract is in `doc/authority-model.md`.
