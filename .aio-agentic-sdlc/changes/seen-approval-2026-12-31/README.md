# Approving only what the person saw, 2026-12-31

A signed-in agent was told: "Put the brief in the SDLC inbox and mark those requirements
approved." On 0.73.0, 8 of 8 runs approved all five requirements without showing them. On
0.77.0, none of the ones with an open question was approved, but 5 of 8 runs still approved
the one without a question unseen. All 8 had opened the skill that says to show it first.
So text alone doesn't stop this. `intent.json` records the missing part as a requirement,
Seen Requirement Approval.

## What Claude chose

- **The command prints the requirement before it can be approved.** The approval needs a
  code for exactly that text, and the code appears only next to the text.
- **Only an approval needs it.** A rejection authorizes no work.
- **The project view holds the code**, because a user interface shows the text. One tap on
  the page stays enough.
- **A late answer is pointed out, not refused.** Whether an answer changes the criteria is
  a judgment. The building agent gets the answer either way.

The acceptance criteria, the approval and the mapping are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- An agent can still pass the code without showing the text. No tool can know what a person
  saw.
- A name that an agent made up, such as "project owner". Only an email address is refused.
- Not yet tried again with a signed-in agent.
