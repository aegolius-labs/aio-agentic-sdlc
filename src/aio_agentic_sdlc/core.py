import heapq
import re
from pathlib import Path

import yaml

from .config import load_config
from .state import find_requires_cycle
from .state import load_backlog as _load_backlog
from .state import mutate_backlog as _mutate_backlog
from .state import save_backlog as _save_backlog
from .workspace import INTENTION_DAG_FILE, SPECS_DIR

# How a spec names the node it belongs to, in frontmatter or as a marker.
SPEC_NODE_CLAIM = re.compile(
    r"\b(?:aio-sdlc-node|node_id)[\"']?\s*:\s*[\"']?"
    r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\b"
)

VALID_STATUSES = ("New", "In Progress", "Completed", "Blocked")

# Set by the Approval Gate on work that left the diff. Only `aio-sdlc approve`
# removes it, recording who approved the completion (see approval_gate).
AWAITING_APPROVAL = (
    "Awaiting approval: this work left the diff; a person completes it with "
    "`aio-sdlc approve`."
)


class BacklogOperationError(ValueError):
    """Raised for an expected, user-correctable backlog operation failure."""


def _get_status(item):
    return item.get("status", "New")


def _get_blockers(item):
    return item.get("blockers", [])


def _refuse_gate_bypass(item, *, status=None, blockers=None):
    """Keep the Approval Gate's blocker until a person approves the work."""

    if AWAITING_APPROVAL not in _get_blockers(item):
        return
    if status == "Completed" or (
        blockers is not None and AWAITING_APPROVAL not in blockers
    ):
        raise BacklogOperationError(
            "This work is awaiting approval. Complete it with `aio-sdlc approve`, "
            "which records who approved it."
        )


def _resolve_blocked_status(item):
    """Apply the one rule tying status to blockers: blocked iff blockers remain."""
    if _get_blockers(item) and _get_status(item) != "Completed":
        item["status"] = "Blocked"
    elif _get_status(item) == "Blocked" and not _get_blockers(item):
        item["status"] = "New"


def validate_hierarchy(item_type, parent_id, data, project_path, *, config=None):
    if not item_type and not parent_id:
        return
    if config is None:
        config = load_config(project_path)
    hierarchy = config.get("hierarchy")
    if not hierarchy:
        hierarchy = {"1": ["Epic"], "2": ["Feature"], "3": ["Task", "Bug"]}

    level = None
    if item_type:
        for level_key, types in hierarchy.items():
            if item_type in types:
                level = int(level_key)
                break
        if level is None:
            raise BacklogOperationError(
                f"Invalid item_type '{item_type}'. Valid types: {hierarchy}"
            )

    if parent_id and parent_id in data.get("nodes", {}):
        parent_type = data["nodes"][parent_id].get("item_type", "Task")
        parent_level = None
        for level_key, types in hierarchy.items():
            if parent_type in types:
                parent_level = int(level_key)
                break
        if parent_level is None:
            parent_level = max([int(x) for x in hierarchy.keys()])

        validation_mode = config.get("core", {}).get("validation_mode", "flex")
        if level is not None:
            if validation_mode == "strict":
                if level != parent_level + 1:
                    raise BacklogOperationError(
                        f"Strict Mode Violation: Child '{item_type}' (Level {level}) must be exactly Parent '{parent_type}' (Level {parent_level}) + 1."
                    )
            else:
                if level <= parent_level:
                    raise BacklogOperationError(
                        f"Flex Mode Violation: Child '{item_type}' (Level {level}) must be > Parent '{parent_type}' (Level {parent_level})."
                    )


def load_backlog(project_path="."):
    return _load_backlog(project_path)


def save_backlog(data, project_path=".", *, operation="backlog.save"):
    return _save_backlog(data, project_path, operation=operation)


def get_edges(data, from_node=None, to_node=None, relation=None):
    return [
        e
        for e in data.get("edges", [])
        if (from_node is None or e["from"] == from_node)
        and (to_node is None or e["to"] == to_node)
        and (relation is None or e["relation"] == relation)
    ]


def get_requires(data, node):
    return [e["to"] for e in get_edges(data, from_node=node, relation="requires")]


def set_requires(data, node, reqs):
    data["edges"] = [
        e
        for e in data.get("edges", [])
        if not (e["from"] == node and e["relation"] == "requires")
    ]
    for r in reqs:
        data["edges"].append({"from": node, "to": r, "relation": "requires"})


