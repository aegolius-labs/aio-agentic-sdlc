#!/usr/bin/env python3
import argparse
import importlib.resources
import json
import os
import re
import sys
from pathlib import Path

from . import __version__
from .agent_runtime import (
    CLAUDE_CODE,
    CODEX,
    RUNTIMES,
    missing_runtime,
    resolve_runtime,
)
from .config import load_config, save_config
from .core import (
    VALID_STATUSES,
    _get_blockers,
    _get_status,
    add_blocker,
    add_item,
    get_next_item,
    get_requires,
    load_backlog,
    prioritize_items,
    remove_blocker,
    remove_item,
    save_backlog,
    set_status,
    update_item,
)
from .person_name import person_name
from .product_setup import (
    HOSTS,
    KIT_NAMES,
    record_choices,
    render_products,
    report_products,
)
from .usage_evidence import SOURCES, VERDICTS, recorded
from .workspace import (
    ARCHIVE_DIR,
    BACKLOG_FILE,
    CONFIG_FILE,
    INBOX_DIR,
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    ensure_workspace,
    ignore_local_state,
    migrate_legacy_workspace,
)

# The end of a name that the diff gives to a task: its requirement and GUID.
REQUIREMENT_IN_NAME = re.compile(r"'(.+)' \[[0-9a-f-]{36}\]$")

SOURCE_URL = "git+https://github.com/aegolius-labs/aio-agentic-sdlc"
RELEASE = re.compile(r"\d+\.\d+\.\d+")

STATUS_BADGES = {
    "New": "🆕",
    "In Progress": "🚧",
    "Completed": "✅",
    "Blocked": "🚫",
}


def _inject_agent_skills():
    """Give agents without the plugin a skill for this project.

    Its commands name the release that wrote it, so they keep working the same.
    """
    try:
        content = (
            importlib.resources.files("aio_agentic_sdlc")
            .joinpath("templates", "aio-agentic-sdlc", "SKILL.md")
            .read_text(encoding="utf-8")
        )
    except Exception as e:
        print(
            f"[WARNING] Could not load bundled SKILL.md template: {e}", file=sys.stderr
        )
        return
    if RELEASE.fullmatch(__version__):
        content = content.replace(SOURCE_URL + "`", f"{SOURCE_URL}@v{__version__}`")

    # Claude Code reads .claude/skills; Codex and Antigravity read .agents/skills.
    for host_dir in (".agents", ".claude"):
        skill_dir = os.path.join(host_dir, "skills", "aio-agentic-sdlc")
        os.makedirs(skill_dir, exist_ok=True)

        skill_file = os.path.join(skill_dir, "SKILL.md")
        with open(skill_file, "w", encoding="utf-8") as f:
            f.write(content)

        print(f"Added the project skill {Path(skill_file).as_posix()}")


def _inject_platform_rules(platforms_str):
    """Generate platform-specific configuration files based on the SSoT rules."""
    if not platforms_str:
        return

    try:
        rules_content = (
            importlib.resources.files("aio_agentic_sdlc")
            .joinpath("templates", "aio-agentic-sdlc", "RULES.md")
            .read_text(encoding="utf-8")
        )
    except Exception as e:
        print(
            f"[WARNING] Could not load bundled RULES.md template: {e}", file=sys.stderr
        )
        return

    platforms = [p.strip().lower() for p in platforms_str.split(",")]

    for platform in platforms:
        if platform == "claude":
            with open("CLAUDE.md", "a", encoding="utf-8") as f:
                f.write(f"\n## Agentic Backlog Rules\n{rules_content}\n")
            print("Success! Injected rules into CLAUDE.md")

        elif platform == "cursor":
            cursor_dir = os.path.join(".cursor", "rules")
            os.makedirs(cursor_dir, exist_ok=True)
            cursor_file = os.path.join(cursor_dir, "aio-agentic-sdlc.mdc")
            with open(cursor_file, "w", encoding="utf-8") as f:
                f.write(
                    f"---\ndescription: Agentic Backlog Behavioral Rules\nglobs: *\n---\n\n{rules_content}"
                )
            print(f"Success! Injected rules into {cursor_file}")

        elif platform in ("copilot", "vscode", "gh-copilot"):
            gh_dir = ".github"
            os.makedirs(gh_dir, exist_ok=True)
            copilot_file = os.path.join(gh_dir, "copilot-instructions.md")
            with open(copilot_file, "a", encoding="utf-8") as f:
                f.write(f"\n## Agentic Backlog Rules\n{rules_content}\n")
            print(f"Success! Injected rules into {copilot_file}")

        elif platform == "antigravity":
            agy_dir = os.path.join(".agents", "rules")
            os.makedirs(agy_dir, exist_ok=True)
            agy_file = os.path.join(agy_dir, "aio-agentic-sdlc.md")
            with open(agy_file, "w", encoding="utf-8") as f:
                f.write(rules_content)
            print(f"Success! Injected rules into {agy_file}")

        elif platform == "agile":
            with open("AGENTS.md", "a", encoding="utf-8") as f:
                f.write(f"\n## Agentic Backlog Rules\n{rules_content}\n")
            print("Success! Injected rules into AGENTS.md")

        else:
            print(
                f"[WARNING] Unknown platform '{platform}'. Supported: claude, cursor, copilot, antigravity, agile",
                file=sys.stderr,
            )


HIERARCHY_CHOICES = {"simple": "1", "deep": "2"}


def _choose_delivered_when(requested, current, interactive):
    """Settle whether a merge or a release counts as delivered in this project."""

    from .delivery import DELIVERED_WHEN, RELEASE, suggest_delivered_when

    if requested or current:
        return requested or current
    suggestion, reason = suggest_delivered_when(".")
    if interactive:
        default = DELIVERED_WHEN.index(suggestion) + 1
        try:
            answer = input(
                "When does finished work count as delivered? 1. When it is merged "
                "(work that is not published), 2. When it is released "
                f"[{default}, because {reason}]: "
            ).strip()
        except (EOFError, OSError, IOError):
            answer = ""
        return {"1": DELIVERED_WHEN[0], "2": RELEASE}.get(answer, suggestion)
    print(
        f"Nobody was asked what counts as delivered, so it is '{suggestion}', "
        f"because {reason}. The project's user decides this: to change it, run "
        "init again with --delivered-when merge or release."
    )
    return suggestion


