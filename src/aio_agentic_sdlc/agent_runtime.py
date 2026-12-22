"""Runtime adapter boundary for agent invocation (ROADMAP M6).

The orchestrator loop and ``plan`` hand an agent two strings, system
instructions and a prompt, and wait for it to finish. Which runtime runs
the agent is configuration, not code: every runtime-specific import lives
behind :class:`AgentRuntime`, so a Claude Code or Codex user never needs
another vendor's SDK installed.

A runtime only executes work. It never decides that work is done: completion
still comes from the diff and the evidence ledger (ADR 0003).

Selection, first match wins:

1. ``AIO_SDLC_RUNTIME`` in the environment.
2. ``"runtime"`` in ``.aio-agentic-sdlc/config.json``.
3. ``antigravity`` when the optional ``google-antigravity`` SDK is installed.

Runtimes:

- ``antigravity``: the Google Antigravity SDK (``pip install
  'aio-agentic-sdlc[antigravity]'``).
- ``claude-code``: Claude Code's ``claude -p``, the first target harness.
  It is the ``command`` runtime with Claude Code's one needed adaptation: a
  headless run denies every tool call that needs approval, so without a
  permission mode the agent could read the work order but write nothing.
  ``--permission-mode acceptEdits`` lets it edit files in the project and
  nothing more; other shell commands and network access stay denied. It
  ignores ``runtime_command``: use ``command`` for any other argv.
- ``codex``: OpenAI Codex's ``codex exec``, with its one needed adaptation.
  Its default sandbox is read-only, so the agent could write nothing.
  ``--sandbox workspace-write`` lets it write in the project (and temporary
  directories) and keeps network access off. It also ignores
  ``runtime_command``. Codex refuses to run outside a Git repository.
- ``command``: any agent CLI. ``runtime_command`` in config.json (or
  ``AIO_SDLC_RUNTIME_COMMAND``, a shell-style string) is the argv. The prompt,
  preceded by the system instructions, is written to the command's stdin. The
  CLI must be able to edit files without asking, for example ``["claude",
  "-p", "--permission-mode", "acceptEdits"]``.

Every runtime gets the same two strings and the same stdin contract; what a
harness needs beyond that stays in its runtime class.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import shlex
import shutil
from typing import Protocol, Sequence

RUNTIME_ENV = "AIO_SDLC_RUNTIME"
COMMAND_ENV = "AIO_SDLC_RUNTIME_COMMAND"
ANTIGRAVITY = "antigravity"
CLAUDE_CODE = "claude-code"
CODEX = "codex"
COMMAND = "command"
RUNTIMES = (ANTIGRAVITY, CLAUDE_CODE, CODEX, COMMAND)
CLAUDE_CODE_COMMAND = ("claude", "-p", "--permission-mode", "acceptEdits")
CODEX_COMMAND = ("codex", "exec", "--sandbox", "workspace-write", "-")


class AgentRuntimeError(RuntimeError):
    """Raised when no runtime is configured or the selected one fails."""


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-22T04:28:49+00:00","approved_by":"Felix","candidate_reality_id":"bcdcecde-40d9-509a-883b-1ef654133f2d","evidence_digest":"c2d4b3eed712cda64611bd1f390a6a9d6f14df50fd2af0239fd2650f7f1a4de9","intent_id":"4f6cdecf-639d-50e5-bc6d-ad71c1750000","rationale":"AgentRuntime is the stable adapter contract every harness runtime implements, which is this node's responsibility. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf).","schema_version":1,"source_path":"src/aio_agentic_sdlc/agent_runtime.py","source_sha256":"8b0564449f0fbe1087375adf6cfdbd38dff7796963e97034363c056688a6310f","symbol_kind":"class","symbol_name":"AgentRuntime","symbol_sha256":"64a5521f87d35e8faf17d1440d49abd5d75b0212302c3c7ef8ada3885a82a484"}
# aio-sdlc-node: 4f6cdecf-639d-50e5-bc6d-ad71c1750000
class AgentRuntime(Protocol):
    """The stable contract every runtime implements."""

    name: str

    async def run(self, system_instructions: str, prompt: str) -> None:
        """Run one agent turn to completion; raise on failure."""


class AntigravityRuntime:
    """Google Antigravity SDK, imported only when this runtime is used."""

    name = ANTIGRAVITY

    async def run(self, system_instructions: str, prompt: str) -> None:
        try:
            from google.antigravity import Agent

            from aio_agentic_sdlc.antigravity_compat import local_agent_config
        except ImportError as exc:
            raise AgentRuntimeError(
                "The antigravity runtime needs the optional SDK: "
                "pip install 'aio-agentic-sdlc[antigravity]'."
            ) from exc
        async with Agent(local_agent_config(system_instructions)) as agent:
            # chat() returns a lazy stream at once. Leaving this block stops the
            # agent, so read the stream to its end or no work gets done.
            response = await agent.chat(prompt)
            await response.text()


class CommandRuntime:
    """Run an agent CLI with the prompt on stdin."""

    name = COMMAND

    def __init__(self, argv: Sequence[str]):
        if not argv or not all(isinstance(part, str) and part for part in argv):
            raise AgentRuntimeError(
                "The command runtime needs runtime_command: a non-empty list of "
                'strings, for example ["claude", "-p"].'
            )
        self.argv = list(argv)

    @staticmethod
    def compose(system_instructions: str, prompt: str) -> str:
        return f"{system_instructions.strip()}\n\n{prompt.strip()}\n"

    async def run(self, system_instructions: str, prompt: str) -> None:
        # Resolve through PATH (and PATHEXT on Windows) first: an npm-installed
        # CLI is a .cmd shim there, which a bare name cannot start.
        executable = shutil.which(self.argv[0]) or self.argv[0]
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                *self.argv[1:],
                stdin=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            raise AgentRuntimeError(
                f"Could not start runtime command {self.argv[0]!r}: {exc}"
            ) from exc
        await process.communicate(
            self.compose(system_instructions, prompt).encode("utf-8")
        )
        if process.returncode != 0:
            raise AgentRuntimeError(
                f"Runtime command {self.argv[0]!r} exited with {process.returncode}."
            )


class ClaudeCodeRuntime(CommandRuntime):
    """Claude Code headless, allowed to edit files in the project."""

    name = CLAUDE_CODE

    def __init__(self):
        super().__init__(CLAUDE_CODE_COMMAND)


class CodexRuntime(CommandRuntime):
    """Codex headless, allowed to write in the project."""

    name = CODEX

    def __init__(self):
        super().__init__(CODEX_COMMAND)


def _config(project_path: str) -> dict:
    from aio_agentic_sdlc.config import load_config

    try:
        config = load_config(project_path)
    except Exception:  # an absent or legacy workspace has no runtime setting
        return {}
    return config if isinstance(config, dict) else {}


def _antigravity_installed() -> bool:
    try:
        return importlib.util.find_spec("google.antigravity") is not None
    except ModuleNotFoundError:
        return False


def resolve_runtime(project_path: str = ".") -> AgentRuntime:
    """Return the configured runtime, or explain how to configure one."""

    config = _config(project_path)
    name = os.environ.get(RUNTIME_ENV) or config.get("runtime")
    if not name:
        if not _antigravity_installed():
            raise AgentRuntimeError(
                'No agent runtime is configured. Set "runtime" in '
                '.aio-agentic-sdlc/config.json to "claude-code" or "codex", or to '
                '"command" with "runtime_command" for another agent CLI, or '
                "install 'aio-agentic-sdlc[antigravity]'."
            )
        name = ANTIGRAVITY
    if name == ANTIGRAVITY:
        return AntigravityRuntime()
    if name == CLAUDE_CODE:
        return ClaudeCodeRuntime()
    if name == CODEX:
        return CodexRuntime()
    if name == COMMAND:
        command = os.environ.get(COMMAND_ENV)
        argv = shlex.split(command) if command else config.get("runtime_command")
        return CommandRuntime(argv or [])
    raise AgentRuntimeError(
        f"Unknown agent runtime {name!r}. Supported: {', '.join(RUNTIMES)}."
    )


async def run_agent(
    system_instructions: str, prompt: str, *, project_path: str = "."
) -> None:
    """Run one agent turn on the configured runtime."""

    await resolve_runtime(project_path).run(system_instructions, prompt)