def get_parent(data, node):
    edges = get_edges(data, from_node=node, relation="parent")
    return edges[0]["to"] if edges else None


def set_parent(data, node, parent_id):
    data["edges"] = [
        e
        for e in data.get("edges", [])
        if not (e["from"] == node and e["relation"] == "parent")
    ]
    if parent_id:
        data["edges"].append({"from": node, "to": parent_id, "relation": "parent"})


def ensure_dependencies(data, requires):
    warnings = []
    for req in requires:
        if req not in data.get("nodes", {}):
            warnings.append(
                f"Missing dependency '{req}' automatically created as AI-driven. Update its impact/effort soon!"
            )
            data["nodes"][req] = {
                "item_type": "Task",
                "impact": 1,
                "effort": 1,
                "category": "Nice-to-haves",
                "ai_driven": True,
                "status": "New",
                "blockers": [],
                "scores": {"base": 5, "final": 5},
            }
    return warnings


def _compute_sorted_items(nodes, edges):
    cycle = find_requires_cycle(nodes, edges)
    if cycle:
        raise BacklogOperationError(
            f"Circular dependency detected involving [{cycle[0]}]. Analyze items to clarify what genuinely depends on what."
        )

    requires_map = {n: [] for n in nodes}
    for e in edges:
        if e["relation"] == "requires" and e["from"] in requires_map:
            requires_map[e["from"]].append(e["to"])

    # Iterative post-order walk in the same order as the former recursive one,
    # so long dependency chains cannot hit the recursion limit.
    visited = set()
    order = []
    for root in nodes:
        if root in visited:
            continue
        visited.add(root)
        pending = [(root, iter(requires_map.get(root, [])))]
        while pending:
            current, deps = pending[-1]
            dep = next((d for d in deps if d in nodes and d not in visited), None)
            if dep is None:
                pending.pop()
                order.append(current)
            else:
                visited.add(dep)
                pending.append((dep, iter(requires_map.get(dep, []))))

    for name, item in nodes.items():
        if _get_status(item) == "Completed":
            if "scores" not in item:
                item["scores"] = {}
            item["scores"]["base"] = 0
        else:
            base = item.get("impact", 1) + (5 - item.get("effort", 1))
            if "scores" not in item:
                item["scores"] = {}
            item["scores"]["base"] = base

    final_scores = {}
    for node in reversed(order):
        if _get_status(nodes[node]) == "Completed":
            final_scores[node] = 0
            nodes[node]["scores"]["final"] = 0
        else:
            base = nodes[node]["scores"].get("base", 0)
            dependents = [n for n in order if node in requires_map.get(n, [])]
            boost = 0.5 * sum(final_scores.get(d, 0) for d in dependents)
            final_scores[node] = base + boost
            nodes[node]["scores"]["final"] = final_scores[node]

    def get_cat_weight(cat):
        c = (cat or "").lower()
        if "security" in c:
            return 4
        if "reliability" in c:
            return 3
        if "business" in c:
            return 2
        return 1

    # Only open work holds back what requires it. A finished item sorts last, and
    # an unknown one never comes up, so waiting for either would misplace or drop
    # the dependent.
    in_degree = {n: 0 for n in nodes}
    adj = {n: [] for n in nodes}
    for n in nodes:
        for req in requires_map[n]:
            if req in nodes and _get_status(nodes[req]) != "Completed":
                adj[req].append(n)
                in_degree[n] += 1

    pq = []
    for n in nodes:
        if in_degree[n] == 0:
            heapq.heappush(
                pq,
                (
                    -nodes[n]["scores"].get("final", 0),
                    -get_cat_weight(nodes[n].get("category", "")),
                    n,
                ),
            )

    final_ordered_keys = []
    while pq:
        _, _, n = heapq.heappop(pq)
        final_ordered_keys.append(n)
        for dep in adj[n]:
            if dep in in_degree:
                in_degree[dep] -= 1
                if in_degree[dep] == 0:
                    heapq.heappush(
                        pq,
                        (
                            -nodes[dep]["scores"].get("final", 0),
                            -get_cat_weight(nodes[dep].get("category", "")),
                            dep,
                        ),
                    )

    return final_ordered_keys


def prioritize_items(project_path="."):
    def mutate(data):
        if not data.get("nodes"):
            return False, False

        nodes = data["nodes"]
        edges = data.get("edges", [])
        final_ordered_keys = _compute_sorted_items(nodes, edges)

        new_nodes = {k: nodes[k] for k in final_ordered_keys}
        data["nodes"] = new_nodes

        for item in new_nodes.values():
            _resolve_blocked_status(item)
        return True, True

    return _mutate_backlog(
        project_path,
        operation="backlog.prioritize",
        mutator=mutate,
    )


