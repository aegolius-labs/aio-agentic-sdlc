"""A tool that refuses a call says why, so that the agent can correct it."""

import json

import pytest
import yaml
from mcp import Client

from aio_agentic_sdlc.core import add_item, load_backlog
from aio_agentic_sdlc.mcp_server import mcp
from aio_agentic_sdlc.workspace import (
    BACKLOG_FILE,
    CONFIG_FILE,
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
)

NODE_ID = "11111111-1111-4111-8111-111111111111"
TASK = {
    "name": "Task",
    "impact": 3,
    "effort": 2,
    "category": "Core",
    "description": "Do it.",
}


@pytest.fixture
def project(tmp_path):
    dag = {
        "metadata": {"name": "Demo", "version": "1.0.0"},
        "nodes": [{"id": NODE_ID, "type": "component", "name": "Verifier"}],
        "edges": [],
    }
    for relative in (INTENTION_DAG_FILE, REALITY_DAG_FILE):
        path = tmp_path / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text(yaml.safe_dump(dag), encoding="utf-8")
    return tmp_path


async def refusal(tool, project_path, **arguments):
    async with Client(mcp) as client:
        result = await client.call_tool(
            tool, {"project_path": str(project_path), **arguments}
        )
    assert result.is_error is True
    return result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "arguments", "reason"),
    [
        (
            "set_intent",
            {"node_id": NODE_ID, "payload_json": "{bad", "expected_revision": 0},
            "payload_json is not valid JSON",
        ),
        (
            "create_intent_node",
            {
                "node_id": NODE_ID,
                "node_type": "component",
                "name": "Second",
                "payload_json": "{bad",
            },
            "payload_json is not valid JSON",
        ),
        ("visualize_dag", {"focus_node_id": "verifier"}, "Not a node GUID: verifier"),
    ],
)
async def test_a_malformed_argument_is_named(project, tool, arguments, reason):
    assert reason in await refusal(tool, project, **arguments)


@pytest.mark.asyncio
async def test_an_unknown_node_type_lists_the_known_ones(project):
    payload = {
        "provenance": [
            {"source_type": "conversation", "reference": "chat", "statement": "Want."}
        ],
        "confidence": 0.9,
        "acceptance_criteria": [
            {"id": "AC1", "statement": "Works.", "required_evidence": ["pytest"]}
        ],
        "revision_history": [
            {
                "revision": 1,
                "recorded_at": "2026-12-25T00:00:00+00:00",
                "actor": "intake",
                "generator_version": "1",
                "summary": "First.",
            }
        ],
        "responsible_agent": "sdlc_intake",
        "generator_version": "1",
        "approval": {"state": "review_required", "rationale": "New."},
    }

    text = await refusal(
        "create_intent_node",
        project,
        node_id="22222222-2222-4222-8222-222222222222",
        node_type="widget",
        name="Second",
        payload_json=json.dumps(payload),
    )

    assert "'component'" in text and "'agent'" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool",
    [
        "reconcile_dags",
        "triage_reconciliation_drift",
        "visualize_dag",
        "review_intent",
        "validate_intent",
        "check_intent_consistency",
    ],
)
@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{broken", "is not valid YAML at line 1"),
        (
            "metadata: {name: D, version: '1'}\nnodes: text\n",
            "'nodes' section that is not a list",
        ),
    ],
)
async def test_a_damaged_dag_is_named(project, tool, content, reason):
    (project / INTENTION_DAG_FILE).write_text(content, encoding="utf-8")

    text = await refusal(tool, project)

    assert reason in text
    assert "intention-dag.yaml" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "arguments", "relative"),
    [
        ("get_next_task", {}, BACKLOG_FILE),
        ("prioritize_backlog", {}, BACKLOG_FILE),
        ("add_task", TASK, BACKLOG_FILE),
        ("add_task", TASK, CONFIG_FILE),
    ],
)
async def test_a_damaged_state_file_is_named(project, tool, arguments, relative):
    (project / relative).write_text("{broken", encoding="utf-8")

    text = await refusal(tool, project, **arguments)

    assert f"{relative} is not valid JSON" in text
    assert (project / relative).read_text(encoding="utf-8") == "{broken"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("changed", "reason"),
    [
        ({"impact": 99}, "Impact must be from 1 to 5"),
        ({"effort": 0}, "Effort must be from 1 to 5"),
        ({"name": " "}, "Name cannot be empty"),
    ],
)
async def test_a_task_outside_the_documented_range_is_refused(project, changed, reason):
    assert reason in await refusal("add_task", project, **{**TASK, **changed})
    assert load_backlog(str(project))["nodes"] == {}


@pytest.mark.asyncio
async def test_an_update_and_a_blocker_are_checked_too(project):
    add_item(**TASK, project_path=str(project))

    assert "Impact must be" in await refusal(
        "update_task", project, name="Task", impact=0
    )
    assert "Say why" in await refusal("block_task", project, name="Task", reason=" ")
    item = load_backlog(str(project))["nodes"]["Task"]
    assert (item["impact"], item["status"]) == (3, "New")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "arguments"),
    [("add_task", TASK), ("get_next_task", {}), ("generate_reality", {})],
)
async def test_a_wrong_project_path_creates_nothing(tmp_path, tool, arguments):
    missing = tmp_path / "typo"

    assert "does not exist" in await refusal(tool, missing, **arguments)
    assert not missing.exists()
