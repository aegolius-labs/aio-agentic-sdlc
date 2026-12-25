# Working with the other kits

Two kits extend this workflow. They come in the same plugin as this skill or as plugins of their own.
Neither is required. If one is missing or the person declined it, say so and carry on without it.
[setup.md](setup.md) says how to add one. What they report is evidence: it never changes approved intent.

## Show the work on GitHub

`agentic-backlog-kit` projects the authorized work onto GitHub Issues and a Project. The projection
goes one way, and building never waits for it.

1. If the project has no `.agentic-backlog/manifest.json`, use that kit's setup skill first.
2. Export the authorized work into the manifest. This writes one file and never calls GitHub:

   ```bash
   uv run dag-tool export-abk --intention .aio-agentic-sdlc/intention-dag.yaml \
     --reality .aio-agentic-sdlc/reality-dag.yaml --decisions <file> \
     --base-manifest .agentic-backlog/manifest.json --output .agentic-backlog/manifest.json
   ```

3. Use the kit's GitHub sync skill. The person approves its plan before anything is written.
4. When work leaves the diff, export again. The command prints the `--transition` options that move
   the finished cards. Pass them to the kit's `sync-plan`.
5. To see what changed on GitHub, run the kit's `observe` command, then
   `dag-tool reconcile --observed-state <file>`.

## Handle a QA finding

Act only on a confirmed finding with a reproduction. First decide with the person whether the defect
breaks an approved requirement.

- **It does, and the work is not accepted yet.** Send the finding back to the implementer. Do not
  hand it off as a Bug: that makes a second record of the same work.
- **It does, and the work was already accepted.** The requirement has to reopen. `dag-tool qa propose`
  and `dag-tool qa record` do that from an `aqk-findings` document. If the kit cannot export one, say
  that the reopening could not be recorded. Never write the document by hand.
- **It does not.** Do not hand it off as a Bug: this framework does not build from GitHub issues. Run
  `dag-tool qa ask --project-path . --findings <file>`, show the person the document it writes and ask
  what they want. Draft nothing before they answer. Then run the command from the document with their
  own words as `--reason`:
  - `new-requirement` drafts a requirement at `review_required`. Check with them that its criterion
    says what they want, revise it with `dag-tool intent set` if not, and ask them to approve it as in
    [intent-node.md](intent-node.md).
  - `leave` records why it stays, and it is not raised again.

  If the kit cannot export the document and the person wants the fix, take it through
  [roles/intake.md](roles/intake.md) as a new want, quoting them and citing the finding.

`aio-sdlc apply` gives the implementer the requirement and the defect. If you hand the work over
yourself, include the finding and its reproduction. Record new evidence only from a test that fails on
the reported defect and passes after the fix. `dag-tool evidence record` refuses the unchanged old
test, but it can't tell whether a changed test catches the defect, so check that it failed first.