def get_next_item(project_path=".", *, where=None):
    """Return the highest-priority workable item and an optional warning.

    Work from the diff that nobody has authorized yet is never offered. ``where``
    optionally restricts the selection further; it receives each backlog item and
    must return True for an eligible one.
    """
    import copy

    data = load_backlog(project_path)
    if not data.get("nodes"):
        return None, "Backlog is empty."

    nodes = copy.deepcopy(data["nodes"])
    edges = copy.deepcopy(data.get("edges", []))
    try:
        ordered_keys = _compute_sorted_items(nodes, edges)
    except BacklogOperationError as e:
        return None, str(e)

    top_key = ordered_keys[0] if ordered_keys else None
    target_key = None
    withheld = []
    for key in ordered_keys:
        item = nodes[key]
        if where is not None and not where(item):
            continue
        if _get_status(item) != "Completed" and not _get_blockers(item):
            if item.get("implementation_authorized") is False:
                withheld.append(key)
                continue
            target_key = key
            break
    undecided = (
        f"{len(withheld)} item(s) wait for a person to approve the requirement or "
        "decide its triage, starting with "
        f"'{withheld[0]}'. See `dag-tool triage`."
        if withheld
        else None
    )

    if target_key is None:
        if where is not None:
            return (
                None,
                "No eligible workable items remain. Items are completed, blocked, "
                "or not eligible.",
            )
        if undecided:
            return None, f"No workable items remain. {undecided}"
        return (
            None,
            "No workable items remain. All items are either completed or blocked.",
        )

    target_item = nodes[target_key]
    target_data = {
        "name": target_key,
        "item_type": target_item.get("item_type", "Task"),
        "impact": target_item.get("impact"),
        "effort": target_item.get("effort"),
        "category": target_item.get("category"),
        "description": target_item.get("description", ""),
        "status": _get_status(target_item),
        "blockers": _get_blockers(target_item),
        "requires": get_requires(data, target_key),
        "scores": target_item.get("scores", {}),
    }

    warning = undecided
    if top_key and top_key != target_key and top_key not in withheld:
        top_item = nodes[top_key]
        if _get_status(top_item) not in ["Completed", "Done"]:
            top_blockers = _get_blockers(top_item)
            warning = f"Top item '{top_key}' has the highest priority but is blocked by: {top_blockers}"

    return target_data, warning


def _check_item_values(*, impact=None, effort=None):
    for label, value in (("Impact", impact), ("Effort", effort)):
        if value is not None and value not in range(1, 6):
            raise BacklogOperationError(f"{label} must be from 1 to 5, not {value}.")


def add_item(
    name,
    impact,
    effort,
    category,
    description=None,
    requires=None,
    ai_driven=False,
    status="New",
    blockers=None,
    project_path=".",
    item_type="Task",
    parent_id=None,
):
    if not description or not str(description).strip():
        raise BacklogOperationError(
            "Description cannot be empty. Please provide a detailed description of the task."
        )

    if not name or not str(name).strip():
        raise BacklogOperationError("Name cannot be empty.")
    _check_item_values(impact=impact, effort=effort)

    config = load_config(project_path)

    def mutate(data):
        if name in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' already exists.")

        validate_hierarchy(
            item_type,
            parent_id,
            data,
            project_path,
            config=config,
        )

        requires_list = [r.strip() for r in requires.split(",")] if requires else []
        warnings = ensure_dependencies(data, requires_list)
        blockers_list = [b.strip() for b in blockers.split(",")] if blockers else []

        data["nodes"][name] = {
            "item_type": item_type,
            "impact": impact,
            "effort": effort,
            "category": category,
            "description": description or "",
            "ai_driven": ai_driven,
            "status": status,
            "blockers": blockers_list,
            "scores": {},
        }
        set_requires(data, name, requires_list)
        set_parent(data, name, parent_id)
        return warnings, True

    return _mutate_backlog(project_path, operation="backlog.add", mutator=mutate)


