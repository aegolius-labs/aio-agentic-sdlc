"""Every host's role agents say the same thing and name tools that exist.

Codex reads `.codex/agents/*.toml` and Antigravity reads
`.agents/agents/*/agent.md`. Both are thin: they point at the shared role text
in the `manage-sdlc` skill, so a role changes in one place.
"""

import asyncio
import re
import tomllib
from pathlib import Path

import pytest
import yaml

from aio_agentic_sdlc import cli, mcp_server

ROOT = Path(__file__).resolve().parents[1]
ROLES = ROOT / "plugins/aio-agentic-sdlc/skills/manage-sdlc/references/roles"
CODEX = {p.stem: p for p in (ROOT / ".codex/agents").glob("*.toml")}
ANTIGRAVITY = {p.parent.name: p for p in (ROOT / ".agents/agents").glob("*/agent.md")}
# Antigravity names an MCP tool after its server, `sdlc` in mcp_config.json.
MCP_PREFIX = "mcp_sdlc_"


def _antigravity(name):
    _, frontmatter, body = ANTIGRAVITY[name].read_text(encoding="utf-8").split("---", 2)
    return yaml.safe_load(frontmatter), body


def _role(name):
    return (ROLES / f"{name.removeprefix('sdlc_')}.md").read_text(encoding="utf-8")


def test_every_role_exists_for_every_host():
    roles = {f"sdlc_{p.stem}" for p in ROLES.glob("*.md")}
    assert set(CODEX) == set(ANTIGRAVITY) == roles


@pytest.mark.parametrize("name", sorted(CODEX))
def test_both_hosts_give_an_agent_the_same_instructions(name):
    codex = tomllib.loads(CODEX[name].read_text(encoding="utf-8"))
    frontmatter, body = _antigravity(name)

    assert frontmatter["name"] == codex["name"] == name
    assert frontmatter["description"] == codex["description"]
    paragraphs = [line for line in body.splitlines() if line][1:]
    assert paragraphs == codex["developer_instructions"].strip().splitlines()
    assert f"roles/{name.removeprefix('sdlc_')}.md" in body


@pytest.mark.parametrize("name", sorted(ANTIGRAVITY))
def test_an_agent_names_only_mcp_tools_that_exist(name):
    served = {tool.name for tool in asyncio.run(mcp_server.mcp.list_tools())}
    frontmatter, _ = _antigravity(name)
    named = [t for t in frontmatter["tools"] if t.startswith("mcp_")]

    assert all(tool.startswith(MCP_PREFIX) for tool in named)
    assert {tool.removeprefix(MCP_PREFIX) for tool in named} <= served
    assert bool(named) == bool(frontmatter.get("enable_mcp_tools"))


def test_the_architect_proposes_intent_and_never_adds_tasks():
    frontmatter, body = _antigravity("sdlc_architect")
    role = _role("sdlc_architect")

    assert f"{MCP_PREFIX}create_intent_node" in frontmatter["tools"]
    assert not {t for t in frontmatter["tools"] if "task" in t or "approve" in t}
    for text in (body, role, cli.ARCHITECT_INSTRUCTIONS):
        words = " ".join(text.split())
        assert "review_required" in words
        assert re.search(r"[Dd]o not add backlog tasks", words)
        assert re.search(r"never approve (a node|one)", words, re.IGNORECASE)


def test_the_implementer_stops_with_a_variance_report():
    _, body = _antigravity("sdlc_implementer")
    role = " ".join(_role("sdlc_implementer").split())

    assert "return a variance report" in body
    assert "return a variance report" in role
    assert "Do not work around the spec" in role


def test_intake_writes_requirements_and_no_code():
    frontmatter, body = _antigravity("sdlc_intake")

    assert f"{MCP_PREFIX}generate_document" in frontmatter["tools"]
    assert "Do not implement code" in body
    assert not {"run_command", "write_to_file", "replace_file_content"} & set(
        frontmatter["tools"]
    )


def test_the_researcher_cites_evidence_and_makes_no_decision_or_edit():
    frontmatter, body = _antigravity("sdlc_researcher")
    role = " ".join(_role("sdlc_researcher").split())

    assert "Cite sources and distinguish facts from inferences" in role
    assert "Do not make product scope decisions" in role
    assert "prefer official or primary sources, cite evidence" in body
    assert "search_web" in frontmatter["tools"]
    assert f"{MCP_PREFIX}generate_document" in frontmatter["tools"]
    assert not {"run_command", "write_to_file", "replace_file_content"} & set(
        frontmatter["tools"]
    )
