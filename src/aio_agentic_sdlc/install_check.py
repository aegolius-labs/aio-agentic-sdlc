"""Check that an installation works, without changing anything (HARDENING-AC1).

`dag-tool doctor` answers the adopter's first question, "is this installed
correctly?", through the same contracts the hosts use: the console entry
points, a real MCP handshake over stdio, and, when the current directory is a
project, whether its state files load. It never writes a file.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aio_agentic_sdlc import __version__

ENTRY_POINTS = ("aio-sdlc", "dag-tool", "aio-agentic-sdlc-mcp")
SERVER_NAME = "aio-agentic-sdlc"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)
    warning: bool = False


def _entry_point(name: str) -> str | None:
    """Prefer the script next to this interpreter: that is the installed copy."""

    suffix = ".exe" if os.name == "nt" else ""
    beside = Path(sys.executable).with_name(name + suffix)
    if beside.is_file():
        return str(beside)
    return shutil.which(name)


def check_entry_points() -> Check:
    found = {name: _entry_point(name) for name in ENTRY_POINTS}
    missing = [name for name, path in found.items() if path is None]
    if missing:
        return Check(
            "entry points",
            False,
            "not found: " + ", ".join(missing),
            {"paths": found},
        )
    return Check("entry points", True, "all three found", {"paths": found})


async def _handshake(command: str, cwd: Path, timeout: float) -> dict[str, Any]:
    from mcp import StdioServerParameters, stdio_client
    from mcp.client import Client

    transport = stdio_client(StdioServerParameters(command=command, cwd=cwd))
    async with asyncio.timeout(timeout):
        async with Client(transport, mode="auto", raise_exceptions=True) as client:
            info = client.server_info
            protocol = client.protocol_version
            tools = await client.list_tools()
            resources = await client.list_resources()
            prompts = await client.list_prompts()
    return {
        "server": info.name if info else None,
        "server_version": info.version if info else None,
        "protocol": protocol,
        "tools": sorted(tool.name for tool in tools.tools),
        "resources": len(resources.resources),
        "prompts": len(prompts.prompts),
    }


def check_mcp_server(project_root: Path, *, timeout: float = 60.0) -> Check:
    command = _entry_point("aio-agentic-sdlc-mcp")
    if command is None:
        return Check("MCP server", False, "aio-agentic-sdlc-mcp is not installed")
    try:
        result = asyncio.run(_handshake(command, project_root, timeout))
    except Exception as error:  # noqa: BLE001 - any failure is the finding
        reason = str(error) or type(error).__name__
        return Check("MCP server", False, f"handshake failed: {reason}")
    if result["server"] != SERVER_NAME or not result["tools"]:
        return Check(
            "MCP server",
            False,
            f"unexpected server {result['server']!r} with "
            f"{len(result['tools'])} tools",
            result,
        )
    return Check(
        "MCP server",
        True,
        f"{result['server']} {result['server_version']}, protocol "
        f"{result['protocol']}: "
        + ", ".join(
            f"{count} {noun}{'' if count == 1 else 's'}"
            for noun, count in (
                ("tool", len(result["tools"])),
                ("resource", result["resources"]),
                ("prompt", result["prompts"]),
            )
        ),
        result,
    )


def check_project(project_root: Path) -> Check:
    """Load whatever project state exists. A directory with none is not a failure."""

    from aio_agentic_sdlc.config import ConfigError, parse_config
    from aio_agentic_sdlc.dag_manager import DAGManager
    from aio_agentic_sdlc.evidence import EVIDENCE_LEDGER_FILE, load_evidence_ledger
    from aio_agentic_sdlc.state import migrate_backlog_data, parse_audit_events
    from aio_agentic_sdlc.workspace import (
        AUDIT_FILE,
        BACKLOG_FILE,
        CONFIG_FILE,
        INTENTION_DAG_FILE,
        REALITY_DAG_FILE,
        WORKSPACE_DIR,
    )

    workspace = project_root / WORKSPACE_DIR
    if not workspace.is_dir():
        return Check(
            "project",
            True,
            f"no {WORKSPACE_DIR}/ here; run `aio-sdlc init` to start a project",
            {"initialized": False},
        )

    loaded: list[str] = []
    problems: list[str] = []
    for label, relative in (
        ("Intention DAG", INTENTION_DAG_FILE),
        ("Reality DAG", REALITY_DAG_FILE),
    ):
        path = project_root / relative
        if not path.is_file():
            continue
        try:
            manager = DAGManager.load(str(path))
            manager.validate(observed=relative == REALITY_DAG_FILE)
            if relative == INTENTION_DAG_FILE:
                manager.validate_intent_ir(require_all=False)
            loaded.append(f"{label} ({len(manager.nodes)} nodes)")
        except Exception as error:  # noqa: BLE001 - any failure is the finding
            problems.append(f"{relative}: {error}")

    ledger = project_root / EVIDENCE_LEDGER_FILE
    if ledger.is_file():
        try:
            records = load_evidence_ledger(ledger).records
            loaded.append(f"evidence ledger ({len(records)} records)")
        except Exception as error:  # noqa: BLE001 - any failure is the finding
            problems.append(f"{EVIDENCE_LEDGER_FILE}: {error}")

    # Read as they are: loading them through the state layer could repair them.
    def backlog(path: Path) -> str:
        items = migrate_backlog_data(json.loads(path.read_text(encoding="utf-8")))
        return f"backlog ({len(items['nodes'])} items)"

    def journal(path: Path) -> str:
        content = path.read_bytes()
        # A torn last line is repaired by the next write.
        parse_audit_events(content[: content.rfind(b"\n") + 1])
        return "audit journal"

    def configuration(path: Path) -> str:
        parse_config(path.read_text(encoding="utf-8"))
        return "configuration"

    for relative, load in (
        (CONFIG_FILE, configuration),
        (BACKLOG_FILE, backlog),
        (AUDIT_FILE, journal),
    ):
        path = project_root / relative
        if not path.is_file():
            continue
        try:
            loaded.append(load(path))
        except ConfigError as error:
            problems.append(str(error))
        except Exception as error:  # noqa: BLE001 - any failure is the finding
            problems.append(f"{relative}: {error}")

    data = {"initialized": True, "loaded": loaded, "problems": problems}
    if problems:
        return Check("project", False, "; ".join(problems), data)
    detail = ", ".join(loaded) if loaded else "initialized, no state files yet"
    return Check("project", True, detail, data)


def _configuration(project_root: Path) -> dict[str, Any] | None:
    """Return the project's settings, or None when there is nothing to read.

    It reads the file as it is: the state layer would create a lock file. A file
    that can't be read is the project check's finding.
    """

    from aio_agentic_sdlc.config import ConfigError, parse_config
    from aio_agentic_sdlc.workspace import CONFIG_FILE, WORKSPACE_DIR

    if not (project_root / WORKSPACE_DIR).is_dir():
        return None
    path = project_root / CONFIG_FILE
    if not path.is_file():
        return {}
    try:
        return parse_config(path.read_text(encoding="utf-8"))
    except (ConfigError, OSError, UnicodeError):
        return None


def check_kits(project_root: Path) -> Check | None:
    """Say what the person chose about each kit, and whether it is set up here."""

    from aio_agentic_sdlc.product_setup import DECLINED, KITS

    choices = (_configuration(project_root) or {}).get("kits")
    if not isinstance(choices, dict):
        return None
    said = {}
    for kit in KITS:
        if kit.name not in choices:
            continue
        if choices[kit.name] == DECLINED:
            said[kit.name] = "declined"
        elif (project_root / kit.project_file).is_file():
            said[kit.name] = "chosen and set up"
        else:
            said[kit.name] = "chosen, not set up in this project yet"
    if not said:
        return None
    detail = "; ".join(f"{name} {state}" for name, state in said.items())
    return Check("kits", True, detail, {"kits": said})


def check_builder(project_root: Path) -> Check | None:
    """Say which agent `apply` hands the work to, once there is a project."""

    from aio_agentic_sdlc.agent_runtime import missing_runtime, resolve_runtime

    config = _configuration(project_root)
    if config is None:
        return None
    if missing := missing_runtime(config=config):
        return Check("builder", True, missing, {"runtime": None}, warning=True)
    name = resolve_runtime(config=config).name
    return Check("builder", True, f"{name} builds the work", {"runtime": name})


def run_doctor(
    project_root: str | Path = ".",
    *,
    mcp: bool = True,
    timeout: float = 60.0,
) -> dict[str, Any]:
    root = Path(project_root).resolve()
    checks = [
        Check(
            "package",
            True,
            f"aio-agentic-sdlc {__version__} on Python "
            f"{sys.version_info.major}.{sys.version_info.minor}",
            {"version": __version__},
        ),
        check_entry_points(),
    ]
    if mcp:
        checks.append(check_mcp_server(root, timeout=timeout))
    checks.append(check_project(root))
    checks += filter(None, (check_builder(root), check_kits(root)))
    return {
        "passed": all(check.passed for check in checks),
        "project_root": str(root),
        "checks": [asdict(check) for check in checks],
    }


def render_doctor(report: dict[str, Any]) -> str:
    lines = []
    for check in report["checks"]:
        mark = "FAIL" if not check["passed"] else "warn" if check["warning"] else "ok  "
        lines.append(f"{mark} {check['name']}: {check['detail']}")
    lines.append("")
    if not report["passed"]:
        lines.append("Some checks failed.")
    elif any(check["warning"] for check in report["checks"]):
        lines.append("The installation works. The project needs attention: see warn.")
    else:
        lines.append("All checks passed.")
    return "\n".join(lines)
