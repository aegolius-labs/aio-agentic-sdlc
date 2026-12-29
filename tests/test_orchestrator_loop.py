from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from aio_agentic_sdlc import orchestrator_loop

# Kept before the autouse fixture below replaces it for every test.
real_authorized_subjects = orchestrator_loop.authorized_subjects


@pytest.fixture
def mock_dag_manager():
    with patch("aio_agentic_sdlc.orchestrator_loop.DAGManager") as MockDAGManager:
        yield MockDAGManager


@pytest.fixture
def mock_diffing_engine():
    with patch("aio_agentic_sdlc.orchestrator_loop.DiffingEngine") as MockDiffingEngine:
        yield MockDiffingEngine


@pytest.fixture
def mock_core():
    with patch("aio_agentic_sdlc.orchestrator_loop.core") as mock_core:
        yield mock_core


@pytest.fixture(autouse=True)
def mock_authorized_subjects():
    with patch(
        "aio_agentic_sdlc.orchestrator_loop.authorized_subjects",
        return_value=set(),
    ) as mock_authorized:
        yield mock_authorized


@pytest.fixture
def mock_agent():
    with patch(
        "aio_agentic_sdlc.orchestrator_loop.run_agent", new_callable=AsyncMock
    ) as mock_run_agent:
        yield mock_run_agent


def test_ingest_diff(mock_dag_manager, mock_diffing_engine, mock_core):
    # Setup
    mock_dag_mgr_inst = mock_dag_manager.return_value
    mock_dag_mgr_inst.load_intention_dag.return_value = "intention_dag"
    mock_dag_mgr_inst.load_reality_dag.return_value = "reality_dag"

    mock_diff_eng_inst = mock_diffing_engine.return_value
    mock_diff_eng_inst.calculate_diff.return_value = {
        "nodes": {"t1": {"id": "t1", "desc": "task 1"}},
        "edges": [{"source": "t1", "target": "t2"}],
    }

    mock_core.load_backlog.return_value = {"items": [], "edges": []}

    # Execute
    orchestrator_loop.ingest_diff()

    # Assert
    mock_core.save_backlog.assert_called_once_with(
        {
            "items": [],
            "edges": [{"source": "t1", "target": "t2"}],
            "nodes": {
                "t1": {
                    "id": "t1",
                    "desc": "task 1",
                    "name": "t1",
                    "implementation_authorized": False,
                }
            },
        },
        operation="backlog.ingest-diff",
    )
    mock_core.prioritize_items.assert_called_once()


def test_ingest_diff_empty(mock_dag_manager, mock_diffing_engine, mock_core):
    mock_diff_eng_inst = mock_diffing_engine.return_value
    mock_diff_eng_inst.calculate_diff.return_value = {"nodes": {}, "edges": []}
    mock_core.load_backlog.return_value = None  # test None backlog fallback

    orchestrator_loop.ingest_diff()

    mock_core.save_backlog.assert_called_once_with(
        {"nodes": {}, "edges": []}, operation="backlog.ingest-diff"
    )


def test_ingest_diff_overlapping_updates(
    mock_dag_manager, mock_diffing_engine, mock_core
):
    mock_diff_eng_inst = mock_diffing_engine.return_value
    mock_diff_eng_inst.calculate_diff.return_value = {
        "nodes": {
            "t1": {"id": "t1", "desc": "updated task 1"},
            "t3": {"id": "t3", "desc": "new task"},
        },
        "edges": [{"source": "t1", "target": "t2"}],
    }

    mock_core.load_backlog.return_value = {
        "nodes": {
            "t1": {"id": "t1", "desc": "old task 1"},
            "t2": {"id": "t2", "desc": "task 2"},
        },
        "edges": [{"source": "t1", "target": "t2"}],
    }

    orchestrator_loop.ingest_diff()

    args, _ = mock_core.save_backlog.call_args
    saved = args[0]

    # t1 should be updated, t2 preserved, t3 added
    assert saved["nodes"]["t1"]["desc"] == "updated task 1"
    assert saved["nodes"]["t2"]["desc"] == "task 2"
    assert saved["nodes"]["t3"]["desc"] == "new task"


