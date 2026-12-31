"""`aio-sdlc view`: the project as data for a user interface.

`tests/fixtures/project-view/view.json` is the example a user interface is built
against. It holds one requirement in each state. After a deliberate change to the
contract, write it again with `python -m tests.test_project_view`, and format
it with Prettier.
"""

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

from aio_agentic_sdlc import agent_runtime, cli, core, orchestrator_loop, project_view
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, Metadata, Node
from aio_agentic_sdlc.drift_triage import DriftTriageEngine
from aio_agentic_sdlc.evidence import EvidenceEvaluator, load_evidence_ledger
from aio_agentic_sdlc.intent_ir import IntentIR
from aio_agentic_sdlc.intent_store import update_intent_file
from aio_agentic_sdlc.qa_findings import findings_digest
from aio_agentic_sdlc.variance import VARIANCE_BLOCKER, hold_for_variance
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE
from tests.accepted_project import run

FIXTURE = Path(__file__).parent / "fixtures" / "project-view" / "view.json"
FINDINGS = Path(__file__).parent / "fixtures" / "seam-b" / "findings.json"
WORKSPACE = Path(".aio-agentic-sdlc")
AT = "2026-12-30T12:00:00Z"
CHANGES_EACH_TIME = ("generated_at", "code_read_at", "generator", "digest")

# (name, approval, what the person said, the check, the state to reach)
WANTS = [
    (
        "Double a recipe",
        "review_required",
        "Adjust it when more people come",
        "question",
    ),
    ("Plan a week", "review_required", "Plan a week of dinners", "to_approve"),
    ("Print a recipe", "approved", "I want it on paper", "to_decide"),
    ("Share a recipe", "approved", "Send one to a friend", "queued"),
    ("Import from a photo", "approved", "Read my grandmother's cards", "building"),
    ("Timers", "approved", "Start a timer from any step", "on_hold"),
    ("Offline mode", "approved", "It should work without a network", "variance"),
    ("Search by ingredient", "approved", "What can I cook with this?", "to_accept"),
    ("Save a recipe", "approved", "Keep my recipes", "working"),
    ("Backups", "approved", "Never lose one", "set_aside"),
    ("Recipe chat", "rejected", "Let me talk to it", "rejected"),
    ("Shopping list", "review_required", "Tell me what to buy", "revising"),
]
STATE = {"variance": "on_hold"}


def _id(number):
    return f"{number:08d}-0000-4000-8000-000000000000"


