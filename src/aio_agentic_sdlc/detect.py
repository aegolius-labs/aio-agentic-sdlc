"""Import tasks a person already listed in another spec format."""

import os
import re


def seed_from_openspec(cwd="."):
    """Parse tasks.md from Open-Spec into backlog items."""
    items = {}
    tasks_file = os.path.join(cwd, "tasks.md")
    if os.path.exists(tasks_file):
        with open(tasks_file, "r", encoding="utf-8") as f:
            for line in f:
                match = re.match(r"^\s*-\s*\[([ xX])\]\s+(.+)$", line)
                if match:
                    status_char = match.group(1).lower()
                    name = match.group(2).strip()
                    items[name] = {
                        "impact": 3,
                        "effort": 3,
                        "category": "Open-Spec Task",
                        "requires": [],
                        "ai_driven": False,
                        "status": "Completed" if status_char == "x" else "New",
                        "blockers": [],
                        "scores": {},
                    }
    return items


def seed_from_speckit(cwd="."):
    """Parse Spec-Kit Markdown into backlog items."""
    items = {}
    specs_dir = os.path.join(cwd, "specs")
    if os.path.exists(specs_dir) and os.path.isdir(specs_dir):
        for fname in os.listdir(specs_dir):
            if fname.endswith(".md"):
                fpath = os.path.join(specs_dir, fname)
                with open(fpath, "r", encoding="utf-8") as f:
                    for line in f:
                        match = re.match(r"^\s*-\s*\[([ xX])\]\s+(.+)$", line)
                        if match:
                            status_char = match.group(1).lower()
                            name = match.group(2).strip()
                            items[name] = {
                                "impact": 3,
                                "effort": 3,
                                "category": f"Spec-Kit Task ({fname})",
                                "requires": [],
                                "ai_driven": False,
                                "status": "Completed" if status_char == "x" else "New",
                                "blockers": [],
                                "scores": {},
                            }
    return items


def import_existing_tasks(cwd="."):
    """Return the tasks listed in Open-Spec or Spec-Kit files, if any.

    Nothing else seeds a backlog: work comes from the diff between intent and
    Reality, never from a guess about what a project should have.
    """
    return {**seed_from_openspec(cwd), **seed_from_speckit(cwd)}
