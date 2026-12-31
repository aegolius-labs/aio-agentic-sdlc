"""Built Code Check: one yes is enough only when nothing looks like the requirement."""

import json
from pathlib import Path

import pytest

from aio_agentic_sdlc.built_code import built_code_check
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node
from tests.accepted_project import run
from tests.seen import seen

INTENTION = Path(".aio-agentic-sdlc/intention-dag.yaml")
DECISIONS = Path(".aio-agentic-sdlc/changes/decisions.json")
WANTED = "00000001-0000-4000-8000-000000000000"
AT = "2026-12-30T12:00:00Z"


def _dag(*nodes):
    return DAGManager(Metadata(name="x", version="1"), list(nodes), [])


def _requirement(name="Print a recipe", kind="component"):
    return Node.model_validate(
        {
            "id": WANTED,
            "type": kind,
            "name": name,
            "description": "As the person asked.",
            "intent": {
                "provenance": [
                    {
                        "source_type": "human_statement",
                        "reference": "chat",
                        "statement": "I want it on paper",
                    }
                ],
                "confidence": 0.8,
                "acceptance_criteria": [
                    {
                        "id": "AC1",
                        "statement": "It prints.",
                        "required_evidence": ["test:prints"],
                    }
                ],
                "revision_history": [
                    {
                        "revision": 1,
                        "recorded_at": AT,
                        "actor": "sdlc_intake",
                        "generator_version": "1",
                        "summary": "Drafted.",
                    }
                ],
                "responsible_agent": "sdlc_intake",
                "generator_version": "1",
                "approval": {"state": "review_required"},
            },
        }
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "recipes"
    (root / "src").mkdir(parents=True)
    monkeypatch.chdir(root)
    run(root, "setup", "--host", "claude-code", "--delivered-when", "merge")
    _dag(_requirement()).save(str(INTENTION))
    return root


def _approve(root, *extra, expect=0):
    return run(
        root,
        *("intent", "decide", "--file", str(INTENTION), "--node-id", WANTED),
        *("--state", "approved", "--decided-by", "Sam", "--decided-at", AT),
        *("--rationale", "Yes, build it.", "--expected-revision", "1", *extra),
        *seen(root / INTENTION, WANTED),
        module="dag_cli",
        expect=expect,
    )


def _view(root):
    return json.loads(run(root, "view"))["requirements"][0]


def _find(root):
    return run(root, "intent", "find-code", "--node-id", WANTED, module="dag_cli")


def test_one_yes_approves_and_confirms_that_nothing_is_built(project):
    before = {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}
    assert "Nothing in the code looks like" in _find(project)
    assert {p: p.read_bytes() for p in project.rglob("*") if p.is_file()} == before

    assert "It can be built now" in _approve(project, "--not-built")

    assert _view(project)["state"] == "queued"
    approval = DAGManager.load(str(INTENTION)).get_node(WANTED).intent.approval
    (decision,) = json.loads(DECISIONS.read_text(encoding="utf-8"))["decisions"]
    assert decision["classification"] == "missing_implementation"
    assert decision["decided_by"] == approval.approved_by == "Sam"
    assert approval.approved_at.isoformat() == "2026-12-30T12:00:00+00:00"
    assert decision["decided_at"] == AT
    assert approval.rationale == "Yes, build it."
    assert "One yes by Sam approved revision 1" in decision["rationale"]


def test_code_written_after_the_last_comparison_is_seen(project):
    (project / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
    run(
        project,
        *("generate-reality", "--dir", ".", "--system", "recipes"),
        *("--output", ".aio-agentic-sdlc/reality-dag.yaml"),
        module="dag_cli",
    )
    assert _view(project)["actions"][0]["id"] == "approve_and_queue"
    (project / "src" / "app.py").write_text(
        "class RecipePrinter:\n    pass\n", encoding="utf-8"
    )

    said = _approve(project, "--not-built")

    assert "may already do it: RecipePrinter" in said and "Ask Sam" in said
    assert not DECISIONS.exists()
    found = _view(project)
    assert (found["state"], found["approval"]["state"]) == ("to_decide", "approved")
    assert "RecipePrinter" in found["note"]


def test_code_that_cannot_be_read_leaves_the_question_open(project):
    (project / "src" / "print.go").write_text("package main\n", encoding="utf-8")

    assert "Go isn't read yet" in _approve(project, "--not-built")
    assert not DECISIONS.exists()


def test_approving_alone_still_asks_the_second_question(project):
    _approve(project)
    assert not DECISIONS.exists()
    run(
        project,
        *("generate-reality", "--dir", ".", "--system", "recipes"),
        *("--output", ".aio-agentic-sdlc/reality-dag.yaml"),
        module="dag_cli",
    )
    assert _view(project)["state"] == "to_decide"


def test_a_stale_revision_or_a_rejection_records_nothing(project):
    _approve(project, "--expected-revision", "3", "--not-built", expect=1)
    _approve(project, "--state", "rejected", "--not-built", expect=2)
    node = DAGManager.load(str(INTENTION)).get_node(WANTED)
    assert node.intent.approval.state.value == "review_required"
    assert not DECISIONS.exists()


def test_a_damaged_decision_file_keeps_the_approval_and_says_so(project):
    DECISIONS.parent.mkdir(exist_ok=True)
    DECISIONS.write_text("{", encoding="utf-8")

    assert "could not be recorded" in _approve(project, "--not-built")

    assert DECISIONS.read_text(encoding="utf-8") == "{"
    node = DAGManager.load(str(INTENTION)).get_node(WANTED)
    assert node.intent.approval.state.value == "approved"


@pytest.mark.parametrize(
    ("name", "code", "looks_alike"),
    [
        ("Print a recipe", "RecipePrinter", True),
        ("Print a recipe", "app.recipes.print_all", True),
        ("PDF export", "exportPDF", True),
        ("Timers", "start_timer", True),
        ("Print a recipe", "RecipeStore", False),
        ("Print a recipe", "sprint_recipe", False),
        ("Dark mode", "DataModel", False),
        ("Suche öffnen", "SucheÖffnen", True),
    ],
)
def test_the_words_of_the_name_are_enough(name, code, looks_alike):
    wanted = _requirement(name)
    other = "00000002-0000-4000-8000-000000000000"
    reality = _dag(Node(id=other, type="module", name=code, description=""))

    assert built_code_check(wanted, _dag(wanted), reality).absent is not looks_alike


def test_what_the_code_reader_cannot_show_is_never_called_missing():
    wanted = _requirement("Recipe database", "container")
    found = built_code_check(wanted, _dag(wanted), _dag())
    assert not found.absent and "container" in found.unknown