def _node(number, name, approval, said, state):
    decided = approval != "review_required"
    question = "A recipe says a pinch of salt. What happens when you double it?"
    return Node.model_validate(
        {
            "id": _id(number),
            "type": "component",
            "name": name,
            "description": f"{name}, as the person asked.",
            "intent": {
                "provenance": [
                    {
                        "source_type": "human_statement",
                        "reference": "chat",
                        "statement": said,
                    }
                ],
                "ambiguities": [{"question": question}] if state == "question" else [],
                "confidence": 0.8,
                "acceptance_criteria": [
                    {
                        "id": f"AC{number}",
                        "statement": f"{name} works from start to finish.",
                        "required_evidence": [f"test:check-{number}"],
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
                "approval": {
                    "state": approval,
                    "approved_by": "Sam" if decided else None,
                    "approved_at": AT if decided else None,
                    "rationale": "Agreed." if decided else None,
                },
            },
        }
    )


def _write_evidence(numbers):
    records = [
        {
            "intent_id": _id(number),
            "criterion_id": f"AC{number}",
            "reference": f"test:check-{number}",
            "level": "behaviorally_verified",
            "locator": "tests/test_recipes.py::test_it",
            "summary": "It works.",
            "recorded_by": "sdlc_qa",
            "recorded_at": AT,
        }
        for number in numbers
    ]
    ledger = {"schema_version": 1, "records": records}
    (WORKSPACE / "evidence.json").write_text(json.dumps(ledger), encoding="utf-8")


def _decide(intention, reality, classes):
    items = DriftTriageEngine(
        intention,
        reality,
        evidence=EvidenceEvaluator(
            load_evidence_ledger(WORKSPACE / "evidence.json"), project_root="."
        ),
    ).analyze(max_items=100)["items"]
    decisions = [
        {
            "subject_key": item["audit"]["subject_key"],
            "classification": classes[item["audit"]["canonical_intent_id"]],
            "rationale": "It is not in the code.",
            "evidence": ["src/"],
            "decided_by": "Sam",
            "decided_at": AT,
            "subject_digest": item["audit"]["subject_digest"],
        }
        for item in items
        if item["audit"].get("canonical_intent_id") in classes
    ]
    folder = WORKSPACE / "changes"
    folder.mkdir(exist_ok=True)
    (folder / "decisions.json").write_text(
        json.dumps({"schema_version": 2, "decisions": decisions}), encoding="utf-8"
    )


def _finding(root):
    document = json.loads(FINDINGS.read_text(encoding="utf-8"))
    finding = next(f for f in document["findings"] if not f["intent_guid"])
    finding["title"] = "The app closes on an empty name"
    finding["severity"] = "high"
    document["findings"] = [finding]
    document["digest"] = findings_digest(document)
    Path("findings.json").write_text(json.dumps(document), encoding="utf-8")
    ask = ("qa", "ask", "--project-path", ".", "--findings", "findings.json")
    run(root, *ask, module="dag_cli")


def build_recipe_project(root):
    """Make a project with one requirement in each state. The caller is in it."""

    run(root, "setup", "--host", "claude-code", "--delivered-when", "merge")
    Path("tests").mkdir()
    Path("tests/test_recipes.py").write_text("def test_it(): pass\n", encoding="utf-8")
    nodes = {
        state: _node(number, name, approval, said, state)
        for number, (name, approval, said, state) in enumerate(WANTS, start=1)
    }
    edge = Edge(
        source=nodes["to_accept"].id, target=nodes["working"].id, type="depends_on"
    )
    metadata = Metadata(name="Recipe box", version="1")
    intention = DAGManager(metadata, list(nodes.values()), [edge])
    intention.save(str(WORKSPACE / "intention-dag.yaml"))
    built = [
        f"# aio-sdlc-node: {nodes[state].id}\nclass {nodes[state].name.title().replace(' ', '')}:\n"
        '    """Built."""\n'
        for state in ("to_accept", "working")
    ]
    Path("src").mkdir()
    Path("src/recipes.py").write_text("\n\n".join(built), encoding="utf-8")
    code = str(WORKSPACE / "reality-dag.yaml")
    system = ("--system", "Recipe box", "--output", code)
    run(root, "generate-reality", "--dir", ".", *system, module="dag_cli")
    reality = DAGManager.load(code)

    working, to_accept = (
        int(nodes[state].id[:8]) for state in ("working", "to_accept")
    )
    _write_evidence([working])
    missing = ("queued", "building", "on_hold", "variance")
    classes = {nodes[state].id: "missing_implementation" for state in missing}
    classes[nodes["set_aside"].id] = "framework_tooling_drift"
    _decide(intention, reality, classes)
    orchestrator_loop.ingest_diff()
    _write_evidence([working, to_accept])  # so its task leaves the diff
    orchestrator_loop.ingest_diff()

    tasks = core.load_backlog()["nodes"]

    def task(state):
        return next(n for n in tasks if f"'{nodes[state].name}'" in n)

    core.set_status(task("building"), "In Progress")
    core.add_blocker(task("on_hold"), "Waiting for the sound files")
    hold_for_variance(
        task("variance"), "Shared recipes come from the network.", nodes["variance"]
    )
    timers = nodes["on_hold"]
    wording = {
        timers.name: "Kitchen timers",
        timers.description: "Tap a time in a recipe to start a timer.",
        timers.intent.acceptance_criteria[0].statement: "A timer starts and rings.",
    }
    form = json.dumps({timers.id: wording})
    Path("wording.json").write_text(form, encoding="utf-8")
    run(root, "wording", "set", "--file", "wording.json", module="dag_cli")
    _finding(root)
    asked = ("--change", "Sort it by shop.", "--requested-by", "Sam")
    run(
        root,
        *("intent", "request-change", "--node-id", nodes["revising"].id, *asked),
        *("--expected-revision", "1", "--requested-at", AT),
        module="dag_cli",
    )


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "recipe-box"
    root.mkdir()
    monkeypatch.chdir(root)
    build_recipe_project(root)
    return root


def _stable(view):
    return {k: v for k, v in view.items() if k not in CHANGES_EACH_TIME}


def _by_name(view):
    return {r["name"]: r for r in view["requirements"]}


def test_the_view_shows_each_requirement_in_its_one_state(project):
    printed = run(project, "view")
    view = json.loads(printed)

    assert _stable(view) == _stable(json.loads(FIXTURE.read_text(encoding="utf-8")))
    states = {r["name"]: r["state"] for r in view["requirements"]}
    assert states == {name: STATE.get(state, state) for name, _, _, state in WANTS}
    counts = Counter(states.values())
    assert view["summary"]["states"] == {
        state: counts[state] for state in project_view.STATES
    }
    # Six requirements and one finding wait for the person.
    assert view["summary"]["needs_you"] == 7
    for entry in (*view["requirements"], *view["findings"]):
        assert bool(entry["ask"]) is entry.get("needs_you", True)
    assert str(project) not in printed and project.name not in printed


def test_reading_changes_nothing_and_the_digest_follows_the_content(project):
    def files():
        return {p: p.read_bytes() for p in project.rglob("*") if p.is_file()}

    before = files()
    first, second = (project_view.project_view(project) for _ in range(2))
    assert files() == before
    assert first["digest"] == second["digest"]

    core.set_status(
        next(n for n in core.load_backlog()["nodes"] if "Share a recipe" in n),
        "In Progress",
    )
    third = project_view.project_view(project)
    assert third["digest"] != first["digest"]
    assert _by_name(third)["Share a recipe"]["state"] == "building"


def _command(action, **values):
    assert set(action["needs"]) == set(values)
    return [values.get(p[1:-1], p) if p[:1] == "{" else p for p in action["command"]]


def _do(project, requirement, action_id, **values):
    """Run an action exactly as the view gives it, and return the new state."""

    found = _by_name(project_view.project_view(project))[requirement]
    action = next(a for a in found["actions"] if a["id"] == action_id)
    program, *arguments = _command(action, **values)
    module = {"aio-sdlc": "cli", "dag-tool": "dag_cli"}[program]
    run(project, *arguments, module=module)
    return _by_name(project_view.project_view(project))[requirement]["state"]


def test_a_persons_answer_runs_as_the_view_gives_it(project):
    who = {"person": "Sam", "reason": "Yes."}

    assert _do(project, "Plan a week", "approve_and_queue", **who) == "queued"
    answered = _do(
        project, "Double a recipe", "answer", person="Sam", answer="It stays a pinch."
    )
    assert answered == "to_approve"
    assert _do(project, "Double a recipe", "reject", **who) == "rejected"
    assert (
        _do(project, "Print a recipe", "decide_missing", evidence="src/", **who)
        == "queued"
    )
    assert _do(project, "Timers", "unblock") == "queued"


def test_accepted_work_is_working_and_refused_work_is_not(project):
    found = _by_name(project_view.project_view(project))["Search by ingredient"]
    assert [a["id"] for a in found["actions"]] == ["accept", "send_back"]
    assert found["checks"][0]["satisfied"] is True

    who = {"person": "Sam", "reason": "It misses eggs."}
    state = _do(
        project,
        "Search by ingredient",
        "send_back",
        check=found["checks"][0]["id"],
        **who,
    )
    assert state not in ("to_accept", "working")


def test_the_builder_is_told_the_answer_and_a_decided_requirement_keeps_its_text(
    project,
):
    asked = _by_name(project_view.project_view(project))["Double a recipe"]
    answer = asked["actions"][0]
    values = {"person": "Sam", "answer": "It stays a pinch."}
    command = _command(answer, **values)[1:]
    other = [p if p != asked["questions"][0] else "Something else?" for p in command]
    assert asked["questions"][0] in run(project, *other, module="dag_cli", expect=1)

    run(project, *command, module="dag_cli")
    told = _by_name(project_view.project_view(project))["Double a recipe"]
    assert told["answered"] == [
        {"question": asked["questions"][0], "answer": "It stays a pinch."}
    ]
    assert told["said"] == asked["said"] and told["approval"]["by"] is None
    order = orchestrator_loop.work_order(
        {"action": "investigate_intent", "canonical_intent_id": told["id"]}
    )
    assert f"Decided: {asked['questions'][0]} It stays a pinch." in order

    _do(project, "Double a recipe", "approve", person="Sam", reason="Yes.")
    again = [p if p != "1" else "3" for p in command]
    refused = run(project, *again, module="dag_cli", expect=1)
    assert "is already approved" in refused


def test_accepting_work_is_the_latest_change(project):
    work = _by_name(project_view.project_view(project))["Search by ingredient"]
    who = {"person": "Sam", "reason": "It works."}
    assert _do(project, work["name"], "accept", **who) == "working"

    view = _by_name(project_view.project_view(project))
    newest = max(view.values(), key=lambda r: r["changed_at"])
    assert newest["name"] == work["name"]


def test_a_problem_with_accepted_work_brings_it_back_with_the_persons_words(project):
    who = {"person": "Sam", "reason": "It loses the photo."}
    check = _by_name(project_view.project_view(project))["Save a recipe"]["checks"][0]

    state = _do(project, "Save a recipe", "report_problem", check=check["id"], **who)

    assert state == "queued"
    found = _by_name(project_view.project_view(project))["Save a recipe"]
    assert found["checks"][0]["satisfied"] is False
    (problem,) = found["reported"]
    assert problem.pop("at")
    assert problem == {
        "check": check["id"],
        "problem": "It loses the photo.",
        "from": "person",
        "by": "Sam",
    }
    order = orchestrator_loop.work_order(
        {
            "action": "verify_acceptance",
            "canonical_intent_id": found["id"],
            "evidence": {"unverified_criteria": [check["id"]]},
        }
    )
    assert "sent back" in order and "It loses the photo." in order

    def refused(name, criterion="AC9"):
        problem = ("--criterion", criterion, "--reported-by", "Sam", "--reason", "x")
        return run(project, "reopen", name, *problem, expect=1)

    ledger = (WORKSPACE / "evidence.json").read_bytes()
    assert "its state is queued" in refused("Save a recipe")
    assert "aio-sdlc refuse" in refused("Search by ingredient", "AC8")
    assert "There is no requirement" in refused("Nothing")
    assert (WORKSPACE / "evidence.json").read_bytes() == ledger


def test_code_that_was_never_compared_can_be(project):
    (WORKSPACE / "reality-dag.yaml").unlink()

    assert _do(project, "Backups", "compare") == "set_aside"


def test_a_requirement_the_agent_could_not_build_shows_the_report(project):
    held = _by_name(project_view.project_view(project))["Offline mode"]

    assert held["note"] == "Shared recipes come from the network."
    assert held["ask"] == project_view.ASK_VARIANCE
    assert VARIANCE_BLOCKER not in json.dumps(held)
    assert [a["id"] for a in held["actions"]] == ["request_change", "revise"]


def test_a_folder_that_is_not_set_up_gives_an_empty_view(tmp_path):
    view = json.loads(run(tmp_path, "view"))

    assert view["project"]["set_up"] is False
    assert view["requirements"] == [] and view["code_read_at"] is None
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "name", ["Plan a week", "Share a recipe", "Offline mode", "Save a recipe"]
)
def test_a_person_changes_a_requirement_in_their_own_words(project, name):
    before = _by_name(project_view.project_view(project))[name]
    words = "Also for eight people."

    assert _do(project, name, "request_change", person="Sam", change=words) == (
        "revising"
    )

    view = project_view.project_view(project)
    found = _by_name(view)[name]
    assert found["note"] == words and found["said"] == [*before["said"], words]
    assert found["needs_you"] is False and found["approval"]["by"] is None
    assert found["checks"][0]["statement"] == before["checks"][0]["statement"]
    orchestrator_loop.ingest_diff()
    assert not any(
        task["implementation_authorized"]
        for title, task in core.load_backlog()["nodes"].items()
        if f"'{name}'" in title
    )
    assert "An agent must rewrite these" in run(project, "status")


def test_an_agent_rewrites_the_requirement_and_the_person_decides_again(
    project, monkeypatch, capsys
):
    told = []

    async def agent(instructions, task):
        if "Sort it by shop." not in task:
            return  # the inbox, which has a variance report
        told.append(task)
        dag = DAGManager.load(INTENTION_DAG_FILE)
        intent = next(n for n in dag.nodes.values() if n.id == wanted["id"]).intent
        payload = intent.model_dump(mode="json")
        payload["approval"] = {"state": "review_required"}
        last = payload["revision_history"][-1]
        payload["revision_history"].append(
            last | {"revision": last["revision"] + 1, "summary": "Sorted by shop."}
        )
        revised = IntentIR.model_validate(payload)
        update_intent_file(
            INTENTION_DAG_FILE, wanted["id"], revised, expected_revision=2
        )

    wanted = _by_name(project_view.project_view(project))["Shopping list"]
    assert [a["id"] for a in wanted["actions"]] == [
        "revise_requested",
        "request_change",
    ]
    monkeypatch.setattr(agent_runtime, "run_agent", agent)
    monkeypatch.setattr(sys, "argv", ["aio-sdlc", *wanted["actions"][0]["command"][1:]])

    cli.main()

    (task,) = told
    assert "Sort it by shop." in task and wanted["id"] in task
    assert "still waits for the change" not in capsys.readouterr().err
    found = _by_name(project_view.project_view(project))["Shopping list"]
    assert found["state"] == "to_approve"
    assert "Sort it by shop." in found["said"]


@pytest.mark.parametrize("answer", ["request_fix", "leave"])
def test_a_person_answers_a_finding(project, answer):
    (finding,) = project_view.project_view(project)["findings"]
    assert [a["id"] for a in finding["actions"]] == ["request_fix", "leave"]
    action = next(a for a in finding["actions"] if a["id"] == answer)

    command = _command(action, person="Sam", reason="It annoys me.")
    run(project, *command[1:], module="dag_cli")

    view = project_view.project_view(project)
    assert view["findings"] == []
    assert not list(Path(finding["document"]).parent.iterdir())
    drafted = _by_name(view).get(finding["title"])
    if answer == "leave":
        assert drafted is None
    else:
        assert drafted["state"] == "to_approve"
        assert drafted["said"] == ["It annoys me."]


def test_a_finding_without_its_file_still_shows(project):
    (finding,) = project_view.project_view(project)["findings"]
    Path(finding["document"]).with_suffix(".json").unlink()

    (shown,) = project_view.project_view(project)["findings"]

    assert shown == finding | {"actions": []}


def test_a_requirement_the_agent_did_not_rewrite_still_waits(
    project, monkeypatch, capsys
):
    async def agent(_instructions, _task):
        pass

    monkeypatch.setattr(agent_runtime, "run_agent", agent)
    monkeypatch.setattr(sys, "argv", ["aio-sdlc", "plan"])

    cli.main()

    warned = capsys.readouterr().err
    assert "'Shopping list' still waits for the change a person asked for" in warned
    found = _by_name(project_view.project_view(project))["Shopping list"]
    assert found["state"] == "revising"


if __name__ == "__main__":
    import os
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.chdir(root)
        build_recipe_project(root)
        example = project_view.project_view(".")
        os.chdir(FIXTURE.parent)
    example |= {
        "generated_at": "2026-12-30T12:00:00+00:00",
        "code_read_at": "2026-12-30T11:55:00+00:00",
        "generator": "aio-agentic-sdlc/0.70.0",
    }
    FIXTURE.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")
