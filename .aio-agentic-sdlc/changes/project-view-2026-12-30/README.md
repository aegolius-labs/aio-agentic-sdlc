# Project view, 2026-12-30

The owner asked to keep improving the products toward the vision, and picked a design
for a user interface to continue from. Any user interface needs the project's state as
data first. `intent.json` is the draft of that requirement, Project View.

## What Claude chose

- A command, `aio-sdlc view`, instead of an MCP tool. A program can run it without an
  agent, and it holds if MCP changes.
- The commands in the document do the writing. The view itself is read-only.
- States and questions use words for a person, not triage terms.

The approval and the mapping are recorded under the owner's 2026-12-22 instruction to go
with Claude's recommendations. He didn't review them individually.

## Not covered

- No user interface is built, and its form is still not chosen.
- A question has no answer options, a build has no stages, and `by` is a typed name.
- One project per call.
