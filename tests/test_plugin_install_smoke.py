"""HARDENING-AC1 and AC3: host plugins install and their MCP server starts.

Claude Code, Codex and Antigravity each install the plugin from this checkout
into an empty profile. The test then starts the MCP server the way the *installed*
plugin declares it, so a manifest that installs but points at a server that
can't start fails here. Only the package source is replaced: the shipped
configuration fetches the default branch from GitHub, which is not the code
under test.

It needs the host's CLI and ``uvx`` but no signed-in account, and skips
without them. CI sets ``AIO_SDLC_REQUIRE_HARNESSES`` so that a missing
command fails there instead of skipping.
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
        if os.environ.get("AIO_SDLC_REQUIRE_HARNESSES"):
            pytest.fail(reason)
        pytest.skip(reason)
    return path


def _plugin(cli, home_variable, profile, *args):
    result = subprocess.run(
        [cli, "plugin", *args],
        env={**os.environ, home_variable: str(profile)},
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


def _marketplace(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))["name"]


def _install_in_claude_code(profile):
    def run(*args):
        return _plugin(_require("claude"), "CLAUDE_CONFIG_DIR", profile, *args)

    plugin_id = f"{PLUGIN}@{_marketplace('.claude-plugin/marketplace.json')}"
    run("marketplace", "add", str(ROOT))
    run("install", plugin_id)
    (installed,) = json.loads(run("list", "--json"))
    assert installed["id"] == plugin_id
    assert installed["enabled"] is True
    return Path(installed["installPath"]) / ".mcp.json"


def _install_in_codex(profile):
    def run(*args):
        return _plugin(_require("codex"), "CODEX_HOME", profile, *args)

    plugin_id = f"{PLUGIN}@{_marketplace('.agents/plugins/marketplace.json')}"
    run("marketplace", "add", str(ROOT))
    added = json.loads(run("add", plugin_id, "--json"))
    (installed,) = json.loads(run("list", "--json"))["installed"]
    assert installed["pluginId"] == plugin_id
    assert installed["enabled"] is True
    return Path(added["installedPath"]) / ".mcp.json"


def _install_in_antigravity(profile):
    def run(*args):
        # Antigravity has no setting for its profile; it follows the home folder.
        home = "USERPROFILE" if os.name == "nt" else "HOME"
        return _plugin(_require("agy"), home, profile, *args)

    # Installing drops what Antigravity can't use and still succeeds, and only
    # validation says so.
    report = run("validate", str(ROOT / "plugins" / PLUGIN))
    assert "won't load" not in report, report
    assert "is ignored" not in report, report
    run("install", str(ROOT))
    assert f"- {PLUGIN} (enabled)" in run("list")
    installed = profile / ".gemini" / "config" / "plugins" / PLUGIN
    return installed / "mcp_config.json"


@pytest.mark.parametrize(
    "install",
    [
        pytest.param(_install_in_claude_code, id="claude-code"),
        pytest.param(_install_in_codex, id="codex"),
        pytest.param(_install_in_antigravity, id="antigravity"),
    ],
)
def test_plugin_installs_and_its_mcp_server_starts(install, tmp_path):
    uvx = _require("uvx")
    profile = tmp_path / "profile"
    profile.mkdir()

    config = install(profile)
    plugin = config.parent

    assert plugin.is_relative_to(profile), "the profile is not isolated"
    assert (plugin / "skills" / "manage-sdlc" / "SKILL.md").is_file()

    servers = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]
    (server,) = servers.values()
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
