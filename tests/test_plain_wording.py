"""Plain wording beside the technical text of a requirement."""

import json

import pytest

from aio_agentic_sdlc import project_view
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, WORDING_FILE
from tests.accepted_project import run
from tests.test_project_view import build_recipe_project


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "recipe-box"
    root.mkdir()
    monkeypatch.chdir(root)
    build_recipe_project(root)
    return root


def _view(name):
    view = project_view.project_view(".")
    return next(r for r in view["requirements"] if r["name"] == name)


def _missing(project, *args):
    return json.loads(run(project, "wording", "missing", *args, module="dag_cli"))


def _set(project, form, expect=0):
    (project / "form.json").write_text(json.dumps(form), encoding="utf-8")
    command = ("wording", "set", "--file", "form.json")
    return run(project, *command, module="dag_cli", expect=expect)


def test_a_filled_in_form_is_shown_beside_the_original(project):
    asked = _view("Double a recipe")
    form = _missing(project, "--intent-id", asked["id"])
    originals = [
        asked["name"],
        asked["description"],
        asked["questions"][0],
        asked["checks"][0]["statement"],
    ]
    assert form == {asked["id"]: dict.fromkeys(originals, "")}

    form[asked["id"]] = {text: f"Plain {i}" for i, text in enumerate(originals)}
    _set(project, form)

    shown = _view("Double a recipe")
    assert shown["plain"] == {
        "title": "Plain 0",
        "summary": "Plain 1",
        "note": None,
        "questions": ["Plain 2"],
    }
    assert shown["checks"][0]["plain"] == "Plain 3"
    assert _missing(project, "--intent-id", asked["id"]) == {}
    for field in ("name", "description", "questions", "revision", "state", "actions"):
        assert shown[field] == asked[field]


def test_a_reason_is_worded_and_a_rejected_requirement_only_on_request(project):
    aside, rejected = _view("Backups"), _view("Recipe chat")
    form = _missing(project)
    assert aside["note"] in form[aside["id"]]
    assert rejected["id"] not in form
    asked = _missing(project, "--intent-id", rejected["id"])
    assert rejected["note"] in asked[rejected["id"]]

    _set(project, {aside["id"]: {aside["note"]: "It is a folder."}})
    assert _view("Backups")["plain"]["note"] == "It is a folder."


def test_wording_is_gone_when_its_text_changes(project):
    plan = _view("Plan a week")
    texts = {plan["name"]: "Week planner", plan["description"]: "Dinners for a week."}
    _set(project, {plan["id"]: texts})
    dag = project / INTENTION_DAG_FILE
    old = "Plan a week, as the person asked."
    text = dag.read_text(encoding="utf-8")
    assert old in text
    dag.write_text(text.replace(old, "Plan a month."), encoding="utf-8")

    changed = _view("Plan a week")
    assert changed["plain"]["title"] == "Week planner"
    assert changed["plain"]["summary"] is None
    assert "Plan a month." in _missing(project)[plan["id"]]

    _set(project, {plan["id"]: {"Plan a month.": "Dinners for a month."}})
    assert old not in (project / WORDING_FILE).read_text(encoding="utf-8")


def test_a_form_with_a_problem_stores_nothing(project):
    plan = _view("Plan a week")
    good = {plan["name"]: "Week planner"}
    guid = plan["id"]
    before = (project / WORDING_FILE).read_bytes()
    for texts, complaint in (
        ({"Some other text": "Hello"}, "Copy it word for word"),
        ({plan["name"]: "x" * 61}, "At most 60 fit"),
        ({plan["description"]: "One\ntwo"}, "must be one line"),
    ):
        assert complaint in _set(project, {guid: good | texts}, expect=1)
    unknown = "99999999-0000-4000-8000-000000000000"
    assert "no requirement" in _set(project, {unknown: {"a": "b"}}, expect=1)
    assert "Expected each" in _set(project, [], expect=1)
    assert (project / WORDING_FILE).read_bytes() == before


def test_a_broken_file_never_hides_a_requirement(project):
    (project / WORDING_FILE).write_text("{", encoding="utf-8")

    view = project_view.project_view(".")

    assert len(view["requirements"]) == 11
    assert view["requirements"][0]["plain"]["title"] is None
    assert any(WORDING_FILE in notice for notice in view["notices"])
    plan = _view("Plan a week")
    _set(project, {plan["id"]: {plan["name"]: "Week planner"}}, expect=1)
    assert (project / WORDING_FILE).read_text(encoding="utf-8") == "{"