def init_cmd(args):
    migration = migrate_legacy_workspace(".")
    if migration["changed"]:
        print("Migrated legacy framework paths into .aio-agentic-sdlc/.")
    print("\n--- AIO Agentic SDLC project setup ---")
    requested_hierarchy = getattr(args, "hierarchy", None)
    requested_validation = getattr(args, "validation", None)
    interactive = not getattr(args, "yes", False) and sys.stdin.isatty()
    if requested_hierarchy:
        choice = HIERARCHY_CHOICES[requested_hierarchy]
    elif not interactive:
        choice = "1"
    else:
        print("1. Simple Hierarchy: Epic -> Feature -> Task/Bug")
        print(
            "2. Deep Hierarchy: Initiative -> Theme -> Epic -> Feature -> User Story/Tech Story/Bug -> Task -> SubTask"
        )
        print("3. Custom Hierarchy: Define your own")
        try:
            choice = (
                input("Select your Semantic Roadmap Graph schema (1/2/3) [1]: ").strip()
                or "1"
            )
        except (EOFError, OSError, IOError):
            choice = "1"

    hierarchy = {}
    if choice == "1":
        hierarchy = {"1": ["Epic"], "2": ["Feature"], "3": ["Task", "Bug"]}
    elif choice == "2":
        hierarchy = {
            "1": ["Initiative"],
            "2": ["Theme"],
            "3": ["Epic"],
            "4": ["Feature"],
            "5": ["User Story", "Tech Story", "Bug"],
            "6": ["Task"],
            "7": ["SubTask"],
        }
    else:
        print(
            "Define your custom hierarchy levels (comma separated types). Press Enter with no input to finish."
        )
        level = 1
        while True:
            try:
                types_input = input(f"Level {level} types: ").strip()
            except (EOFError, OSError, IOError):
                break
            if not types_input:
                break
            hierarchy[str(level)] = [t.strip() for t in types_input.split(",")]
            level += 1

    if requested_validation:
        val_choice = "1" if requested_validation == "strict" else "2"
    elif not interactive:
        val_choice = "2"
    else:
        try:
            val_choice = (
                input(
                    "Select Validation Mode: 1. Strict (direct parent only), 2. Flex (any higher level parent) [2]: "
                ).strip()
                or "2"
            )
        except (EOFError, OSError, IOError):
            val_choice = "2"
    validation_mode = "strict" if val_choice == "1" else "flex"
    print(
        f"Hierarchy: {' -> '.join('/'.join(types) for types in hierarchy.values())}; "
        f"validation: {validation_mode}."
    )

    ensure_workspace()
    existing = load_config()
    delivered_when = _choose_delivered_when(
        getattr(args, "delivered_when", None),
        existing.get("delivered_when"),
        interactive,
    )
    print(f"Finished work counts as delivered on: {delivered_when}.")
    # Settings that init does not ask about, such as the runtime, are kept.
    config = {
        **existing,
        "core": {"validation_mode": validation_mode, "mode": "local"},
        "hierarchy": hierarchy,
        "delivered_when": delivered_when,
    }
    ignore_local_state()
    save_config(config)

    if not os.path.exists(BACKLOG_FILE):
        nodes = {}
        if not getattr(args, "empty", False):
            from .detect import import_existing_tasks

            for name, item in import_existing_tasks().items():
                nodes[name] = {**item, "item_type": "Task"}

        data = {"nodes": nodes, "edges": []}
        save_backlog(data, operation="backlog.initialize")

        if nodes:
            print(
                f"Success! Initialized {BACKLOG_FILE} with {len(nodes)} imported tasks."
            )
        else:
            print(f"Success! Initialized empty {BACKLOG_FILE}")
    else:
        print(f"File {BACKLOG_FILE} already exists. Schema updated.")

    if not getattr(args, "has_plugin", False):
        _inject_agent_skills()
    platforms_arg = getattr(args, "platforms", None)
    if platforms_arg:
        _inject_platform_rules(platforms_arg)


def _has_plugin_skill(plugin_root):
    """Whether the agent already has the full skill from the plugin."""

    return bool(plugin_root) and (
        Path(plugin_root, "skills", "manage-sdlc", "SKILL.md").is_file()
    )


def setup_cmd(args):
    # Refuse a contradictory answer before anything is written.
    record_choices({}, args.use, args.decline)
    config = load_config()
    if config.get("hierarchy") is None:
        init_cmd(
            argparse.Namespace(
                yes=True,
                empty=True,
                validation=config.get("core", {}).get("validation_mode"),
                delivered_when=args.delivered_when,
                has_plugin=_has_plugin_skill(args.plugin_root),
            )
        )
    config = load_config()
    changed = record_choices(config, args.use, args.decline)
    if args.delivered_when:
        changed = {**changed, "delivered_when": args.delivered_when}
    if "runtime" not in changed and args.host in (CLAUDE_CODE, CODEX):
        changed = {**changed, "runtime": args.host}
    if changed != config:
        save_config(changed)
    print("\nThis project is set up for the framework.")
    if "delivered_when" not in changed:
        print(
            "Ask the person when finished work counts as delivered, then run this "
            "again with --delivered-when merge or release."
        )
    if missing := missing_runtime("."):
        print(f"No agent can build the work yet. {missing}")
    else:
        print(f"The agent that builds the work: {resolve_runtime('.').name}.")
        if resolve_runtime(".").name == CLAUDE_CODE and not changed.get(
            "agent_commands"
        ):
            print(
                "It can't run the project's tests. To let it, ask the person first, "
                "because code that it wrote then runs without asking them. Then list "
                f"the command in {CONFIG_FILE}, for example "
                '"agent_commands": ["npm test"].'
            )
    print("\nThe kits:\n")
    print(render_products(report_products(".", changed, args.host, args.plugin_root)))


def add_cmd(args):
    warnings = add_item(
        name=args.name,
        impact=args.impact,
        effort=args.effort,
        category=args.category,
        description=getattr(args, "description", None),
        requires=getattr(args, "requires", None),
        ai_driven=args.ai_driven,
        status=args.status,
        blockers=args.blockers,
    )
    for w in warnings:
        print(f"[WARNING] {w}", file=sys.stderr)
    print(f"Success! Added '{args.name}' to backlog.")