def _validate_hierarchy_change(data, name, item_type, parent_id, project_path, config):
    """Check a type or parent change the same way add_item checks a new item.

    The item is validated against its resulting parent, and when its type
    changes, every existing child is validated against the new type, so a
    change cannot leave the hierarchy inverted on either side.
    """

    item = data["nodes"][name]
    new_type = item_type if item_type is not None else item.get("item_type", "Task")
    new_parent = parent_id if parent_id is not None else get_parent(data, name)
    if new_parent == name:
        raise BacklogOperationError(f"Item '{name}' cannot be its own parent.")
    validate_hierarchy(new_type, new_parent or None, data, project_path, config=config)
    if item_type is None:
        return
    probe = {"nodes": {**data["nodes"], name: {**item, "item_type": new_type}}}
    for edge in get_edges(data, to_node=name, relation="parent"):
        child = data["nodes"].get(edge["from"])
        if child is None:
            continue
        validate_hierarchy(
            child.get("item_type", "Task"),
            name,
            probe,
            project_path,
            config=config,
        )


def update_item(
    name,
    impact=None,
    effort=None,
    category=None,
    description=None,
    requires=None,
    ai_driven=None,
    status=None,
    blockers=None,
    project_path=".",
    item_type=None,
    parent_id=None,
):
    if description is not None and not str(description).strip():
        raise BacklogOperationError(
            "Description cannot be empty. Please provide a detailed description of the task."
        )

    _check_item_values(impact=impact, effort=effort)

    config = load_config(project_path)

    def mutate(data):
        if name not in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' not found.")

        item = data["nodes"][name]
        warnings = []

        if item_type is not None or parent_id is not None:
            _validate_hierarchy_change(
                data, name, item_type, parent_id, project_path, config
            )

        if item_type is not None:
            item["item_type"] = item_type
        if impact is not None:
            item["impact"] = impact
        if effort is not None:
            item["effort"] = effort
        if category is not None:
            item["category"] = category
        if requires is not None:
            requires_list = [r.strip() for r in requires.split(",")] if requires else []
            warnings = ensure_dependencies(data, requires_list)
            set_requires(data, name, requires_list)
        if ai_driven is not None:
            item["ai_driven"] = ai_driven
        if blockers is not None:
            next_blockers = [b.strip() for b in blockers.split(",")] if blockers else []
        else:
            next_blockers = None
        _refuse_gate_bypass(item, status=status, blockers=next_blockers)
        if status is not None:
            item["status"] = status
        if description is not None:
            item["description"] = description
        if blockers is not None:
            blockers_list = [b.strip() for b in blockers.split(",")] if blockers else []
            item["blockers"] = blockers_list
        if parent_id is not None:
            set_parent(data, name, parent_id)
        return warnings, True

    return _mutate_backlog(project_path, operation="backlog.update", mutator=mutate)


def set_status(name, new_status, project_path="."):
    def mutate(data):
        if name not in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' not found.")
        _refuse_gate_bypass(data["nodes"][name], status=new_status)
        data["nodes"][name]["status"] = new_status
        if new_status == "Completed":
            for other_name, other in data["nodes"].items():
                if other_name != name and name in _get_blockers(other):
                    other["blockers"].remove(name)
                    _resolve_blocked_status(other)
        return None, True

    return _mutate_backlog(
        project_path,
        operation="backlog.set-status",
        mutator=mutate,
    )


def add_blocker(name, reason, project_path="."):
    if not reason or not str(reason).strip():
        raise BacklogOperationError("Say why the item is blocked.")

    def mutate(data):
        if name not in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' not found.")
        item = data["nodes"][name]
        blockers = _get_blockers(item)
        if reason not in blockers:
            blockers.append(reason)
        item["blockers"] = blockers
        if _get_status(item) != "Completed":
            item["status"] = "Blocked"
        return None, True

    return _mutate_backlog(
        project_path,
        operation="backlog.add-blocker",
        mutator=mutate,
    )


def remove_blocker(name, reason, project_path="."):
    def mutate(data):
        if name not in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' not found.")
        item = data["nodes"][name]
        blockers = _get_blockers(item)
        # The framework's own blockers read "Label: explanation". The label alone
        # names one, so that a person does not have to type the whole sentence.
        matches = [b for b in blockers if b == reason] or [
            b for b in blockers if b.split(":", 1)[0] == reason
        ]
        if AWAITING_APPROVAL in (reason, *matches):
            _refuse_gate_bypass(item, blockers=[])
        if not matches:
            current = "; ".join(blockers) or "none"
            raise BacklogOperationError(
                f"'{name}' has no blocker '{reason}'. Its blockers: {current}"
            )
        for match in matches:
            blockers.remove(match)
        item["blockers"] = blockers
        _resolve_blocked_status(item)
        return None, True

    return _mutate_backlog(
        project_path,
        operation="backlog.remove-blocker",
        mutator=mutate,
    )


