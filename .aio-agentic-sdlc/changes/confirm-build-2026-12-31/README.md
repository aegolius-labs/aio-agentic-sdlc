# Confirming a finished build with one yes, 2026-12-31

After an agent finished, a person needed an agent session or five commands to get the work
to where they could accept it. The phone page that the owner asked for on 2026-12-31 could
only show "on hold". `intent.json` records the missing part as a requirement, Built Work
Confirmation.

## What Claude chose

- **The framework runs the tests, not the agent.** The agent only names them, and never
  supplies a command.
- **All or nothing.** One failing, missing or skipped test records nothing.
- **Accepting stays a separate decision.** Passing tests show what the tests check, not
  that the person likes the result.
- **The yes also approves the mapping.** The person may not read code, so the link rests
  on what the agent named and on the tests. Anyone who wants to look first can still use
  `dag-tool mapping review`.
- **One file can hold several receipts.** Small programs often live in one file, where a
  second requirement could not be confirmed. A receipt's digest leaves out the receipts
  of other requirements, so linking one doesn't make another stale.

The acceptance criteria, the approval and the mappings are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- Evidence that only a person can give, such as a review. The action isn't offered then.
- Whether the named test really checks its criterion. The second agent looks for that, and
  the person can send the work back.
- Not tried with a signed-in agent.
