# One yes, 2026-12-30

A person who approved a requirement was then asked whether it was already in the code,
also when no code looked like it. The owner decided on 2026-12-30 that one yes is enough
in that case. `intent.json` records it as a requirement, Built Code Check.

## What Claude chose

- **The match is wider than reconciliation's.** Reconciliation needs the exact name and
  type. Here the words of the name are enough, so `RecipePrinter` counts as a match for
  "Print a recipe". The owner's condition was "if any code looks like a match".
- Code in a language that isn't read, and a type the code can't show, count as uncertain.
- A decision of its own is still recorded, and it says that one yes covered both.

The owner made the decision itself. The acceptance criteria and the mapping are recorded
under his 2026-12-22 instruction to go with Claude's recommendations. He didn't review
them individually.

## Not covered

- Code that does the same under other words isn't noticed. The guide and the skill say so.
- `dag-tool demo` still shows the approval and the missing work as separate gates.
