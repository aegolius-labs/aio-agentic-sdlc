---
name: manage-sdlc
description: Manage spec-driven software delivery with the AIO Agentic SDLC dual-DAG backlog and MCP tools. Use when the agent needs to interview for a PRD, detect duplicate requirements, plan or execute a feature through architect/implementer/QA roles, prioritize or update the agentic backlog, generate or reconcile intention and reality DAGs, triage reconciliation drift, review or approve source mappings, validate GUID traceability, promote accepted specs, or prepare documentation and delivery.
---

# Manage AIO Agentic SDLC

Use deterministic MCP tools for state and artifacts. Use agent reasoning for requirements,
architecture, implementation, review, and coordination.

## Select the workflow

- For feature ideation, discovery, or PRD work, read
  [references/roles/intake.md](references/roles/intake.md) and the researcher role it links to. Then
  record the result as an Intention node and ask the person to approve it, following
  [references/intent-node.md](references/intent-node.md).
- For implementation, bug fixes, or end-to-end delivery, read
  [references/pipeline.md](references/pipeline.md) and
  [references/roles/orchestrator.md](references/roles/orchestrator.md).
- For a direct backlog, DAG, traceability, document-generation, or promotion request, read
  [references/tools.md](references/tools.md) and perform only that operation.
- For showing the work on GitHub, or for defects from a QA session, read
  [references/federation.md](references/federation.md).
- For role-specific work delegated by an orchestrator, read only the matching file under
  `references/roles/` plus [references/safeguards.md](references/safeguards.md).

## Initialize context

1. Resolve the repository root to an absolute path.
2. Read the applicable `AGENTS.md` chain and the requested PRD or task artifact.
3. Inspect `.aio-agentic-sdlc/intention-dag.yaml`,
   `.aio-agentic-sdlc/reality-dag.yaml`, and runtime backlog state only as needed.
4. Pass the absolute repository root as `project_path` to every MCP tool that accepts it.
5. Prefer plugin MCP tools. Right after a start the server may still be connecting: if you find none of
   them, look once more before you go on without them. Otherwise use `dag-tool` and `aio-sdlc`, which
   the examples call directly. Installing the plugin does not put them on the PATH. If
   `dag-tool --version` is not found, prefix every command with `uvx --from <source>`. `<source>` is the `--from` value of this framework's MCP
   server in `.mcp.json` or `mcp_config.json`, in the folder that holds this skill's `skills/` folder.
   That way the commands and the MCP tools are the same version. Without that file, use
   `git+https://github.com/aegolius-labs/aio-agentic-sdlc`. Use `uv run` only inside a checkout of the
   framework itself.
6. If the project has no `.aio-agentic-sdlc/` yet, or the person asks to set it up or to add a kit,
   follow [references/setup.md](references/setup.md).
7. When the person asks where things stand or what comes next, run `aio-sdlc status`.
8. After a first setup, ask once whether agents may report defects in this framework. The
   `$report-aegolius-bug` skill has the question. Skip it if it is already answered.

## Before any code

These hold even if you can't read the reference files. If you can't read one, say which, and go on
only with steps that you can do from this page.

1. Record what the person asked for as a requirement with testable acceptance criteria, and quote
   their words. Propose its impact and effort, each from 1 (low) to 5 (high), with a reason.
2. Show it to the person and wait. Write no source file, test or stub until they approve it.
   "Mark them approved" is no approval of requirements they haven't seen here: show each one with its
   criteria and open questions first, then ask once for all of them.
3. Work starts only from an approved requirement that is in the diff and that the person authorized.
4. Record a decision under the name the person gives you. If you don't know it, ask. Never use an
   email address, an account name or a guess: the name goes into files that others may read.

## Coordinate roles

- Keep one main agent responsible for state transitions and the final answer.
- Delegate only bounded, independent work when subagents are available and delegation is allowed.
  Prefer the matching project-scoped `sdlc_*` custom agent when it exists; otherwise give a
  generic subagent the matching role reference.
- Give each subagent the absolute repository path, exact artifact path, role reference,
  allowed files/actions, and expected return shape.
- Do not let multiple agents mutate the same files or DAG state concurrently.
- Run implementation and QA as a feedback loop until QA passes or a genuine blocker is recorded.
- Keep commits, pushes, pull requests, issue changes, and other external writes within the user's
  explicit authorization.

## Enforce invariants

- Never edit `.aio-agentic-sdlc/intention-dag.yaml`,
  `.aio-agentic-sdlc/reality-dag.yaml`, or backlog state by hand. Use MCP, CLI,
  or the Python API.
- Never manually alter generated document frontmatter or promote a spec with filesystem moves.
- Preserve canonical GUID traceability across DAG nodes, specifications, and source markers.
- Use UV for Python environment and command execution.
- Work test-first for implementation changes and run proportionate validation before completion.
- Follow [references/safeguards.md](references/safeguards.md) for blocking and delivery rules.

## When the framework itself is wrong

If a tool, command or skill of this framework crashes, contradicts its documentation or gives a wrong
result, use `$report-aegolius-bug`. That is never intent or work for the person's project. A defect
in the person's own software is, and goes through the pipeline instead.

## Return results

State the outcome first. Include changed artifact paths, DAG/backlog transitions, validation
commands and results, and any unresolved blocker. Name every pipeline step you skipped and why,
linting and QA included. Avoid dumping subagent transcripts.

If `.aegolius-usage/config.json` says `"enabled": true`, the person opted in to usage evidence. Then
record one note at the end of the workflow with `aio-sdlc usage feedback --verdict
<helped|neutral|got_in_the_way> --source agent-judgment`, with up to five short `--friction` phrases
about the framework and nothing from the project. Otherwise record nothing, and never enable it
yourself.
