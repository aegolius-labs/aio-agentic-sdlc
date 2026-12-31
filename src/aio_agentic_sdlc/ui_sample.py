"""A small made-up project to try the user interface on.

`python -m aio_agentic_sdlc.ui_sample` writes it into the current, empty folder.
Its requirements wait for a person in every way the interface can show, and its
commands are the real ones, so an answer does what it would do in a real project.
No agent takes part in writing it.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from aio_agentic_sdlc import core, orchestrator_loop
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node
from aio_agentic_sdlc.drift_triage import DriftTriageEngine
from aio_agentic_sdlc.evidence import EvidenceEvaluator, load_evidence_ledger
from aio_agentic_sdlc.outside_findings import ask_about_outside_findings
from aio_agentic_sdlc.qa_findings import findings_digest
from aio_agentic_sdlc.variance import hold_for_variance
from aio_agentic_sdlc.workspace import (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    WORKSPACE_DIR,
)

SYSTEM = "Recipe box"
MARKER = "ui-sample.json"
PERSON = "Sample person"
_LEDGER = f"{WORKSPACE_DIR}/evidence.json"
_TESTS = "tests/test_recipes.py"

# key: name, approval, what the person said, description, checks
_WANTS = {
    "double": (
        "Double a recipe",
        "review_required",
        "Adjust it when more people come",
        "Changes every amount in a recipe to fit the number of guests.",
        ["You can pick the number of guests", "Every amount changes to match"],
    ),
    "week": (
        "Plan a week",
        "review_required",
        "Plan a week of dinners",
        "Lets you put a recipe on each day of the week.",
        [
            "You can put any recipe on any day",
            "You can move a dinner to another day",
        ],
    ),
    "print": (
        "Print a recipe",
        "approved",
        "I want it on paper",
        "Prints a recipe on one page.",
        ["A recipe fits on one page"],
    ),
    "timers": (
        "Timers",
        "approved",
        "Start a timer from any step",
        "Starts a kitchen timer from a step of a recipe.",
        ["You can start a timer from any step"],
    ),
    "offline": (
        "Offline mode",
        "approved",
        "It should work without a network",
        "Opens recipes without a connection.",
        ["Saved recipes open without a connection"],
    ),
    "find": (
        "Search by ingredient",
        "approved",
        "What can I cook with this?",
        "Finds the recipes that use what you have.",
        ["You can type what is in your fridge", "Recipes that use it come first"],
    ),
    "share": (
        "Share a recipe",
        "approved",
        "Send one to a friend",
        "Sends a recipe to someone else.",
        ["Your friend can open it without an account"],
    ),
    "save": (
        "Save a recipe",
        "approved",
        "Keep my recipes",
        "Keeps a recipe so that you can open it later.",
        ["A recipe keeps its name and steps"],
    ),
    "favorites": (
        "Favorites",
        "approved",
        "Keep the good ones close",
        "Marks the recipes you like most.",
        ["You can mark a recipe and find it again"],
    ),
    "list": (
        "Shopping list",
        "approved",
        "Tell me what to buy",
        "Collects what the recipes need.",
        ["The same item is only listed once"],
    ),
    "backup": (
        "Backups",
        "approved",
        "Never lose one",
        "Copies the recipes every night.",
        ["A copy is made every night"],
    ),
    "chat": (
        "Recipe chat",
        "rejected",
        "Let me talk about it with friends",
        "Talks about a recipe with friends.",
        ["You can talk about a recipe"],
    ),
}
_QUESTION = "A recipe says “a pinch of salt”. What happens when you double it?"
_BUILT = {
    "save": "def save(self, box, name, steps):\n        box[name] = list(steps)",
    "favorites": "def mark(self, favorites, name):\n        favorites.add(name)",
    "list": "def items(self, recipes):\n        return sorted({i for r in recipes for i in r})",
    "find": (
        "def search(self, recipes, have):\n"
        "        return sorted(recipes, key=lambda n: -len(have & recipes[n]))"
    ),
}


_TEST_CODE = '''"""Tests of the sample recipe box."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

import recipes  # noqa: E402


class RecipesTest(unittest.TestCase):
    def test_save(self):
        box = {}
        recipes.SaveARecipe().save(box, "Soup", ["Chop", "Boil"])
        self.assertEqual(box, {"Soup": ["Chop", "Boil"]})

    def test_favorites(self):
        favorites = set()
        recipes.Favorites().mark(favorites, "Soup")
        self.assertIn("Soup", favorites)

    def test_list(self):
        found = recipes.ShoppingList().items([["egg", "milk"], ["egg"]])
        self.assertEqual(found, ["egg", "milk"])

    def test_find(self):
        known = {"Omelette": {"egg"}, "Toast": {"bread"}}
        found = recipes.SearchByIngredient().search(known, {"bread"})
        self.assertEqual(found[0], "Toast")


