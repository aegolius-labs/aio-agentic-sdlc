# First use, 2026-12-29

The owner asked for any improvement to the products
(`cmsg_01H6h6R14w6V5U5ujGndShfcTxijnr8b54Ge2v9QXJgGuj`). Claude installed 0.67.6
in an empty project and followed the first requirement guide as a new user, with
a scripted agent as the builder. Another Claude did the same with the plugin.

## What tripped a new user

| Found | Now |
| --- | --- |
| JavaScript was skipped without a word, so existing code read as missing | It is read. Other unread languages are named |
| Setup knew the agent but didn't configure it, so the first `apply` failed | Setup configures it, and `doctor` warns when no agent can build |
| `apply` found no authorized work unless the decisions file was passed each time | Decisions have a default file |
| No command said where the project stands | `aio-sdlc status` |
| A failed run left the task blocked without a reason | The task stays ready |
| Work a person had confirmed as missing was still called "Investigate ..." | It is called "Build ..." |

`intent.json` is the draft of the one new requirement, Project Status. Its
approval, its mapping and the refreshed receipts are recorded under the owner's
2026-12-22 instruction to go with Claude's recommendations. He didn't review them
individually.

This project's own decisions file moved to the default place,
`.aio-agentic-sdlc/changes/decisions.json`.

## Not covered

- No signed-in agent has run the new version yet.
- Go, Java, C# and other languages are named, not read.
- Antigravity still needs its optional SDK before it can build the work.