def update_cmd(args):
    try:
        warnings = update_item(
            name=args.name,
            impact=args.impact,
            effort=args.effort,
            category=getattr(args, "category", None),
            description=getattr(args, "description", None),
            requires=getattr(args, "requires", None),
            ai_driven=args.ai_driven,
            status=args.status,
            blockers=args.blockers,
        )
        for w in warnings:
            print(f"[WARNING] {w}", file=sys.stderr)
        print(f"Success! Updated '{args.name}'.")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def prioritize_cmd(args):
    try:
        if prioritize_items():
            print("Success! Backlog prioritized.")
        else:
            print("Backlog is empty.")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def export_cmd(args):
    data = load_backlog()
    nodes = data.get("nodes", {})

    out_file = args.out
    lines = [
        "# Prioritized Backlog",
        "",
        "This backlog is automatically managed. Scores are calculated using a 3D Matrix (Impact/Effort/Dependency).",
        "Topological sorting guarantees prerequisites are fulfilled first.",
        "",
    ]

    for i, (name, item) in enumerate(nodes.items(), 1):
        ai_tag = " 🤖 *(AI Generated Skeleton)*" if item.get("ai_driven") else ""
        reqs = ", ".join(get_requires(data, name)) or "None"
        scores = item.get("scores", {})
        base = scores.get("base", 0)
        final = scores.get("final", 0)
        status = _get_status(item)
        badge = STATUS_BADGES.get(status, "")

        lines.append(f"## {i}. {badge} {name}{ai_tag}")
        lines.append(f"**Status:** {status}")
        lines.append(f"**Category:** {item.get('category', 'None')}")
        lines.append(f"**Dependencies:** {reqs}")
        lines.append(
            f"**Matrix:** Impact {item.get('impact', 0)} / Effort {item.get('effort', 0)} (Base: {base}) -> **Final Score: {final}**"
        )
        desc = item.get("description")
        if desc:
            lines.append("")
            lines.append(f"**Description:**\n{desc}")
        blockers = _get_blockers(item)
        if blockers:
            lines.append("")
            lines.append(f"> **⚠️ Blocked by:** {', '.join(blockers)}")
        lines.append("")

    with open(out_file, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Success! Exported human-readable backlog to {out_file}")


def _item_name(given):
    """Return the backlog item a person means by its requirement's name.

    An item's full name ends with its requirement's GUID. The requirement's name
    alone is enough when only one item has it.
    """

    items = (load_backlog() or {}).get("nodes") or {}
    if given in items:
        return given
    matches = [
        name
        for name in items
        if (found := REQUIREMENT_IN_NAME.search(name)) and found[1] == given
    ]
    if len(matches) > 1:
        raise ValueError(
            f"More than one item is about '{given}'. Give the full name: "
            + "; ".join(matches)
        )
    return matches[0] if matches else given


def status_cmd(args):
    if args.name is None:
        from .project_status import project_status, render_project_status

        try:
            report = project_status(".")
        except ValueError as e:
            print(f"Error reading the project: {e}", file=sys.stderr)
            sys.exit(1)
        if args.format == "json":
            print(json.dumps(report, indent=2))
        else:
            print(render_project_status(report))
        return
    if args.new_status is None:
        print(
            "Give the item's new status too, or no name to see where the project "
            "stands.",
            file=sys.stderr,
        )
        sys.exit(2)
    try:
        args.name = _item_name(args.name)
        set_status(args.name, args.new_status)
        print(f"Success! '{args.name}' status set to '{args.new_status}'.")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def view_cmd(_args):
    from .project_view import project_view

    try:
        view = project_view(".")
    except ValueError as e:
        print(f"Error reading the project: {e}", file=sys.stderr)
        sys.exit(1)
    # ASCII only, so that a Windows console's code page can't break it.
    print(json.dumps(view, indent=2))


def propose_cmd(args):
    import asyncio

    from .idea_intake import propose_requirement

    try:
        found = asyncio.run(propose_requirement(args.words))
    except Exception as e:
        print(f"Nothing was proposed: {e}", file=sys.stderr)
        sys.exit(1)
    if args.format == "json":
        # The agent's own output is on stdout too, so the result goes last.
        print("\n" + json.dumps(found))
    elif found["created"]:
        print(
            f"\nProposed '{found['name']}' ({found['id']}). It waits for a person: "
            "show it with `dag-tool intent-summary`, and record their decision with "
            "`dag-tool intent decide`."
        )
    else:
        print(f"\nNothing new: '{found['name']}' ({found['id']}) covers it already.")


def ui_cmd(args):
    from .ui_server import serve_ui

    projects = args.project or ([] if args.sample or args.read_only else ["."])
    try:
        server = serve_ui(
            projects=projects,
            read_only=args.read_only,
            sample=args.sample,
            agent=args.agent,
            port=args.port,
            person=args.person,
            tailnet_host=args.tailnet_host,
            tailnet_user=args.tailnet_user,
        )
    except (OSError, ValueError) as e:
        print(f"Error starting the page: {e}", file=sys.stderr)
        sys.exit(1)
    with server:
        print(f"Open http://127.0.0.1:{server.server_port} (Ctrl+C stops it).")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def block_cmd(args):
    try:
        args.name = _item_name(args.name)
        add_blocker(args.name, args.reason)
        print(f"Success! Added blocker to '{args.name}': {args.reason}")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def unblock_cmd(args):
    try:
        args.name = _item_name(args.name)
        remove_blocker(args.name, args.reason)
        print(f"Success! Removed blocker from '{args.name}': {args.reason}")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def remove_cmd(args):
    try:
        remove_item(args.name)
        print(f"Success! Removed '{args.name}' completely from backlog.")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def next_cmd(args):
    target_data, warning = get_next_item()

    if target_data is None:
        result = {"target": None, "warning": warning}
        if args.format == "human":
            print(warning)
        else:
            print(json.dumps(result, indent=2))
        return

    result = {"target": target_data}
    if warning:
        result["warning"] = warning

    if args.format == "human":
        print(f"Next workable item: {target_data['name']}")
        if target_data.get("description"):
            print(f"  Description: {target_data['description']}")
        print(f"  Impact: {target_data['impact']} | Effort: {target_data['effort']}")
        print(f"  Category: {target_data['category']}")
        print(f"  Score: {target_data['scores'].get('final', 'N/A')}")
        if warning:
            print(f"  [!] {warning}")
    else:
        print(json.dumps(result, indent=2))


async def _run_architect_subagent(inbox_files):
    """Have an agent turn documents into requirements, and say what came of each.

    Returns whether a requirement was written.
    """

    from .document_intake import plan_documents

    written = False
    for found in await plan_documents(inbox_files):
        document = found["document"]
        if found["error"]:
            print(
                f"Warning: nothing was planned from {document}: {found['error']}",
                file=sys.stderr,
            )
            continue
        written = written or bool(found.get("created") or found.get("revised"))
        for name in found.get("created", []):
            print(
                f"Drafted '{name}' from {document}. It waits for a person's yes.",
                file=sys.stderr,
            )
        for name in found.get("revised", []):
            print(
                f"Rewrote '{name}' after {document}. It waits for a person's yes.",
                file=sys.stderr,
            )
        if covered := found.get("covered"):
            print(
                f"Already covered in {document}: {', '.join(covered)}.",
                file=sys.stderr,
            )
    return written


def _revise_requested(answers=False):
    """Have an agent rewrite what a person wants changed. Return what came of each."""

    import asyncio

    from .idea_intake import revise_requested

    results = asyncio.run(revise_requested(answers))
    for found in results:
        if found["error"]:
            print(
                f"Warning: '{found['name']}' still lacks what a person said about it: "
                f"{found['error']}",
                file=sys.stderr,
            )
        else:
            print(f"Rewrote '{found['name']}'. It waits for a person's yes.")
    return results


def revise_cmd(_args):
    try:
        results = _revise_requested(answers=True)
    except Exception as e:
        print(f"Nothing was rewritten: {e}", file=sys.stderr)
        sys.exit(1)
    if not results:
        print("No requirement waits to be rewritten.")
    if any(found["error"] for found in results):
        sys.exit(1)


def _require_dags():
    """Say what to run first in a project that has nothing to compare yet."""

    if not os.path.exists(INTENTION_DAG_FILE):
        raise ValueError(
            "this project has no requirement yet. Write what you want as Intent IR "
            "and add it with `dag-tool intent create-node`, or tell your agent what "
            "you want if it has the SDLC plugin."
        )
    if not os.path.exists(REALITY_DAG_FILE):
        raise ValueError(
            "nothing has compared the code with the requirements yet. Run `dag-tool "
            f"generate-reality --dir . --system <name> --output {REALITY_DAG_FILE}`."
        )


def _read_decisions(args):
    """Return the triage decisions to use, or None.

    Without --decisions they come from the project's own decisions file.
    """

    from .drift_triage import read_decisions

    named = getattr(args, "decisions", None)
    decisions, path = read_decisions(named)
    if path is not None and not named:
        print(f"Using the triage decisions in {path.as_posix()}.", file=sys.stderr)
    return decisions


def plan_cmd(args):
    import asyncio
    import glob
    import json
    import os

    from .archiver import PRDArchiver
    from .dag_manager import DAGManager
    from .diffing_engine import DiffingEngine, DiffPolicy
    from .orchestrator_loop import (
        authorized_subjects,
        name_authorized_work,
        workspace_evidence,
    )

    try:
        decisions = _read_decisions(args)
        planned = False
        if os.path.exists(INBOX_DIR) and os.path.isdir(INBOX_DIR):
            inbox_files = glob.glob(os.path.join(INBOX_DIR, "*.md"))
            if inbox_files:
                planned = asyncio.run(_run_architect_subagent(inbox_files))
                archiver = PRDArchiver(archive_dir=ARCHIVE_DIR)

                # Check if PRDs were reflected in the canonical Intention DAG.
                dag_nodes = set()
                try:
                    import yaml

                    with open(INTENTION_DAG_FILE, "r", encoding="utf-8") as f:
                        content = f.read()
                        dag_data = yaml.safe_load(content) or {}
                    nodes = dag_data.get("nodes", [])
                    if isinstance(nodes, list):
                        for n in nodes:
                            if isinstance(n, dict):
                                if "id" in n:
                                    dag_nodes.add(n["id"])
                                if "name" in n:
                                    dag_nodes.add(n["name"])
                                intent = n.get("intent") or {}
                                for source in intent.get("provenance") or []:
                                    reference = str(source.get("reference", ""))
                                    path = reference.split("#", 1)[0]
                                    dag_nodes.add(path.rsplit("/", 1)[-1])
                            else:
                                dag_nodes.add(str(n))
                    elif isinstance(nodes, dict):
                        dag_nodes.update(nodes.keys())
                except Exception:
                    pass

                for file_path in inbox_files:
                    try:
                        filename = os.path.basename(file_path)
                        if filename in dag_nodes:
                            archiver.archive(file_path)
                        else:
                            print(
                                f"Warning: no requirement cites {filename}, so it "
                                "stays in the inbox. Delete it if it asks for "
                                "nothing new, or the next plan reads it again.",
                                file=sys.stderr,
                            )
                    except Exception as e:
                        print(f"Error archiving {file_path}: {e}", file=sys.stderr)

        _revise_requested()
        if planned and not os.path.exists(REALITY_DAG_FILE):
            # Nothing is approved yet, so there is no work to compare.
            print("Next: `aio-sdlc status` says what to read and approve.")
            return
        _require_dags()
        intention_dag = DAGManager.load(INTENTION_DAG_FILE)
        reality_dag = DAGManager.load(REALITY_DAG_FILE)
        evidence = workspace_evidence()
        # The same diff that apply turns into tasks.
        engine = DiffingEngine(
            intention_dag,
            reality_dag,
            policy=DiffPolicy.complete(intention_dag),
            evidence=evidence,
        )
        diff = engine.calculate_diff()
        name_authorized_work(
            diff, authorized_subjects(intention_dag, reality_dag, decisions, evidence)
        )
        tasks = diff.get("nodes", {}).values()
        print(json.dumps(diff, indent=2))
        ready = sum(task["implementation_authorized"] for task in tasks)
        if ready < len(tasks):
            print(
                f"`aio-sdlc apply` would take {ready} of these {len(tasks)} task(s). "
                "The others wait for a person: approve the intent or record a triage "
                "decision with `dag-tool triage-decide`.",
                file=sys.stderr,
            )
    except Exception as e:
        print(f"Error computing diff: {e}", file=sys.stderr)
        sys.exit(1)


def apply_cmd(args):
    import asyncio

    from .approval_gate import awaiting_approval
    from .core import load_backlog
    from .orchestrator_loop import (
        NO_CHANGES,
        main_loop,
        triage_subject_key,
        unfinished_diff_tasks,
    )
    from .project_status import confirm_command
    from .qa_step import ADDED_APPROVALS, QA_BLOCKERS, describe_qa, needs_new_check

    try:
        decisions = _read_decisions(args)
        _require_dags()
        executed = asyncio.run(main_loop(decisions))
        item = ((load_backlog() or {}).get("nodes") or {}).get(executed) or {}
        for blocker in item.get("blockers", []):
            if blocker.startswith(ADDED_APPROVALS):
                print(
                    f"{blocker}\nTo go on, run `aio-sdlc unblock "
                    f'"{executed}" "{ADDED_APPROVALS}"`.\n'
                )
        if item.get("variance"):
            print(
                f"Apply stopped at '{executed}': the agent reported that it can't be "
                f"built as written.\n\n{item['variance']['report']}\n\n"
                f"The report is in {item['variance']['document']}. Revise the intent "
                "(dag-tool intent set), or run `aio-sdlc plan` to have the Architect "
                "propose a revision. Once the revision is approved and triaged, the "
                "next apply tries again. If the report is wrong, run `aio-sdlc unblock "
                f'"{executed}" "Variance report"`.'
            )
        elif NO_CHANGES in item.get("blockers", []):
            print(
                f"The agent returned from '{executed}' without changing any project "
                "file, so nothing was built. Its reply above may say why; often it "
                "was not allowed to edit files. The task is blocked. To try again, "
                f'run `aio-sdlc unblock "{executed}" "No changes"`, then apply. If '
                "the code already meets the requirement, record its evidence."
            )
        elif blocker := next(
            (b for b in QA_BLOCKERS.values() if b in item.get("blockers", [])), None
        ):
            again = "check" if needs_new_check(item["qa"]) else "build"
            print(
                f"Apply built '{executed}' and stopped: a person must look at it. "
                f"{describe_qa(item['qa'])}\n\n{item['qa']['report']}\n\n"
                f"To have an agent {again} it again, run `aio-sdlc unblock "
                f'"{executed}" "{blocker.split(":", 1)[0]}"`, then apply. If the '
                "requirement itself is wrong, revise the intent. If the work is "
                "right, map it and record its evidence."
            )
        elif executed:
            if item.get("qa"):
                print(f"{describe_qa(item['qa'])}\n")
                if item["qa"]["report"]:
                    print(f"{item['qa']['report']}\n")
            kind, _, intent_id = (triage_subject_key(item) or "").partition(":")
            proof = confirm_command(item, intent_id) if kind == "intent" else None
            if proof:
                print(
                    f"Apply built '{executed}'. Try it. If it is right, this runs its "
                    "tests, and records the code and the evidence when they pass:\n\n"
                    f"   {proof}"
                )
                return
            mapping = (
                "check the mapping, because this code was mapped before (dag-tool "
                "mapping receipt check, then receipt review and refresh)"
                if item.get("action") == "verify_acceptance"
                else "approve which code implements it (dag-tool mapping review, then "
                "approve)"
            )
            print(
                f"Apply executed '{executed}'. It is blocked as awaiting evidence "
                "until a later apply no longer finds it in the diff; then it "
                "awaits `aio-sdlc approve` unless approval_mode is bypass. "
                "First regenerate Reality (dag-tool generate-reality), "
                f"{mapping}, record "
                "acceptance evidence (dag-tool evidence record) and regenerate "
                "Reality again."
            )
        elif waiting := awaiting_approval():
            print(
                "Apply completed: no work is left to build. A person must accept or "
                f"send back {len(waiting)} finished task(s). `aio-sdlc approve` lists "
                "them."
            )
        elif not unfinished_diff_tasks():
            print(
                "Apply completed: nothing is left to build. The code meets every "
                "requirement in the Intention DAG that is approved."
            )
        else:
            print(
                "Apply completed: no triage-authorized work. Approve intent and "
                "record triage decisions (dag-tool triage) to authorize implementation."
            )
    except Exception as e:
        print(f"Error during apply: {e}", file=sys.stderr)
        sys.exit(1)


def approve_cmd(args):
    from .approval_gate import approve_task, awaiting_approval, changed_mapping
    from .audit_time import audit_time
    from .qa_step import describe_qa

    try:
        if args.name is None:
            items = (load_backlog() or {}).get("nodes") or {}
            waiting = awaiting_approval()
            if not waiting:
                print("No work is awaiting approval.")
            for name in waiting:
                print(name)
                if items[name].get("qa"):
                    print(f"  {describe_qa(items[name]['qa'])}")
                    for line in items[name]["qa"]["report"].splitlines():
                        print(f"  | {line}".rstrip())
                else:
                    print("  No check by a separate QA agent is recorded for it.")
                if changed := changed_mapping(name):
                    print(f"  {changed}")
            return
        if not args.approved_by or not args.rationale:
            raise ValueError("approve needs --approved-by and --rationale")
        args.name = _item_name(args.name)
        item = approve_task(
            args.name,
            approved_by=args.approved_by,
            approved_at=audit_time(args.approved_at, "--approved-at"),
            rationale=args.rationale,
        )
        print(f"Approved '{args.name}': {item['status']} ({item['resolution']}).")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def refuse_cmd(args):
    from .approval_gate import refuse_task
    from .audit_time import audit_time
    from .dag_manager import DAGManager
    from .evidence import EVIDENCE_LEDGER_FILE
    from .orchestrator_loop import intent_node

    try:
        args.name = _item_name(args.name)
        intention = DAGManager.load(INTENTION_DAG_FILE)
        task = ((load_backlog() or {}).get("nodes") or {}).get(args.name)
        item = refuse_task(
            args.name,
            intent_node(intention, task),
            criteria=args.criterion,
            refused_by=args.refused_by,
            refused_at=audit_time(args.refused_at, "--refused-at"),
            reason=args.reason,
            intention=intention,
            ledger_path=EVIDENCE_LEDGER_FILE,
        )
        print(
            f"Refused '{args.name}': {item['resolution']}\nThe next `aio-sdlc apply` "
            "gives an agent the requirement and your reason."
        )
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def reopen_cmd(args):
    from .audit_time import audit_time
    from .reopen import reopen_requirement

    try:
        found = reopen_requirement(
            args.requirement,
            criteria=args.criterion,
            reported_by=args.reported_by,
            reported_at=audit_time(args.reported_at, "--reported-at"),
            reason=args.reason,
        )
        print(
            f"Reopened '{found['name']}' on {', '.join(args.criterion)}. The next "
            "`aio-sdlc apply` gives an agent the requirement and what you reported."
        )
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def confirm_cmd(args):
    from .audit_time import audit_time
    from .built_work import confirm_build
    from .core import AWAITING_APPROVAL

    try:
        done = confirm_build(
            args.requirement,
            confirmed_by=args.confirmed_by,
            confirmed_at=audit_time(args.confirmed_at, "--confirmed-at"),
            reason=args.reason,
        )
        print(
            f"Recorded that '{done['name']}' is implemented by {done['code']}. "
            f"{len(done['tests'])} test(s) ran and passed, and count as its evidence."
        )
        if AWAITING_APPROVAL in done["blockers"]:
            print(f"It now waits to be accepted: aio-sdlc approve \"{done['task']}\"")
        elif done["blockers"]:
            print(f"It is still on hold: {' '.join(done['blockers'])}")
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def usage_cmd(args):
    from . import usage_evidence as usage

    if args.usage_command == "enable":
        usage.enable()
        print(
            f"This project now records usage in {usage.USAGE_DIR}/: command names, "
            "outcomes and versions, and nothing from the project. It stays on this "
            "machine. Stop with `aio-sdlc usage disable`."
        )
    elif args.usage_command == "disable":
        usage.disable()
        print("Nothing more is recorded. `aio-sdlc usage purge` deletes the record.")
    elif args.usage_command == "purge":
        print("Deleted the record." if usage.purge() else "There was no record.")
    elif args.usage_command == "feedback":
        usage.add_feedback(args.verdict, source=args.source, friction=args.friction)
        print("Recorded.")
    elif args.usage_command == "report":
        report = usage.build_usage_report(args.root or ["."])
        print(
            usage.render_usage_report(report)
            if args.share
            else json.dumps(report, indent=2)
        )
    elif args.usage_command == "publish":
        print(f"Posted: {usage.publish()['url']}")


def deliver_cmd(args):
    from .audit_time import audit_time
    from .delivery import (
        MERGE,
        accepted_requirements,
        deliver,
        evidence_missing_from,
    )
    from .evidence import EVIDENCE_LEDGER_FILE
    from .traceability import build_trace

    try:
        if args.name is None:
            waiting = [
                name
                for intent_id, names in sorted(accepted_requirements().items())
                if not build_trace(".", intent_id)["delivery"]["records"]
                for name in names
            ]
            if not waiting:
                print(
                    "No accepted work is waiting for a delivery record here. "
                    "Acceptance is kept in the local backlog, so another copy of "
                    "this project may have some."
                )
            for name in waiting:
                print(name)
            return
        if not args.commit or not args.recorded_by:
            raise ValueError("deliver needs --commit and --recorded-by")
        args.name = _item_name(args.name)
        delivery, choice = deliver(
            args.name,
            commit=args.commit,
            pull_request=args.pull_request,
            release=args.release,
            recorded_by=args.recorded_by,
            recorded_at=audit_time(args.recorded_at, "--recorded-at"),
        )
        print(
            f"Recorded commit {delivery.commit[:12]} for '{args.name}'. Commit "
            f"{EVIDENCE_LEDGER_FILE} so that other copies of the project show it."
        )
        if absent := evidence_missing_from(delivery):
            print(
                f"That commit does not contain {', '.join(absent)}, which this "
                "requirement's evidence points to."
            )
        if choice != MERGE and not delivery.release:
            print(
                "A release counts as delivery here, so it is not delivered yet. "
                "Once it is released, run this again with --release."
            )
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)


