# Your first requirement

This takes one requirement through the whole loop in your own Python,
TypeScript or JavaScript project. To watch it happen in a throwaway project first, run
`dag-tool demo`.

You make three decisions along the way: approve the intent, confirm which code
implements it, and accept the result. When some code looks like it already does
what you ask, you also say whether it does. An agent
can run every command, but it should record a decision only after you make it.

## Set up

```bash
uv tool install git+https://github.com/aegolius-labs/aio-agentic-sdlc
cd your-project
aio-sdlc setup --host claude-code --delivered-when merge
dag-tool doctor
```

`--host` is the agent you use: `claude-code`, `codex` or `antigravity`. For the
first two, `setup` also makes it the agent that builds the work, unless you chose
another one before. Antigravity needs its optional SDK for that. `setup` also
says which companion kits are installed and how to install a missing one.

`--delivered-when` says when finished work counts as delivered: at `merge`, for
work that isn't published, or at `release`. To be asked instead, run
`aio-sdlc init` first.

At any point, `aio-sdlc status` shows where the project stands and what comes
next.

`setup` keeps local state out of Git with `.aio-agentic-sdlc/.gitignore`. Commit
everything else it creates.

To have another agent build the work, change `"runtime"` in
`.aio-agentic-sdlc/config.json`. See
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
  --node-id <guid> --type component --name "Invoice Export" \
  --description "Exports invoices as CSV files." --payload-file intent.json
dag-tool intent-summary --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid>
```

Then see whether any code looks like it:

```bash
dag-tool intent find-code --node-id <guid>
```

Answer each open question first. A requirement can't be approved while one is open:

```bash
dag-tool intent answer --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --question "<the question, word for word>" --answer "Your answer" \
  --answered-by "Your Name" --expected-revision 1
```

Each answer adds a revision, so the next command needs the new number.

**Decision 1: is this what you want?** If nothing looks like it, your yes also
confirms that it isn't built yet:

```bash
dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision <revision>
```

That records nothing. It prints the requirement and a code. Read it, then approve
exactly that text:

```bash
dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision <revision> --seen <code> --not-built \
  --decided-by "Your Name"
```

The command reads your code again before it records that. The match goes by the
words of the requirement's name, so code that does the same under other words
isn't noticed. If you know of such code, leave out `--not-built` and go through
step 2.

## 2. If some code looks like it

Skip this step when the last command said that it can be built now. Otherwise
only your approval was recorded. Compare the requirement with the code:

```bash
dag-tool generate-reality --dir . --system "<your project folder's name>" \
  --output .aio-agentic-sdlc/reality-dag.yaml
dag-tool triage --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml
```

If `generate-reality` says that a language is not read yet, look for the
requirement in that code yourself: whatever is written in it looks missing.

Then say whether it is really missing:

```bash
dag-tool triage-decide --intention .aio-agentic-sdlc/intention-dag.yaml \
  --reality .aio-agentic-sdlc/reality-dag.yaml \
  --subject-key intent:<guid> --classification missing_implementation \
  --rationale "Nothing implements it yet." --evidence src/ \
  --decided-by "Your Name"
```

Your decisions are kept in `.aio-agentic-sdlc/changes/decisions.json`, where the
other commands find them. Commit that file.

## 3. Let the agent build it

```bash
aio-sdlc apply
```

A second agent then tries to break what the first one built. If it can, the task
goes back to the builder with the reproduction, at most twice. Then `apply` stops
and shows you the report. This costs at least one more agent run for each task. To
turn it off, add `"qa_step": "off"` to `.aio-agentic-sdlc/config.json`.

With the `claude-code` runtime, neither agent may run your tests until you list the
command in `.aio-agentic-sdlc/config.json`, for example
`"agent_commands": ["npm test"]`. Code that the agent wrote then runs on your machine
without asking you.

Run the project's tests, then run the `generate-reality` command from step 2
again.

If the agent finds that the requirement can't be built as written, `apply` says
why and holds the task. Revise the requirement, or run `aio-sdlc plan` to have
the Architect propose a revision. Then approve it and repeat decision 2.

## 4. Show that it is done

The agent ends its work by naming the code and a test for each check. If it named
all of them, one command proves the build:

```bash
aio-sdlc confirm <guid> --confirmed-by "Your Name" --reason "This is the export."
```

It runs those tests itself. If they all pass, it records decision 3 below and the
evidence, and you go on to decision 4. If one fails, it records nothing. A project
that doesn't use pytest says how to run one test in `.aio-agentic-sdlc/config.json`,
for example `"test_command": ["npm", "test", "--", "{file}"]`.

If the agent didn't name everything, do it step by step:

```bash
dag-tool mapping review --project-path . --intent-id <guid>
```

**Decision 3: is this the code that implements it?** Approve with the two audit
values the review prints last:

```bash
dag-tool mapping approve --project-path . --intent-id <guid> \
  --candidate-reality-id <candidate> --evidence-digest <digest> \
  --approved-by "Your Name" \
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
  --recorded-by "Your Name"
aio-sdlc apply
```

**Decision 4: do you accept the result?**

```bash
aio-sdlc approve
aio-sdlc approve "Invoice Export" --approved-by "Your Name" --rationale "It works."
dag-tool trace --intent-id <guid>
```

If the work misses a criterion, send it back. The next `apply` gives the agent
your reason, and the evidence that missed the problem can't close it again:

```bash
aio-sdlc refuse "Invoice Export" --criterion INVOICE-EXPORT-AC1 \
  --refused-by "Your Name" --reason "It leaves out refunded invoices."
```

For a problem that you find after you accepted it, use `aio-sdlc reopen` with
`--reported-by`.

If it meets every criterion and you want something else, revise the requirement
instead.

## 5. Record where it went

Once the accepted work is merged, or released if you chose that:

```bash
aio-sdlc deliver "Invoice Export" --commit <sha> --pull-request <link> \
  --release <version> --recorded-by "Your Name"
```

`--pull-request` and `--release` are optional. The command only records: it never
pushes, merges or releases. It writes to `.aio-agentic-sdlc/evidence.json`, so
commit that file.

`trace` explains the requirement from what you asked for to the evidence that it
is done, and to where it was delivered.
