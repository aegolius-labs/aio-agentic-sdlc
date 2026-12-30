# Usage evidence, 2026-12-30

The roadmap held opt-in usage evidence as a proposal, on a route the owner approved
on 2026-11-07. `intent.json` records it as a requirement, Usage Evidence.

## What Claude chose

- MCP tool calls are recorded too. The proposal named only the two command lines, but
  agents mostly use the tools.
- Setup doesn't ask about it. A person turns it on with `aio-sdlc usage enable`.
- `usage publish` posts through the person's own `gh`, so the framework holds no token.

The approval and the mappings are recorded under the owner's 2026-12-22 instruction to
go with Claude's recommendations. He didn't review them individually.

## Not covered

- A run that the framework starts itself doesn't mark its commands as an agent's.
- Nobody has opted in with this version yet.
