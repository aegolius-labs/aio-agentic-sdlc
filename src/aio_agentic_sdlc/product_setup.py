"""Product Setup: one setup for the framework and the kits a person wants.

`aio-sdlc setup` prepares the project, records which kits the person chose, and
says what is present, what is missing and the exact command that installs it.
It installs nothing and never writes to GitHub: the backlog kit's own setup
creates the board, from a plan that the person confirms.

A kit is present when it is bundled in the same plugin as the framework's skill,
or when the host lists it as installed.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aio_agentic_sdlc.core import BacklogOperationError

USE = "use"
DECLINED = "declined"


@dataclass(frozen=True)
class Kit:
    """A product that extends the framework."""

    name: str
    purpose: str
    marketplace: str
    skill: str
    project_file: str
    next_step: str


KITS = (
    Kit(
        name="agentic-backlog-kit",
        purpose="shows the work on GitHub Issues and a Project",
        marketplace="aegolius-labs-backlog",
        skill="backlog-init",
        project_file=".agentic-backlog/manifest.json",
        next_step="use its backlog-init skill, which shows a plan before it "
        "writes to GitHub",
    ),
    Kit(
        name="agentic-qa-kit",
        purpose="tests the software and keeps the evidence",
        marketplace="aegolius-labs-qa",
        skill="qa-workflow",
        project_file=".agentic-qa/manifest.json",
        next_step="nothing to do now: its first QA session sets it up",
    ),
)
KIT_NAMES = tuple(kit.name for kit in KITS)


@dataclass(frozen=True)
class Host:
    """How one agent host installs and lists plugins."""

    command: str
    install: tuple[str, ...]


HOSTS = {
    "claude-code": Host(
        "claude",
        (
            "claude plugin marketplace add aegolius-labs/{name}",
            "claude plugin install {name}@{marketplace}",
        ),
    ),
    "codex": Host(
        "codex",
        (
            "codex plugin marketplace add aegolius-labs/{name}",
            "codex plugin add {name}@{marketplace}",
        ),
    ),
    "antigravity": Host(
        "agy", ("agy plugin install https://github.com/aegolius-labs/{name}",)
    ),
}


def installed_plugins(host: str) -> str | None:
    """Return the host's own list of plugins, or None when it can't be read."""

    command = shutil.which(HOSTS[host].command)
    if command is None:
        return None
    try:
        result = subprocess.run(
            [command, "plugin", "list"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def _is_listed(name: str, listed: str) -> bool:
    """Whether a host's list shows the plugin as installed.

    Codex also lists the plugins that a marketplace only offers.
    """

    return any(
        name in line and "not installed" not in line for line in listed.splitlines()
    )


def record_choices(
    config: dict[str, Any], use: list[str], declined: list[str]
) -> dict[str, Any]:
    """Return the configuration with the person's answers about the kits.

    A kit that the person didn't answer about keeps its earlier answer.
    """

    both = sorted(set(use) & set(declined))
    if both:
        raise BacklogOperationError(f"{', '.join(both)} is both used and declined.")
    choices = config.get("kits", {})
    if not isinstance(choices, dict) or not set(choices.values()) <= {USE, DECLINED}:
        raise BacklogOperationError(
            f'config.json kits must map each kit to "{USE}" or "{DECLINED}".'
        )
    answers = {**dict.fromkeys(use, USE), **dict.fromkeys(declined, DECLINED)}
    if not answers:
        return config
    return {**config, "kits": {**choices, **answers}}


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-25T23:28:52.727147+00:00","approved_by":"Felix","candidate_reality_id":"93c906de-a153-563d-ade2-3ea074ea2e6b","evidence_digest":"18a8b5405ac3710b2821c46688d3c04f220d3aff9514ef01a715ac13e791fd11","intent_id":"3ce32f67-6d60-5bb0-9d8b-3da9940d6572","rationale":"report_products says for each kit what is present, chosen, set up and next; the rest of its module records the answers and prints the report. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/product_setup.py","source_sha256":"514c60a90ff83b9a38f4738b9a29fea898ea276064c2440102612661d31e988d","symbol_kind":"function","symbol_name":"report_products","symbol_sha256":"433dabccd923d0dd6989d57daddc14ae64dee37af7d2dea0413a666ea5bfcabb"}
# aio-sdlc-node: 3ce32f67-6d60-5bb0-9d8b-3da9940d6572
def report_products(
    project_path: str | Path,
    config: dict[str, Any],
    host: str,
    plugin_root: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Say for each kit whether it is present, chosen and set up, and what is next.

    `present` is None when neither the plugin nor the host could tell.
    """

    listed: str | None = None
    asked_host = False
    products = []
    for kit in KITS:
        choice = config.get("kits", {}).get(kit.name)
        present: bool | None = (
            plugin_root is not None
            and (Path(plugin_root) / "skills" / kit.skill / "SKILL.md").is_file()
        )
        if not present:
            if not asked_host:
                listed, asked_host = installed_plugins(host), True
            present = None if listed is None else _is_listed(kit.name, listed)
        ready = (Path(project_path) / kit.project_file).is_file()
        install = [
            line.format(name=kit.name, marketplace=kit.marketplace)
            for line in HOSTS[host].install
        ]
        if choice == DECLINED:
            next_step = "nothing: the person declined it"
        elif choice is None:
            next_step = "ask the person whether they want it"
        elif not present:
            next_step = "the person installs it, then starts a new session"
        elif ready:
            next_step = "nothing: this project is set up"
        else:
            next_step = kit.next_step
        products.append(
            {
                "name": kit.name,
                "purpose": kit.purpose,
                "present": present,
                "choice": choice,
                "set_up": ready,
                "next": next_step,
                "install": [] if present or choice == DECLINED else install,
            }
        )
    return products


def render_products(products: list[dict[str, Any]]) -> str:
    """Render the report for a person."""

    presence = {
        True: "installed",
        False: "not installed",
        None: "could not tell whether it is installed",
    }
    lines = []
    for product in products:
        lines.append(f"{product['name']}: {product['purpose']}")
        lines.append(f"  {presence[product['present']]}")
        lines.append(f"  Next: {product['next']}")
        lines += [f"    {command}" for command in product["install"]]
    return "\n".join(lines)
