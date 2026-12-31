# Recording a stated want as an Intention node

A want becomes work only after it is an Intention node and a person has approved it. Intake drafts
the node, the main agent records it, and the person decides.

## 1. Draft the payload

Use exactly these fields. An unknown field fails validation.

```json
{
  "schema_version": 1,
  "provenance": [
    {
      "source_type": "human_statement",
      "reference": "conversation:2026-01-15",
      "statement": "Let customers export their invoices as CSV."
    }
  ],
  "assumptions": ["Only the invoice list is exported, not the PDF files."],
  "ambiguities": [
    {"question": "Is there a limit on how many invoices one export holds?", "status": "open"}
  ],
  "confidence": 0.7,
  "acceptance_criteria": [
    {
      "id": "INVOICE-EXPORT-AC1",
      "statement": "A customer downloads a CSV file with one row for each of their own invoices.",
      "required_evidence": ["test:invoice-csv-export"]
    }
  ],
  "revision_history": [
    {
      "revision": 1,
      "recorded_at": "2026-01-15T14:00:00Z",
      "actor": "sdlc_intake",
      "generator_version": "manage-sdlc",
      "summary": "Drafted from the person's request."
    }
  ],
  "responsible_agent": "sdlc_intake",
  "generator_version": "manage-sdlc",
  "approval": {"state": "review_required"},
  "scoring": {"impact": 4, "effort": 2}
}
```

- Quote the person in `provenance`. Do not paraphrase their words.
- Put every requirement and constraint they stated in `acceptance_criteria`, one testable statement
  each. Add none they did not state.
- Record what you filled in yourself under `assumptions`, and every question still open under
  `ambiguities`. Never resolve an ambiguity for them.
- `required_evidence` names what will prove the criterion, as `<kind>:<slug>`. Use `test:` for
  behavior and `review:` for a judgment only a person can make.
- When the person answers an open question, set its `status` to `resolved` and put their answer in
  `resolution`.
- `scoring` orders the backlog: `impact` is what the requirement is worth and `effort` what it costs,
  each from 1 (low) to 5 (high). Propose both, and say why in one sentence when you ask the person to
  decide. They are approved with the requirement, and changing one later needs a new approval. A
  requirement without them stays valid, but its tasks get fixed values. Add them to an existing node
  only while it still has work in the diff.
- `generator_version` must match the one in the latest revision.

## 2. Record the node

Generate a new UUID for `node_id`. Use `component` for one capability, and a wider or narrower type
only when it fits better: `system`, `container`, `module`, `endpoint`, `entity` or `agent`. Name the
node after the capability, not the task.

Call `create_intent_node` with the payload. The CLI form is:

```bash
dag-tool intent create-node --file .aio-agentic-sdlc/intention-dag.yaml \
  --node-id <guid> --type component --name "<capability>" --description "<one sentence>" \
  --payload-file <payload.json>
```

A new node can't be recorded as approved or rejected. If the project has no Intention DAG yet,
this creates it. If the want changes an existing node, revise that node with
`set_intent` instead of creating a second one, and set its approval back to `review_required`.

Then add its relationships with `dag-tool edge add`. An approved node is frozen, so an edge to or from
it is refused. Leave that edge out and tell the person: reopening an approved node is their decision.
Then run `check_intent_consistency` and fix what
it reports.

Then word the requirement for the person, because a user interface shows it to them:

```bash
dag-tool wording missing --intent-id <guid> > wording.json
dag-tool wording set --file wording.json
```

Fill in the empty values between the two commands, and delete the file afterwards. Write what the
person gets, in words they would use themselves: no file names, IDs or framework terms. Keep every
condition and exception, and add nothing. The name gets at most 60 characters and every other text at
most 300. Word the changed texts again after each revision. The wording is only a paraphrase, so show
the person the requirement itself when you ask them to decide.

## 3. Ask the person to decide

Run `review_intent` and show the person the name, their own words, the criteria, the assumptions and
the open questions. Answer their questions. If they change something, give only what changes:

```bash
dag-tool intent revise --node-id <guid> --expected-revision <current revision> \
  --summary "<what changes>" --words "<what they said>" \
  --add-check "<a new criterion>" --change-check <criterion id> "<its new text>"
```

It also takes `--remove-check`, `--add-assumption`, `--remove-assumption` and `--description`, and it fills
in the history. After any revision, show the whole new version and ask again, also when they said "add it
and approve it": a yes covers only the version they saw.

Record their answer to an open question in their words. If it changes what "done" means, revise the
criteria too:

```bash
dag-tool intent answer --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --question "<the question, word for word>" --answer "<their words>" \
  --answered-by "<the person>" --expected-revision <current revision>
```

When they want something changed but nobody can revise it right now, or `aio-sdlc status` says that an
agent must rewrite a requirement, their words are kept with it:

```bash
dag-tool intent request-change --node-id <guid> --change "<their words>" \
  --requested-by "<the person>" --expected-revision <current revision>
```

The requirement is a draft from then on, also if it was approved. Revise it so that it says what they
asked for, keep the rest and all provenance, and set it back to `review_required`. `aio-sdlc revise`
gives the same job to an agent.

Before you ask, see whether any code already does it:

```bash
dag-tool intent find-code --node-id <guid>
```

Tell the person what it says, and ask once:

- **Nothing looks like it:** tell them that their yes approves the requirement and confirms that it
  isn't built yet. After a yes, record it with `--not-built`. The match goes by the words of the name,
  so if you know of code that does the same under another name, tell them and leave the option out.
- **Some code may already do it, or the code can't show it:** ask only for the approval, and leave out
  `--not-built`. Whether it is already built is a separate question, at reality reconciliation.

A requirement with an open question can't be approved. Record their answers first. "You decide" is an
answer too: tell them what you choose and record both.

When they ask you to approve several at once, or before they saw them, show them all first and ask for
one yes. Ask which name to record, unless they gave you one. Never take it from Git, an account or an
email address.

Record the decision only after they make it. It is theirs, so never infer it from silence or from an
earlier approval of something else:

```bash
# First: prints the requirement and a code, and records nothing. It needs no name.
dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision <current revision>
# After their yes to that text:
dag-tool intent decide --file .aio-agentic-sdlc/intention-dag.yaml --node-id <guid> \
  --state approved --expected-revision <current revision> --seen <code> [--not-built] \
  --decided-by "<the name they want recorded>"
```

A yes needs no reason, so don't ask for one. If they gave one, add it as `--rationale` in their words. A
rejection needs one, because the requirement is written again from it.

Put the printed text in your reply, because they can't see the output of your commands. Use the code only
for a text they saw in this conversation. A name alone is not a yes: if they send only that, ask for the
yes. A rejection takes one call, without a code. If the command points out an answer that came after
the requirement was written, check that the criteria say it. If they don't, revise them first.

With `--not-built`, the code is read again first. If something looks like the requirement by then,
only the approval is recorded and the command says what to ask next.

The tools stamp the current time. Pass a time only when the person gives you one.

An approved node with no implementation appears in the diff. If the command said that it can be built
now, continue at implementation in [pipeline.md](pipeline.md). Otherwise continue at reality reconciliation in
[pipeline.md](pipeline.md).