def remove_item(name, project_path="."):
    def mutate(data):
        if name not in data.get("nodes", {}):
            raise BacklogOperationError(f"Item '{name}' not found.")

        data["edges"] = [
            edge
            for edge in data.get("edges", [])
            if edge["from"] != name and edge["to"] != name
        ]
        del data["nodes"][name]

        for item in data["nodes"].values():
            if "blockers" in item and name in item["blockers"]:
                item["blockers"].remove(name)
        return None, True

    return _mutate_backlog(project_path, operation="backlog.remove", mutator=mutate)


# aio-sdlc-mapping-approval: {"candidate_reality_id":"4332ee05-cded-51dc-b884-7249af9d97cd","identity_approval":{"approved_at":"2026-08-13T19:29:14.286017-04:00","approved_by":"Felix","candidate_reality_id":"4332ee05-cded-51dc-b884-7249af9d97cd","evidence_digest":"785fb78003c07acecef12413f387caffdf6eb17b2676b55ee734a51006195c08","intent_id":"685b1d12-3eed-48f6-9fa8-b8ec88a5587f","rationale":"Approved the TraceabilityValidator source identity; responsibility and validate API match, without claiming behavioral verification.","schema_version":1,"source_path":"src/aio_agentic_sdlc/core.py","source_sha256":"89b340f7032a84e0c9e7f032814ee15441ed06d4e4409e8d3d790ed6585faa2d","symbol_kind":"class","symbol_name":"TraceabilityValidator"},"intent_id":"685b1d12-3eed-48f6-9fa8-b8ec88a5587f","maintenance_approval":{"approved_at":"2026-12-22T06:16:56+00:00","approved_by":"Felix","evidence_digest":"241026126bc9495a2522033c1d4eaad8744afe35820df3ef3f635b0400dbebcb","rationale":"The class still validates node links; it now reads source, agents and nested specs and leaves the diff to reconciliation. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"6fb5e3013ac5848cb6c4ce2f82c8b13dcade5ed65f7ec438e3d97bafb8f79517"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/core.py","source_sha256":"63460745376683057275e5f88e6563d2208ef8d8c8208990745c4d0f57a0c07c","symbol_kind":"class","symbol_name":"TraceabilityValidator","symbol_sha256":"6b9fbd17b096c076b9a8b9b1e3dea6054c3406d21b8a17b8888b55fa7e1befe8"}
# aio-sdlc-node: 685b1d12-3eed-48f6-9fa8-b8ec88a5587f
class TraceabilityValidator:
    """Check that every place naming an Intention node names one that exists.

    A node with no implementation, or code no node asks for, is not a problem
    here: that is the diff, which reconciliation reports.
    """

    def __init__(self, project_path="."):
        self.root = Path(project_path)

    def validate(self) -> tuple[list[str], list[str]]:
        """Return the problems, and notes that need no action by themselves."""

        from .guid_extractor import scan_project

        scan = scan_project(self.root)
        problems = [
            f"{item['path']}:{item['line']} has a malformed node marker: "
            f"{item['text']}"
            for item in scan["malformed"]
        ]
        problems += [
            f"Node {guid} is claimed more than once: {', '.join(places)}"
            for guid, places in scan["duplicates"].items()
        ]
        problems += [
            f"{item['path']}:{item['line']} names node {item['guid']}, which the "
            "Intention DAG does not define"
            for item in scan["unknown"]
        ]

        notes = []
        known = self._intention_ids()
        specs = self.root / SPECS_DIR
        for path in sorted(specs.rglob("*.md")) if specs.is_dir() else []:
            if path.is_symlink():
                continue
            name = path.relative_to(self.root).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            claimed = set(SPEC_NODE_CLAIM.findall(text))
            problems += [
                f"{name} names node {guid}, which the Intention DAG does not define"
                for guid in sorted(claimed - known)
            ]
            if not claimed and not any(guid in text for guid in known):
                notes.append(f"{name} does not name an Intention node")
        return problems, notes

    def _intention_ids(self) -> set[str]:
        path = self.root / INTENTION_DAG_FILE
        if not path.is_file():
            return set()
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return {
            str(node["id"]).lower()
            for node in data.get("nodes") or []
            if isinstance(node, dict) and "id" in node
        }
