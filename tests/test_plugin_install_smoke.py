"""HARDENING-AC1: the Claude Code plugin installs and its MCP server starts.

Claude Code installs the plugin from this checkout into an empty profile. The
test then starts the MCP server the way the *installed* plugin declares it,
so a manifest that installs but points at a server that can't start fails
here. Only the package source is replaced: the shipped configuration fetches
the default branch from GitHub, which is not the code under test.

It needs the ``claude`` and ``uvx`` commands but no signed-in account, and
skips without them. CI sets ``AIO_SDLC_REQUIRE_PLUGIN_SMOKE`` so that a
missing command fails there instead of skipping.
"""

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from mcp import StdioServerParameters, stdio_client
from mcp.client import Client

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "aio-agentic-sdlc"
GIT_SOURCE = "git+https://github.com/aegolius-labs/aio-agentic-sdlc"


def _require(command):
    path = shutil.which(command)
    if path is None:
        reason = f"{command} is not installed"
        if os.environ.get("AIO_SDLC_REQUIRE_PLUGIN_SMOKE"):
            pytest.fail(reason)
        pytest.skip(reason)
    return path


def _claude(claude, profile, *args):
    result = subprocess.run(
        [claude, "plugin", *args],
        env={**os.environ, "CLAUDE_CONFIG_DIR": str(profile)},
        cwd=profile,
        capture_output=True,
        encoding="utf-8",
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    return result.stdout


async def _handshake(command, args, cwd):
    # The SDK passes only a few variables by default. uvx may have to download
    # build requirements, and needs the machine's proxy and certificate settings.
    server = StdioServerParameters(
        command=command, args=args, cwd=cwd, env=dict(os.environ)
    )
    async with asyncio.timeout(180):
        async with Client(stdio_client(server), raise_exceptions=True) as client:
            tools = await client.list_tools()
            return client.server_info.name, {tool.name for tool in tools.tools}


def test_claude_code_plugin_installs_and_its_mcp_server_starts(tmp_path):
    claude = _require("claude")
    uvx = _require("uvx")
    profile = tmp_path / "profile"
    profile.mkdir()
    marketplace = json.loads(
        (ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
    )["name"]

    _claude(claude, profile, "marketplace", "add", str(ROOT))
    _claude(claude, profile, "install", f"{PLUGIN}@{marketplace}")
    (installed,) = json.loads(_claude(claude, profile, "list", "--json"))

    assert installed["id"] == f"{PLUGIN}@{marketplace}"
    assert installed["enabled"] is True
    plugin = Path(installed["installPath"])
    assert plugin.is_relative_to(profile), "the profile is not isolated"
    assert (plugin / "skills" / "manage-sdlc" / "SKILL.md").is_file()

    servers = json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))
    server = servers["mcpServers"][PLUGIN]
    assert server["command"] == "uvx"
    assert GIT_SOURCE in server["args"]
    args = [str(ROOT) if arg == GIT_SOURCE else arg for arg in server["args"]]
    # uvx reuses an earlier build of a local directory unless told not to.
    args = ["--refresh-package", PLUGIN, *args]
    project = tmp_path / "project"
    project.mkdir()

    name, tools = asyncio.run(_handshake(uvx, args, project))

    assert name == PLUGIN
    assert len(tools) == 24
    assert {"get_next_task", "review_intent", "reconcile_dags"} <= tools
    assert list(project.iterdir()) == [], "starting the server wrote files"