def migrate_state_cmd(args):
    from .state import migrate_backlog, retire_legacy_backlog

    workspace_result = migrate_legacy_workspace(".")
    result = migrate_backlog(".")
    result["workspace"] = workspace_result
    if args.retire_legacy:
        result["legacy"] = retire_legacy_backlog(".")
    print(json.dumps(result, indent=2))


def migrate_ids_cmd(args):
    import os
    import tempfile
    import uuid
    from contextlib import ExitStack

    import yaml

    from .dag_manager import DAGManager
    from .dag_models import Edge, Metadata, Node
    from .dag_store import dag_file_lock

    targets = [
        (filepath, os.path.abspath(filepath))
        for filepath in (INTENTION_DAG_FILE, REALITY_DAG_FILE)
        if os.path.exists(filepath)
    ]
    if not targets:
        print("Migration complete.")
        return

    with ExitStack() as locks:
        guarded_targets = [
            (label, str(locks.enter_context(dag_file_lock(target))))
            for label, target in targets
        ]
        documents = []
        for label, target in guarded_targets:
            with open(target, "rb") as handle:
                original = handle.read()
            with open(target, "r", encoding="utf-8") as handle:
                data = yaml.safe_load(handle) or {}
            nodes = data.get("nodes", [])
            edges = data.get("edges", [])
            raw_ids = [str(node.get("id", "")) for node in nodes]
            duplicates = sorted(
                node_id for node_id in set(raw_ids) if raw_ids.count(node_id) > 1
            )
            if duplicates:
                raise ValueError(
                    f"{label} contains duplicate node IDs before migration: "
                    + ", ".join(duplicates)
                )
            documents.append((label, target, original, data, nodes, edges))

        id_map = {}
        migrated_documents = []
        for label, target, original, data, nodes, edges in documents:
            print(f"Migrating {label}...")

            migrated_count = 0
            for node in nodes:
                old_id = str(node.get("id", ""))
                try:
                    uuid.UUID(old_id)
                except ValueError:
                    if old_id not in id_map:
                        id_map[old_id] = str(uuid.uuid4())
                    node["id"] = id_map[old_id]
                    migrated_count += 1

            for edge in edges:
                old_source = str(edge.get("source", ""))
                old_target = str(edge.get("target", ""))
                if old_source in id_map:
                    edge["source"] = id_map[old_source]
                if old_target in id_map:
                    edge["target"] = id_map[old_target]

            migrated_ids = [str(node.get("id", "")) for node in nodes]
            duplicates = sorted(
                node_id
                for node_id in set(migrated_ids)
                if migrated_ids.count(node_id) > 1
            )
            if duplicates:
                raise ValueError(
                    f"{label} contains duplicate node IDs after migration: "
                    + ", ".join(duplicates)
                )

            descriptor, temporary = tempfile.mkstemp(
                dir=os.path.dirname(target) or ".",
                prefix=f".{os.path.basename(target)}.",
                suffix=".tmp",
            )
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    yaml.dump(data, handle, sort_keys=False, default_flow_style=False)
                    handle.flush()
                    os.fsync(handle.fileno())
                DAGManager(
                    metadata=Metadata.model_validate(data.get("metadata", {})),
                    nodes=[Node.model_validate(node) for node in nodes],
                    edges=[Edge.model_validate(edge) for edge in edges],
                ).validate()
                migrated_documents.append(
                    (label, target, temporary, migrated_count, original)
                )
            except Exception:
                if os.path.exists(temporary):
                    os.unlink(temporary)
                raise

        replaced = []
        try:
            for (
                label,
                target,
                temporary,
                migrated_count,
                original,
            ) in migrated_documents:
                os.replace(temporary, target)
                replaced.append((target, original))
                print(f"Migrated {migrated_count} node IDs in {label}.")
        except Exception as write_error:
            rollback_errors = []
            for target, original in reversed(replaced):
                descriptor, rollback = tempfile.mkstemp(
                    dir=os.path.dirname(target) or ".",
                    prefix=f".{os.path.basename(target)}.rollback.",
                    suffix=".tmp",
                )
                try:
                    with os.fdopen(descriptor, "wb") as handle:
                        handle.write(original)
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(rollback, target)
                except Exception as rollback_error:
                    rollback_errors.append(f"{target}: {rollback_error}")
                finally:
                    if os.path.exists(rollback):
                        os.unlink(rollback)
            if rollback_errors:
                raise RuntimeError(
                    "DAG ID migration failed and rollback was incomplete: "
                    + "; ".join(rollback_errors)
                ) from write_error
            raise
        finally:
            for _label, _target, temporary, _count, _original in migrated_documents:
                if os.path.exists(temporary):
                    os.unlink(temporary)
    print("Migration complete.")