def test_ingest_diff_malformed_mocks(mock_dag_manager, mock_diffing_engine, mock_core):
    # If calculate_diff returns strings instead of dicts or objects, the code should just ignore them.
    mock_diff_eng_inst = mock_diffing_engine.return_value
    mock_diff_eng_inst.calculate_diff.return_value = {
        "nodes": {"invalid": "invalid_task_string"},
        "edges": ["invalid_edge_string"],
    }
    mock_core.load_backlog.return_value = {"items": [], "edges": [], "nodes": {}}

    orchestrator_loop.ingest_diff()

    mock_core.save_backlog.assert_called_once_with(
        {"items": [], "edges": [], "nodes": {}}, operation="backlog.ingest-diff"
    )


@pytest.mark.asyncio
async def test_execute_task_with_agent(mock_agent):
    task = {"id": "t1", "description": "do something"}

    await orchestrator_loop.execute_task_with_agent(task)

    mock_agent.assert_awaited_once()
    instructions, prompt = mock_agent.await_args.args
    assert "sdlc_orchestrator" in instructions
    assert "do something" in prompt


@pytest.mark.asyncio
async def test_main_loop(mock_core, mock_agent, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(orchestrator_loop.qa_step, "qa_step_enabled", lambda: False)
    monkeypatch.setattr(orchestrator_loop, "project_fingerprint", lambda: None)
    with patch("aio_agentic_sdlc.orchestrator_loop.ingest_diff") as mock_ingest:
        with patch(
            "aio_agentic_sdlc.orchestrator_loop.execute_task_with_agent",
            new_callable=AsyncMock,
        ) as mock_exec:
            mock_task = {"name": "t1"}
            mock_core.get_next_item.return_value = (mock_task, None)

            assert await orchestrator_loop.main_loop() == "t1"

            mock_ingest.assert_called_once()
            mock_core.get_next_item.assert_called_once()
            mock_core.set_status.assert_any_call("t1", "In Progress")
            mock_exec.assert_called_once_with(mock_task, "")
            # Returning is not evidence: the task waits to leave the diff.
            mock_core.add_blocker.assert_called_once_with(
                "t1", orchestrator_loop.AWAITING_EVIDENCE
            )
            assert ("t1", "Completed") not in [
                c.args for c in mock_core.set_status.call_args_list
            ]


@pytest.mark.asyncio
async def test_main_loop_failure(mock_core, mock_agent):
    with patch("aio_agentic_sdlc.orchestrator_loop.ingest_diff") as mock_ingest:
        with patch(
            "aio_agentic_sdlc.orchestrator_loop.execute_task_with_agent",
            new_callable=AsyncMock,
        ) as mock_exec:
            mock_exec.side_effect = Exception("Agent failed")

            mock_task = {"name": "t1"}
            mock_core.get_next_item.return_value = (mock_task, None)

            with pytest.raises(Exception):
                await orchestrator_loop.main_loop()

            mock_ingest.assert_called_once()
            # Nothing holds the task, so it must not read as blocked.
            assert mock_core.set_status.call_args.args == ("t1", "New")


@pytest.mark.asyncio
async def test_main_loop_malformed_task(mock_core, mock_agent):
    with patch("aio_agentic_sdlc.orchestrator_loop.ingest_diff") as mock_ingest:
        # Task without a name
        mock_core.get_next_item.return_value = ({"desc": "no name"}, None)

        await orchestrator_loop.main_loop()

        mock_ingest.assert_called_once()
        # set_status should not be called
        mock_core.set_status.assert_not_called()


INTENT_ID = "fa35fa8a-b6b5-40ca-9080-b31421117e37"
OTHER_ID = "6199cd62-9332-5ad1-b458-18bd2e865da1"


def test_triage_subject_key_for_intent_and_relationship():
    assert (
        orchestrator_loop.triage_subject_key(
            {"action": "investigate_intent", "canonical_intent_id": INTENT_ID.upper()}
        )
        == f"intent:{INTENT_ID}"
    )
    assert (
        orchestrator_loop.triage_subject_key(
            {
                "action": "connect_confirmed",
                "evidence": {
                    "relationship": {
                        "source_id": INTENT_ID,
                        "target_id": OTHER_ID,
                        "type": "depends_on",
                    }
                },
            }
        )
        == f"relationship:{INTENT_ID}:depends_on:{OTHER_ID}"
    )
    assert orchestrator_loop.triage_subject_key({"action": "x"}) is None
    assert orchestrator_loop.triage_subject_key("not a task") is None
    assert (
        orchestrator_loop.triage_subject_key({"canonical_intent_id": "not-a-guid"})
        is None
    )


def test_authorized_subjects_keeps_only_authorized_items():
    report = {
        "items": [
            {
                "implementation_authorized": True,
                "audit": {"subject_key": f"intent:{INTENT_ID}"},
            },
            {
                "implementation_authorized": False,
                "audit": {"subject_key": f"intent:{OTHER_ID}"},
            },
        ]
    }
    intention = MagicMock(nodes={"a": 1, "b": 2}, edges=[])
    with patch("aio_agentic_sdlc.orchestrator_loop.DriftTriageEngine") as mock_engine:
        mock_engine.return_value.analyze.return_value = report
        result = real_authorized_subjects(intention, MagicMock(), "d")

    assert result == {f"intent:{INTENT_ID}"}
    mock_engine.return_value.analyze.assert_called_once_with(decisions="d", max_items=2)


def _diff_task(canonical_id, description):
    return {
        "item_type": "Task",
        "impact": 3,
        "effort": 2,
        "category": "Reconciliation",
        "description": description,
        "status": "New",
        "blockers": [],
        "scores": {},
        "action": "investigate_intent",
        "canonical_intent_id": canonical_id,
        "evidence": {},
    }


def test_ingest_diff_marks_authorization_and_keeps_execution_state(
    tmp_path, monkeypatch, mock_dag_manager, mock_diffing_engine
):
    from aio_agentic_sdlc import core

    monkeypatch.chdir(tmp_path)
    mock_diffing_engine.return_value.calculate_diff.return_value = {
        "nodes": {
            "approved": _diff_task(INTENT_ID, "approved work"),
            "unapproved": _diff_task(OTHER_ID, "unapproved work"),
        },
        "edges": [],
    }
    with patch(
        "aio_agentic_sdlc.orchestrator_loop.authorized_subjects",
        return_value={f"intent:{INTENT_ID}"},
    ):
        orchestrator_loop.ingest_diff()
        core.set_status("approved", "Completed")
        orchestrator_loop.ingest_diff()

    nodes = core.load_backlog()["nodes"]
    assert nodes["approved"]["implementation_authorized"] is True
    # Still in the diff, so it is still work: the backlog equals the diff.
    assert nodes["approved"]["status"] == "New"
    assert nodes["approved"]["resolution"].startswith("reopened")
    assert nodes["unapproved"]["implementation_authorized"] is False
    assert nodes["unapproved"]["status"] == "New"


def test_ingest_diff_keeps_in_flight_state_while_in_the_diff(
    tmp_path, monkeypatch, mock_dag_manager, mock_diffing_engine
):
    from aio_agentic_sdlc import core

    monkeypatch.chdir(tmp_path)
    mock_diffing_engine.return_value.calculate_diff.return_value = {
        "nodes": {"approved": _diff_task(INTENT_ID, "approved work")},
        "edges": [],
    }
    orchestrator_loop.ingest_diff()
    core.add_blocker("approved", orchestrator_loop.AWAITING_EVIDENCE)
    orchestrator_loop.ingest_diff()

    item = core.load_backlog()["nodes"]["approved"]
    assert item["status"] == "Blocked"
    assert item["blockers"] == [orchestrator_loop.AWAITING_EVIDENCE]


def test_tasks_that_leave_the_diff_leave_the_queue(
    tmp_path, monkeypatch, mock_dag_manager, mock_diffing_engine
):
    from aio_agentic_sdlc import core
    from aio_agentic_sdlc.config import save_config

    monkeypatch.chdir(tmp_path)
    core.add_item("hand-added", 3, 2, "Feature", "not from the diff")
    # Bypass mode: work completes as soon as it leaves the diff.
    save_config({"approval_mode": "bypass"})
    mock_diffing_engine.return_value.calculate_diff.return_value = {
        "nodes": {
            "done": _diff_task(INTENT_ID, "work an agent finished"),
            "untouched": _diff_task(OTHER_ID, "work nobody started"),
        },
        "edges": [],
    }
    with patch(
        "aio_agentic_sdlc.orchestrator_loop.authorized_subjects",
        return_value={f"intent:{INTENT_ID}"},
    ):
        orchestrator_loop.ingest_diff()
        core.add_blocker("done", orchestrator_loop.AWAITING_EVIDENCE)
        mock_diffing_engine.return_value.calculate_diff.return_value = {
            "nodes": {},
            "edges": [],
        }
        orchestrator_loop.ingest_diff()

    nodes = core.load_backlog()["nodes"]
    for name in ("done", "untouched"):
        assert nodes[name]["status"] == "Completed"
        assert nodes[name]["resolution"] == "left the diff"
        assert nodes[name]["blockers"] == []
        assert nodes[name]["implementation_authorized"] is False
    assert nodes["hand-added"]["status"] == "New"
    assert "resolution" not in nodes["hand-added"]
    assert core.get_next_item(where=orchestrator_loop._is_authorized)[0] is None


@pytest.mark.asyncio
async def test_main_loop_executes_only_authorized_work(tmp_path, monkeypatch):
    """Regression: apply never ran because get_next_item returns a tuple."""

    from aio_agentic_sdlc import core

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(orchestrator_loop.qa_step, "qa_step_enabled", lambda: False)
    core.add_item("unapproved", 5, 1, "Reconciliation", "high priority")
    core.add_item("approved", 1, 5, "Reconciliation", "low priority")
    backlog = core.load_backlog()
    backlog["nodes"]["unapproved"]["implementation_authorized"] = False
    backlog["nodes"]["approved"]["implementation_authorized"] = True
    core.save_backlog(backlog)

    with patch("aio_agentic_sdlc.orchestrator_loop.ingest_diff"):
        with patch(
            "aio_agentic_sdlc.orchestrator_loop.execute_task_with_agent",
            new_callable=AsyncMock,
        ) as mock_exec:
            executed = await orchestrator_loop.main_loop()

    assert executed == "approved"
    mock_exec.assert_awaited_once()
    assert mock_exec.await_args.args[0]["name"] == "approved"
    nodes = core.load_backlog()["nodes"]
    assert nodes["approved"]["status"] == "Blocked"
    assert nodes["approved"]["blockers"] == [orchestrator_loop.AWAITING_EVIDENCE]
    assert nodes["unapproved"]["status"] == "New"


@pytest.mark.asyncio
async def test_main_loop_executes_nothing_without_authorized_work(
    tmp_path, monkeypatch
):
    from aio_agentic_sdlc import core

    monkeypatch.chdir(tmp_path)
    core.add_item("unapproved", 5, 1, "Reconciliation", "not authorized")

    with patch("aio_agentic_sdlc.orchestrator_loop.ingest_diff"):
        with patch(
            "aio_agentic_sdlc.orchestrator_loop.execute_task_with_agent",
            new_callable=AsyncMock,
        ) as mock_exec:
            assert await orchestrator_loop.main_loop() is None

    mock_exec.assert_not_awaited()
    assert core.load_backlog()["nodes"]["unapproved"]["status"] == "New"
