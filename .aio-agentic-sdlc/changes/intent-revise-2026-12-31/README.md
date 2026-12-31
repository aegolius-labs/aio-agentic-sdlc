# Changing a requirement, and a yes that is one, 2026-12-31

After the approval trials in `seen-approval-2026-12-31`, eight conversations went one step
further on 0.79.2: the person said yes, half of them with "add the rule and approve it",
and gave their name only when asked.

- All 8 agents asked for the name, and used the code only for the text it was printed for.
- 2 of 8 approved a requirement that they had never quoted to the person.
- Of the 3 that showed a changed requirement again, 2 took the bare name as the yes.
- All 4 that had to add a rule failed at least once to write the revision history. One
  made up a time.

`intent.json` records the missing part as a requirement, Simple Requirement Revision.

## What Claude chose

- **A command that takes only what changes.** It writes the history, the time and the ids.
- **A changed check gets a new id.** Evidence for the old text must not count for the new.
- **The printed text says what a yes is.** The agent has to put the text in its reply, and a
  name alone is not a yes. The tool can't see the conversation, so it can't enforce this.
- **No MCP tool for it.** `set_intent` stays there for whole payloads.

The acceptance criteria, the approval and the mapping are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- Questions can't be added with this command. `dag-tool intent set` can.
- Not yet tried again with a signed-in agent.

## Result

The same 8 conversations on 0.81.0: all 8 agents quoted the requirement, none took a bare
name as the yes, and all 5 that used `intent revise` got it right the first time.

Two new problems, fixed in 0.81.1: two agents held back a clear yes because the person had
given no reason, and one took the name from the account's email address. There is still no
command that corrects a recorded name. It would rewrite a decision's record, and it happened
once in the 16 two-turn conversations.