# aio-sdlc-mapping-approval: {"candidate_reality_id":"2e6bd533-369f-5cd8-90cd-89b90fe9d973","identity_approval":{"approved_at":"2026-11-08T19:50:53+00:00","approved_by":"Felix","candidate_reality_id":"2e6bd533-369f-5cd8-90cd-89b90fe9d973","evidence_digest":"042d131fb9a25313f92725c7e7ed408f1a7d2b932fef4aeda491a477cf864740","intent_id":"f24b7477-032b-4f93-abcf-9b1c70627900","rationale":"Felix approved this mapping on the 2026-11-08 follow-up decision card after its evidence digest changed: cli.main is the implementation identity of 'CLI Entrypoint'. Identity only; it does not approve intent or prove acceptance.","schema_version":1,"source_path":"src/aio_agentic_sdlc/cli.py","source_sha256":"e84eb68052b0b0b7ea9dba1979c5f3b6c0d6c16066f835a5bfbaa9dda6cc6986","symbol_kind":"function","symbol_name":"main"},"intent_id":"f24b7477-032b-4f93-abcf-9b1c70627900","maintenance_approval":{"approved_at":"2026-12-31T02:42:26.526380+00:00","approved_by":"Felix","evidence_digest":"f31b8b21bb03d345b8026d0ae8dc0cd718bdabedfef0523135f5e977cf51a8bf","rationale":"main only checks the names it is given and gained the confirm command; it is still the command-line entry point. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"98c23e400b00436763aaa660e3d0fb5e59584b8d94b44297fc465aed33c74ad6"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/cli.py","source_sha256":"5c897f7e4ff607741a71e27ceda1f60e98858a8074b63d04270dd03c443883b4","symbol_kind":"function","symbol_name":"main","symbol_sha256":"94bab6ce5e5660d365a3d9a8dc716463293bb54ee3f65a417db593086ddc2738"}
# aio-sdlc-node: f24b7477-032b-4f93-abcf-9b1c70627900
def main():
    parser = argparse.ArgumentParser(description="Deterministic backlog manager.")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="Show the framework version and exit (works before init)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_init = subparsers.add_parser(
        "init", help="Initialize the local backlog and configuration"
    )
    p_init.add_argument(
        "--empty",
        action="store_true",
        help="Do not import tasks from Open-Spec or Spec-Kit files",
    )
    p_init.add_argument(
        "--hierarchy",
        choices=sorted(HIERARCHY_CHOICES),
        help="Use the simple or deep hierarchy without prompting",
    )
    p_init.add_argument(
        "--validation",
        choices=["strict", "flex"],
        help="Use this validation mode without prompting",
    )
    p_init.add_argument(
        "--delivered-when",
        choices=["merge", "release"],
        help="What counts as delivered: merge for work that is not published, "
        "release for work that is",
    )
    p_init.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Never prompt; use defaults for anything not given (simple, flex). "
        "Prompts are also skipped when stdin is not a terminal.",
    )
    p_init.add_argument(
        "--platforms",
        help="Comma-separated platforms to generate rules for (claude, cursor, copilot, antigravity, agile)",
    )

    p_setup = subparsers.add_parser(
        "setup",
        help="Set the project up and say which kits are present, missing or "
        "declined. Installs nothing and never writes to GitHub",
    )
    p_setup.add_argument(
        "--host",
        choices=sorted(HOSTS),
        required=True,
        help="The agent host in use, for its install commands",
    )
    p_setup.add_argument(
        "--plugin-root",
        help="The folder of the plugin that holds the framework's skill, to find "
        "kits bundled with it",
    )
    p_setup.add_argument(
        "--use",
        action="append",
        choices=KIT_NAMES,
        default=[],
        help="A kit the person wants; repeat for more",
    )
    p_setup.add_argument(
        "--decline",
        action="append",
        choices=KIT_NAMES,
        default=[],
        help="A kit the person doesn't want; repeat for more",
    )
    p_setup.add_argument(
        "--delivered-when",
        choices=["merge", "release"],
        help="What counts as delivered: merge for work that is not published, "
        "release for work that is",
    )

    p_add = subparsers.add_parser("add", help="Add an item")
    p_add.add_argument("name")
    p_add.add_argument("--impact", type=int, choices=range(1, 6), required=True)
    p_add.add_argument("--effort", type=int, choices=range(1, 6), required=True)
    p_add.add_argument("--category", required=True)
    p_add.add_argument(
        "--description", required=True, help="Detailed description of the task"
    )
    p_add.add_argument("--requires", help="Comma-separated dependencies")
    p_add.add_argument("--ai-driven", action="store_true")
    p_add.add_argument(
        "--status",
        default="New",
        choices=VALID_STATUSES,
        help="Initial status (default: New)",
    )
    p_add.add_argument("--blockers", help="Comma-separated blockers")

    p_update = subparsers.add_parser("update", help="Update an item")
    p_update.add_argument("name")
    p_update.add_argument("--impact", type=int, choices=range(1, 6))
    p_update.add_argument("--effort", type=int, choices=range(1, 6))
    p_update.add_argument("--category")
    p_update.add_argument("--description", help="Detailed description of the task")
    p_update.add_argument("--requires")
    p_update.add_argument("--ai-driven", action="store_true")
    p_update.add_argument("--status", choices=VALID_STATUSES)
    p_update.add_argument(
        "--blockers", help="Comma-separated blockers (replaces existing)"
    )

    p_status = subparsers.add_parser(
        "status",
        help="Show where the project stands, or set an item's status",
    )
    p_status.add_argument("name", nargs="?")
    p_status.add_argument(
        "new_status",
        nargs="?",
        choices=VALID_STATUSES,
        metavar="STATUS",
        help=f"One of: {', '.join(VALID_STATUSES)}",
    )
    p_status.add_argument(
        "--format",
        choices=["human", "json"],
        default="human",
        help="Output format of the project's status (default: human)",
    )

    subparsers.add_parser(
        "view",
        help="Print the whole project as JSON, for a user interface",
    )

    p_propose = subparsers.add_parser(
        "propose",
        help="Have an agent draft a requirement from a person's words. It waits "
        "for their approval",
    )
    p_propose.add_argument("words", help="What the person wants, as they said it")
    p_propose.add_argument(
        "--format",
        choices=["human", "json"],
        default="human",
        help="With json, the last line of the output is the result",
    )

    subparsers.add_parser(
        "revise",
        help="Have an agent rewrite the requirements that a person asked to change. "
        "They wait for a new approval",
    )

    p_ui = subparsers.add_parser(
        "ui",
        help="Show projects as a page in your browser, and record your answers",
    )
    p_ui.add_argument(
        "--project",
        action="append",
        default=[],
        help="Project folder (repeatable; default: here)",
    )
    p_ui.add_argument(
        "--read-only",
        action="append",
        default=[],
        metavar="PROJECT",
        help="Project folder that the page shows and can't change (repeatable)",
    )
    p_ui.add_argument(
        "--sample",
        metavar="FOLDER",
        help="Show a made-up project to try, and write it if the folder is empty",
    )
    p_ui.add_argument(
        "--agent",
        choices=RUNTIMES,
        help="Let the page start this agent: to draft what you ask for, and to build "
        "what you approved (default: it starts none)",
    )
    p_ui.add_argument("--port", type=int, default=8790, help="Default: 8790")
    p_ui.add_argument(
        "--person", help="The name to record your answers under (default: your login)"
    )
    p_ui.add_argument(
        "--tailnet-host",
        help="This computer's full Tailscale name, when Tailscale Serve passes "
        "the page on",
    )
    p_ui.add_argument(
        "--tailnet-user", help="The one Tailscale login that may use the page"
    )

    p_block = subparsers.add_parser("block", help="Add a blocker to an item")
    p_block.add_argument("name")
    p_block.add_argument("reason", help="Blocker description")

    p_unblock = subparsers.add_parser("unblock", help="Remove a blocker from an item")
    p_unblock.add_argument("name")
    p_unblock.add_argument("reason", help="Blocker description to remove")

    p_remove = subparsers.add_parser("remove", help="Remove an item completely")
    p_remove.add_argument("name")

    subparsers.add_parser("prioritize", help="Prioritize and sort")

    p_next = subparsers.add_parser("next", help="Get next workable item")
    p_next.add_argument(
        "--format",
        choices=["json", "human"],
        default="json",
        help="Output format (default: json)",
    )

    p_export = subparsers.add_parser("export", help="Export to Markdown")
    p_export.add_argument(
        "--out",
        default=f"{BACKLOG_FILE.removesuffix('.json')}.md",
        help="Output file",
    )

    p_plan = subparsers.add_parser(
        "plan", help="Calculate and output the DAG diff (plan)"
    )
    p_plan.add_argument(
        "--decisions",
        help="Triage decisions (default: .aio-agentic-sdlc/changes/decisions.json)",
    )

    p_apply = subparsers.add_parser(
        "apply", help="Apply the diff and run the SDLC orchestrator loop"
    )
    p_apply.add_argument(
        "--decisions",
        help=(
            "Digest-bound JSON triage decisions; only triage-authorized work "
            "is executed"
        ),
    )

    p_approve = subparsers.add_parser(
        "approve",
        help="Approve work that left the diff (Approval Gate); no name lists it",
    )
    p_approve.add_argument("name", nargs="?", help="Item awaiting approval")
    p_approve.add_argument(
        "--approved-by", type=person_name, help="The person approving"
    )
    p_approve.add_argument("--rationale", help="Why the work is accepted")
    p_approve.add_argument(
        "--approved-at", help="Timezone-aware ISO-8601 time (default: now)"
    )

    p_refuse = subparsers.add_parser(
        "refuse", help="Send finished work back because it misses a criterion"
    )
    p_refuse.add_argument("name", help="Item awaiting approval")
    p_refuse.add_argument(
        "--criterion",
        action="append",
        required=True,
        help="Acceptance criterion the work does not meet (repeatable)",
    )
    p_refuse.add_argument("--reason", required=True, help="What is wrong")
    p_refuse.add_argument(
        "--refused-by", type=person_name, required=True, help="The person refusing"
    )
    p_refuse.add_argument(
        "--refused-at", help="Timezone-aware ISO-8601 time (default: now)"
    )

    p_reopen = subparsers.add_parser(
        "reopen", help="Report a problem with a requirement that already works"
    )
    p_reopen.add_argument("requirement", help="Its name or GUID")
    p_reopen.add_argument(
        "--criterion",
        action="append",
        required=True,
        help="Acceptance criterion the problem breaks (repeatable)",
    )
    p_reopen.add_argument("--reason", required=True, help="What happens")
    p_reopen.add_argument(
        "--reported-by", type=person_name, required=True, help="The person reporting"
    )
    p_reopen.add_argument(
        "--reported-at", help="Timezone-aware ISO-8601 time (default: now)"
    )

    p_confirm = subparsers.add_parser(
        "confirm",
        help="Run a finished build's own tests and, if they pass, record them as proof",
    )
    p_confirm.add_argument("requirement", help="The requirement's GUID")
    p_confirm.add_argument(
        "--confirmed-by", type=person_name, required=True, help="The person agreeing"
    )
    p_confirm.add_argument("--reason", required=True, help="Why, in their words")
    p_confirm.add_argument(
        "--confirmed-at", help="Timezone-aware ISO-8601 time (default: now)"
    )

    p_deliver = subparsers.add_parser(
        "deliver", help="Record where accepted work went; no name lists what waits"
    )
    p_deliver.add_argument("name", nargs="?", help="Accepted item")
    p_deliver.add_argument("--commit", help="The commit that carries the work")
    p_deliver.add_argument("--pull-request", help="Its pull request, if any")
    p_deliver.add_argument("--release", help="The release it went out in, if any")
    p_deliver.add_argument("--recorded-by", type=person_name, help="Who records this")
    p_deliver.add_argument(
        "--recorded-at", help="Timezone-aware ISO-8601 time (default: now)"
    )

    p_usage = subparsers.add_parser(
        "usage", help="Record how the framework is used here (off unless enabled)"
    )
    usage_commands = p_usage.add_subparsers(dest="usage_command", required=True)
    usage_commands.add_parser("enable", help="Opt this project in")
    usage_commands.add_parser("disable", help="Stop recording and keep the record")
    usage_commands.add_parser("purge", help="Delete the record")
    p_feedback = usage_commands.add_parser(
        "feedback", help="Note whether the framework helped"
    )
    p_feedback.add_argument("--verdict", choices=VERDICTS, required=True)
    p_feedback.add_argument(
        "--source",
        choices=SOURCES,
        required=True,
        help="Whose opinion it is; use `person` only for a person's own words",
    )
    p_feedback.add_argument(
        "--friction",
        action="append",
        default=[],
        help="A short phrase without project data (up to 5)",
    )
    p_usage_report = usage_commands.add_parser("report", help="Summarize the record")
    p_usage_report.add_argument(
        "--root", action="append", help="Project folder (repeatable; default: here)"
    )
    p_usage_report.add_argument(
        "--share", action="store_true", help="Print Markdown for a person to post"
    )
    usage_commands.add_parser(
        "publish", help="Post the summary where the owner authorized it"
    )

    p_migrate_state = subparsers.add_parser(
        "migrate-state",
        help="Migrate the local execution backlog to the current schema",
    )
    p_migrate_state.add_argument(
        "--retire-legacy",
        action="store_true",
        help="Archive and remove the obsolete .agentic-backlog.json artifact",
    )

    subparsers.add_parser(
        "migrate-ids",
        help="Migrate existing DAG schemas to enforce strict GUID node IDs",
    )

    # Managing the record is not use of the framework.
    named = sys.argv[1] if len(sys.argv) > 1 else None
    known = named in subparsers.choices and named != "usage"
    try:
        with recorded(named if known else None):
            args = parser.parse_args()
            if args.command == "init":
                init_cmd(args)
            elif args.command == "setup":
                setup_cmd(args)
            elif args.command == "add":
                add_cmd(args)
            elif args.command == "update":
                update_cmd(args)
            elif args.command == "status":
                status_cmd(args)
            elif args.command == "view":
                view_cmd(args)
            elif args.command == "propose":
                propose_cmd(args)
            elif args.command == "revise":
                revise_cmd(args)
            elif args.command == "ui":
                ui_cmd(args)
            elif args.command == "block":
                block_cmd(args)
            elif args.command == "unblock":
                unblock_cmd(args)
            elif args.command == "remove":
                remove_cmd(args)
            elif args.command == "prioritize":
                prioritize_cmd(args)
            elif args.command == "next":
                next_cmd(args)
            elif args.command == "export":
                export_cmd(args)
            elif args.command == "plan":
                plan_cmd(args)
            elif args.command == "apply":
                apply_cmd(args)
            elif args.command == "approve":
                approve_cmd(args)
            elif args.command == "refuse":
                refuse_cmd(args)
            elif args.command == "reopen":
                reopen_cmd(args)
            elif args.command == "confirm":
                confirm_cmd(args)
            elif args.command == "deliver":
                deliver_cmd(args)
            elif args.command == "migrate-state":
                migrate_state_cmd(args)
            elif args.command == "migrate-ids":
                migrate_ids_cmd(args)
            elif args.command == "usage":
                usage_cmd(args)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
