"""The backlog holds the whole diff, in the order the requirements impose."""

import json

import pytest

from aio_agentic_sdlc import core
from aio_agentic_sdlc.abk_export import export_abk_manifest
from aio_agentic_sdlc.cli import plan_cmd
from aio_agentic_sdlc.config import save_config
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Metadata
from aio_agentic_sdlc.drift_triage import DriftTriageEngine, TriageDecisionSet
from aio_agentic_sdlc.intent_scoring import ScoringInputs
from aio_agentic_sdlc.orchestrator_loop import ingest_diff
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE, REALITY_DAG_FILE
from tests.test_abk_export import _fixture
from tests.test_evidence import _manager, _node


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".aio-agentic-sdlc").mkdir()
    _manager().save(REALITY_DAG_FILE)


def _requirement(name, impact=3, effort=2):
    node = _node()
    node.name = name
    node.intent.scoring = ScoringInputs(impact=impact, effort=effort)
    return node


def _depends(source, target):
    return Edge(source=source.id, target=target.id, type=EdgeType.DEPENDS_ON)


def _ingest(nodes, edges=()):
    dag = DAGManager(Metadata(name="test", version="1"), list(nodes), list(edges))
    dag.save(INTENTION_DAG_FILE)
    ingest_diff()
    return core.load_backlog()


def _task(backlog, node):
    (name,) = [n for n in backlog["nodes"] if node.id in n]
    return name


def _order(backlog, *nodes):
    names = [_task(backlog, node) for node in nodes]
    return [n for n in backlog["nodes"] if n in names]


@pytest.mark.parametrize("mode", ["gated", "bypass"])
def test_more_than_a_hundred_requirements_all_stay_open(mode):
    save_config({"approval_mode": mode})
    nodes = [_requirement(f"Requirement {n}") for n in range(100)]
    _ingest(nodes)

    backlog = _ingest([*nodes, *(_requirement(f"Later {n}") for n in range(5))])

    assert len(backlog["nodes"]) == 105
    assert {item["status"] for item in backlog["nodes"].values()} == {"New"}


def test_the_export_carries_every_authorized_requirement():
    nodes = [_requirement(f"Requirement {n}") for n in range(105)]
    intention, reality = _manager(*nodes), _manager()
    report = DriftTriageEngine(intention, reality).analyze(max_items=200)
    decisions = TriageDecisionSet.model_validate(
        {
            "schema_version": 2,
            "decisions": [
                {
                    "subject_key": item["audit"]["subject_key"],
                    "subject_digest": item["audit"]["subject_digest"],
                    "classification": "missing_implementation",
                    "rationale": "Nothing implements it.",
                    "evidence": ["src/"],
                    "decided_by": "Owner",
                    "decided_at": "2026-12-01T00:00:00Z",
                }
                for item in report["items"]
            ],
        }
    )

    manifest = export_abk_manifest(
        intention, reality, _fixture()["base_manifest"], decisions=decisions
    )

    exported = {item["guid"] for item in manifest["items"] if item.get("guid")}
    assert exported == {node.id for node in nodes}


@pytest.mark.parametrize("mode", ["gated", "bypass"])
def test_a_renamed_requirement_keeps_its_one_task(mode):
    save_config({"approval_mode": mode})
    node = _requirement("Export")
    task = _task(_ingest([node]), node)
    core.add_blocker(task, "Waiting for the design")
    node.name = "Invoice export"

    backlog = _ingest([node])

    ((name, item),) = backlog["nodes"].items()
    assert "'Invoice export'" in name
    assert item["name"] == name
    assert item["blockers"] == ["Waiting for the design"]


def test_a_requirement_is_built_after_what_it_depends_on():
    feature = _requirement("Feature", impact=5, effort=1)
    base = _requirement("Base", impact=1, effort=5)
    other = _requirement("Other")

    backlog = _ingest([feature, base, other], [_depends(feature, base)])

    assert _order(backlog, feature, base).index(_task(backlog, base)) == 0
    # The scoring engine credits work that other work waits for.
    assert backlog["nodes"][_task(backlog, base)]["scores"]["final"] == 5.5

    # Without the dependency the scores alone decide again.
    backlog = _ingest([feature, base, other])
    assert backlog["edges"] == []
    assert _order(backlog, feature, base).index(_task(backlog, feature)) == 0


def test_a_person_s_own_order_survives_the_next_diff():
    first, second = _requirement("First"), _requirement("Second", impact=5)
    backlog = _ingest([first, second])
    names = _task(backlog, first), _task(backlog, second)
    core.update_item(names[1], requires=names[0])

    backlog = _ingest([first, second])

    assert core.get_requires(backlog, names[1]) == [names[0]]
    assert _order(backlog, first, second) == list(names)


def test_finished_work_does_not_hold_back_what_requires_it():
    core.add_item("done", 3, 3, "Feature", "finished")
    core.add_item("important", 5, 1, "Feature", "needs it", requires="done")
    core.add_item("minor", 1, 5, "Feature", "needs nothing")
    core.set_status("done", "Completed")

    assert core.get_next_item()[0]["name"] == "important"


def test_an_unknown_requirement_does_not_drop_the_item():
    core.add_item("kept", 3, 3, "Feature", "x")
    backlog = core.load_backlog()
    backlog["edges"] = [{"from": "kept", "to": "gone", "relation": "requires"}]
    core.save_backlog(backlog)

    core.prioritize_items()

    assert list(core.load_backlog()["nodes"]) == ["kept"], json.dumps(backlog)


def test_plan_shows_the_work_that_apply_would_take(capsys):
    node = _node()
    DAGManager(Metadata(name="test", version="1"), [node], []).save(INTENTION_DAG_FILE)
    _manager(node).save(REALITY_DAG_FILE)

    plan_cmd(None)

    planned = json.loads(capsys.readouterr().out)["nodes"]
    ingest_diff()
    assert [task["action"] for task in planned.values()] == ["verify_acceptance"]
    assert set(planned) == set(core.load_backlog()["nodes"])
