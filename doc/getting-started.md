# Your first requirement

This takes one requirement through the whole loop in your own Python or
TypeScript project. To watch it happen in a throwaway project first, run
`dag-tool demo`.

You make four decisions along the way: approve the intent, confirm that the work
is missing, confirm which code implements it, and accept the result. An agent
can run every command, but it should record a decision only after you make it.

## Set up

```bash
uv tool install git+https://github.com/aegolius-labs/aio-agentic-sdlc
cd your-project
aio-sdlc init
dag-tool doctor
```

`init` keeps local state out of Git with `.aio-agentic-sdlc/.gitignore`. Commit
everything else it creates.

Choose the agent that does the work in `.aio-agentic-sdlc/config.json`, by adding
`"runtime": "claude-code"` or `"runtime": "codex"`. See
[Choosing an Agent Runtime](../README.md#choosing-an-agent-runtime), or
[run it on a local model](local-models.md).

If you use the plugin for [Claude Code](claude-code-plugin.md),
[Codex](codex-plugin.md) or [Antigravity](antigravity-plugin.md), say what you
want and the agent follows the steps below with you.

## 1. State what you want

Write the requirement as Intent IR in `intent.json`. The
[intent node guide](../plugins/aio-agentic-sdlc/skills/manage-sdlc/references/intent-node.md)
has a complete example to copy. Pick a new UUID for the node.

```bash
dag-tool intent create-node --file .aio-agentic-sdlc/intention-dag.yaml \
  --node-id <guid> --type component --name "Invoice Export" --payload-file intent.json
dag-tool intent-summary --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid>
```

**Decision 1: is this what you want?**

```bash
dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --decided-by "Your Name" --decided-at 2026-01-15T12:00:00Z \
  --rationale "Says what we want." --expected-revision 1
```

## 2. Compare it with the code

```bash
dag-tool generate-reality --dir . --system "<your project folder's name>" \
  --output .aio-agentic-sdlc/reality-dag.yaml
dag-tool triage --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml
```

**Decision 2: is it really missing?**

```bash
dag-tool triage-decide --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --decisions .aio-agentic-sdlc/changes/decisions.json \
  --subject-key intent:<guid> --classification missing_implementation \
  --rationale "Nothing implements it yet." --evidence src/ \
  --decided-by "Your Name" --decided-at 2026-01-15T12:05:00Z
```

## 3. Let the agent build it

```bash
aio-sdlc apply --decisions .aio-agentic-sdlc/changes/decisions.json
```

Run the project's tests, then run the `generate-reality` command from step 2
again.

If the agent finds that the requirement can't be built as written, `apply` says
why and holds the task. Revise the requirement, or run `aio-sdlc plan` to have
the Architect propose a revision. Then approve it and repeat decision 2.

## 4. Show that it is done

```bash
dag-tool mapping review --project-path . --intent-id <guid>
```

**Decision 3: is this the code that implements it?** Approve with the two audit
values the review prints last:

```bash
dag-tool mapping approve --project-path . --intent-id <guid> \
  --candidate-reality-id <candidate> --evidence-digest <digest> \
  --approved-by "Your Name" --approved-at 2026-01-15T13:00:00Z \
  --rationale "This class is the export."
```

If the review finds no candidate because the code has another name, find its GUID
in `reality-dag.yaml` and pass it to `mapping review` with
`--candidate-reality-id`. Then add `--selection-mode explicit_observed_guid` when
you approve.

Record the evidence each acceptance criterion asks for, run `generate-reality`
again, then apply once more so the task leaves the diff:

```bash
dag-tool evidence record --project-path . --intent-id <guid> \
  --criterion-id INVOICE-EXPORT-AC1 --reference test:invoice-csv-export \
  --level tested --locator test/invoice-export.test.ts \
  --summary "Exports one row per invoice." \
  --recorded-by "Your Name" --recorded-at 2026-01-15T13:05:00Z
aio-sdlc apply --decisions .aio-agentic-sdlc/changes/decisions.json
```

**Decision 4: do you accept the result?**

```bash
aio-sdlc approve
aio-sdlc approve "<task name>" --approved-by "Your Name" --rationale "It works."
dag-tool trace --intent-id <guid>
```

`trace` explains the requirement from what you asked for to the evidence that it
is done.
