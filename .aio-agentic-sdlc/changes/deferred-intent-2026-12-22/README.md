# The deferred intent is settled, 2026-12-22

Closes ROADMAP M1. The owner's review in #145 deferred eleven nodes, and 1.0
needs none left at `review_required`.

## Approved and built: Variance Report Router

The Implementer already returned variance reports, and nothing received them.
`apply` marked the task as awaiting evidence, so a requirement that couldn't be
built looked like work in progress. It is now held with the agent's reason, and
the report reaches the Architect through the inbox.

The report is part of the agent's reply. No other channel works in Claude Code,
Codex and Antigravity without giving the agent more permissions.

## Rejected

| Node | Why |
| --- | --- |
| Telemetry Module, Telemetry Backend | Collection that is on by default contradicts the opt-in usage evidence contract approved on 2026-11-07 |
| TUI Dashboard, Shared State Store | The form of the UI layer isn't chosen yet; the chosen form comes back as new intent |
| Parallel Task Runner, Conflict Resolution Manager | `apply` hands out one item at a time, and harnesses run their own subagents |
| Session Report Compiler, Subagent Output Templates | They only summarize parallel sessions, which the framework doesn't run |
| Daemon Watcher | A background process that starts agents unasked is a risk with no user |
| Agent Personas Config | Nobody asks for it, and it would split the one role text all hosts share |

A rejection keeps the node and its history, and it can be proposed again.

## Decisions made on the owner's instruction

Each record names Felix as approver under his 2026-12-22 instruction to go with
Claude's recommendations (`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`).
He didn't review any of them individually.

- The approval and ten rejections above.
- New revisions of the CLI Entrypoint, Orchestrator Loop and Intake nodes, which
  only drop their links to rejected nodes.
- The mapping of the Variance Report Router, one refreshed receipt for the
  AgentRuntime class, and one triage decision recorded again.

## Not covered

- No model ran. Whether a real model reports a variance when it should is only
  known after a signed-in run.
