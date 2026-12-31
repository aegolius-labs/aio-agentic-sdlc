---
name: aio-agentic-sdlc
description: "Work in a repository that uses the AIO Agentic SDLC. Use when the person states something they want built, asks what to work on next, or asks what is done."
---

# AIO Agentic SDLC in this repository

The work in this repository is the difference between what the software should
be (`.aio-agentic-sdlc/intention-dag.yaml`) and what it is
(`.aio-agentic-sdlc/reality-dag.yaml`). Tasks
come from that difference, not from a list someone writes.

If the `manage-sdlc` skill is available, use it instead of this one. It covers
the whole workflow. It comes with the plugin for Claude Code, Codex and
Antigravity:
<https://github.com/aegolius-labs/aio-agentic-sdlc#installation--configuration>

## Without the plugin

Run `dag-tool` and `aio-sdlc` directly. If they are not installed, prefix each
command with `uvx --from git+https://github.com/aegolius-labs/aio-agentic-sdlc`.

1. **The person wants something built.** Record it as intent that waits for
   review with `dag-tool intent create-node`. The
   [payload format](https://github.com/aegolius-labs/aio-agentic-sdlc/blob/main/plugins/aio-agentic-sdlc/skills/manage-sdlc/references/intent-node.md)
   has an example to copy. Record their decision with
   `dag-tool intent decide`. An approval first prints the text to show them, and is
   recorded once they said yes to it and you pass the code it printed.
2. **Find the work.** `dag-tool generate-reality`, then `dag-tool triage`. The
   person decides whether an implementation is really missing, and
   `dag-tool triage-decide` records it.
3. **Do the work.** `aio-sdlc apply` hands authorized work to the configured
   agent.
4. **Show that it is done.** `dag-tool mapping review`, `dag-tool evidence
   record`, then `aio-sdlc approve`. `dag-tool trace` explains one requirement
   from the stated want to its evidence.

Each command explains its options with `--help`.

## Rules

- Never edit `.aio-agentic-sdlc/` files by hand.
- Intent, triage, mapping and completion are the person's decisions. Record one
  only after they made it.