if __name__ == "__main__":
    unittest.main()
'''
_README = """# Recipe box

A made-up project to try `aio-sdlc ui` on.

- The code is in `src/recipes.py`: plain Python, standard library only, one class for
  each capability, named after it.
- The tests are in `tests/test_recipes.py`. `python -m unittest discover -s tests` runs
  them.
"""


def _node(number: int, key: str, now: str) -> Node:
    name, approval, said, description, checks = _WANTS[key]
    decided = approval != "review_required"
    reason = "Not needed now." if approval == "rejected" else "Agreed."
    return Node.model_validate(
        {
            "id": str(UUID(int=(number << 96) | (4 << 76) | (8 << 60))),
            "type": "component",
            "name": name,
            "description": description,
            "intent": {
                "provenance": [
                    {
                        "source_type": "human_statement",
                        "reference": "sample",
                        "statement": said,
                    }
                ],
                "ambiguities": [{"question": _QUESTION}] if key == "double" else [],
                "confidence": 0.8,
                "acceptance_criteria": [
                    {
                        "id": f"AC{place}",
                        "statement": statement,
                        "required_evidence": [f"test:{key}-{place}"],
                    }
                    for place, statement in enumerate(checks, start=1)
                ],
                "revision_history": [
                    {
                        "revision": 1,
                        "recorded_at": now,
                        "actor": "sample",
                        "generator_version": "1",
                        "summary": "Written for the sample.",
                    }
                ],
                "responsible_agent": "sample",
                "generator_version": "1",
                "approval": {
                    "state": approval,
                    "approved_by": PERSON if decided else None,
                    "approved_at": now if decided else None,
                    "rationale": reason if decided else None,
                },
            },
        }
    )


def _write_evidence(nodes: dict[str, Node], keys: list[str], now: str) -> None:
    records = [
        {
            "intent_id": nodes[key].id,
            "criterion_id": check.id,
            "reference": check.required_evidence[0],
            "level": "behaviorally_verified",
            "locator": f"{_TESTS}::test_{key}",
            "summary": "Written for the sample.",
            "recorded_by": "sample",
            "recorded_at": now,
        }
        for key in keys
        for check in nodes[key].intent.acceptance_criteria
    ]
    Path(_LEDGER).write_text(
        json.dumps({"schema_version": 1, "records": records}), encoding="utf-8"
    )


def _decide(nodes: dict[str, Node], now: str) -> None:
    """Record the decisions a person would have made before today."""

    classes = {
        nodes[key].id: "missing_implementation"
        for key in ("share", "timers", "offline")
    }
    classes[nodes["backup"].id] = "framework_tooling_drift"
    reasons = {
        nodes[
            "backup"
        ].id: "Backups run outside the product, so the code can't show them."
    }
    engine = DriftTriageEngine(
        DAGManager.load(INTENTION_DAG_FILE),
        DAGManager.load(REALITY_DAG_FILE),
        evidence=EvidenceEvaluator(load_evidence_ledger(_LEDGER), project_root="."),
    )
    decisions = []
    for item in engine.analyze(max_items=100)["items"]:
        intent_id = item["audit"].get("canonical_intent_id")
        if intent_id in classes:
            decisions.append(
                {
                    "subject_key": item["audit"]["subject_key"],
                    "classification": classes[intent_id],
                    "rationale": reasons.get(intent_id, "It isn't in the code yet."),
                    "evidence": ["src/"],
                    "decided_by": PERSON,
                    "decided_at": now,
                    "subject_digest": item["audit"]["subject_digest"],
                }
            )
    Path(f"{WORKSPACE_DIR}/changes/decisions.json").write_text(
        json.dumps({"schema_version": 2, "decisions": decisions}), encoding="utf-8"
    )


def _findings(now: str) -> dict[str, Any]:
    """Return a problem that no requirement covers, as testing would export it."""

    document = {
        "contract": "aqk-findings",
        "contract_version": 1,
        "exported_at": now,
        "source": {"tool": "sample", "version": "1"},
        "findings": [
            {
                "session_id": "sample",
                "finding_id": "empty-name",
                "source": "agentic-qa-kit:session=sample;finding=empty-name",
                "intent_guid": None,
                "status": "confirmed",
                "session": {
                    "mode": "functional",
                    "integrity": "unchained",
                    "target": {"revision": "sample", "dirty": False},
                },
                "title": "The app closes on an empty name",
                "quality_attribute": "reliability",
                "severity": "high",
                "confidence": "high",
                "summary": "Saving a recipe without a name closes the app.",
                "expected": "The app asks for a name.",
                "actual": "The app closes and the recipe is lost.",
                "oracle": "The app is still open after saving.",
                "reproduction": {
                    "preconditions": [],
                    "steps": ["Write a recipe without a name", "Save it"],
                    "reproducibility": "always",
                    "attempts": 1,
                },
                "attempt_ids": ["sample"],
                "evidence": [{"kind": "observation", "location": "sample"}],
                "limitations": ["Made up for the sample"],
                "acceptance_criteria": ["A recipe without a name isn't lost"],
                "suspected_root_cause": "unknown",
            }
        ],
    }
    return {**document, "digest": findings_digest(document)}


def _commit() -> None:
    """Keep the sample in Git, where there is one: a build is compared with it."""

    who = ("-c", "user.name=Sample", "-c", "user.email=sample@example.invalid")
    try:
        for arguments in (
            ("init", "-q"),
            ("add", "-A"),
            (*who, "commit", "-qm", "Write the sample", "--no-gpg-sign"),
        ):
            subprocess.run(["git", *arguments], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pass


def write_sample() -> None:
    """Write the sample into the current folder, which must be empty."""

    if any(Path(".").iterdir()):
        raise ValueError("the sample needs an empty folder")
    # First, so that a sample that was cut short can still be replaced.
    Path(MARKER).write_text('{"sample": true}\n', encoding="utf-8")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    def run(module: str, *arguments: str) -> None:
        command = [sys.executable, "-m", f"aio_agentic_sdlc.{module}", *arguments]
        subprocess.run(
            command, check=True, stdin=subprocess.DEVNULL, capture_output=True
        )

    run("cli", "init", "--empty", "--yes")
    # A finished build is proven by its tests, and pytest may not be installed.
    settings = Path(f"{WORKSPACE_DIR}/config.json")
    config = json.loads(settings.read_text(encoding="utf-8"))
    config["test_command"] = [sys.executable, "{file}"]
    settings.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    nodes = {key: _node(n, key, now) for n, key in enumerate(_WANTS, start=1)}
    DAGManager(Metadata(name=SYSTEM, version="1"), list(nodes.values()), []).save(
        INTENTION_DAG_FILE
    )
    code = ['"""The sample recipe box."""\n']
    for key, body in _BUILT.items():
        name = _WANTS[key][0].title().replace(" ", "")
        code.append(
            f"# aio-sdlc-node: {nodes[key].id}\nclass {name}:\n"
            f'    """{_WANTS[key][3]}"""\n\n    {body}\n'
        )
    # It has a matching name and no link, so a person says whether it is the one.
    code.append(
        'class PrintARecipe:\n    """Lays a recipe out for one page."""\n\n'
        '    def page(self, name, steps):\n        return "\\n".join([name, *steps])\n'
    )
    Path("src").mkdir()
    Path("src/recipes.py").write_text("\n\n".join(code), encoding="utf-8")
    Path("tests").mkdir()
    Path(_TESTS).write_text(_TEST_CODE, encoding="utf-8")
    Path("README.md").write_text(_README, encoding="utf-8")
    Path(".gitignore").write_text("__pycache__/\n.qa-sandbox/\n", encoding="utf-8")
    run(
        "dag_cli",
        *("generate-reality", "--dir", "."),
        *("--system", SYSTEM, "--output", REALITY_DAG_FILE),
    )
    working = ["save", "favorites", "list"]
    _write_evidence(nodes, working, now)
    _decide(nodes, now)
    orchestrator_loop.ingest_diff()
    # With its evidence, this one leaves the diff and waits to be accepted.
    _write_evidence(nodes, [*working, "find"], now)
    orchestrator_loop.ingest_diff()

    def task(key: str) -> str:
        tasks = core.load_backlog()["nodes"]
        return next(name for name in tasks if f"'{nodes[key].name}'" in name)

    core.add_blocker(task("timers"), "Waiting for the sound files.")
    hold_for_variance(
        task("offline"),
        "Shared recipes come from the network, so they can't open without it.",
        nodes["offline"],
    )
    ask_about_outside_findings(".", _findings(now))
    _commit()


if __name__ == "__main__":
    write_sample()
