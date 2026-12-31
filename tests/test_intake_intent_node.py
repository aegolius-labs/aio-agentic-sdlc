"""INTAKE-AC1 and AC2: a stated want becomes one reviewable Intention node.

The shared skill tells every host how to draft and record that node. These
tests take the payload from the skill text itself, so the instructions can't
drift from what the tools accept.
"""

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc import mcp_server
from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.intent_ir import ApprovalState, IntentIR
from tests.seen import seen

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "plugins" / "aio-agentic-sdlc" / "skills" / "manage-sdlc"
GUIDE = SKILL / "references" / "intent-node.md"
NODE_ID = "0b7a5e0c-52a1-4a0e-9d0d-3f3d6f1f7a11"


@pytest.fixture
def payload():
    (block,) = re.findall(
        r"```json\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.DOTALL
    )
    return json.loads(block)


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".aio-agentic-sdlc").mkdir()
    return tmp_path


def _create(project, payload):
    path = project / "payload.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return CliRunner().invoke(
        cli,
        [
            "intent", "create-node", "--file", str(_dag(project)),
            "--node-id", NODE_ID, "--type", "component",
            "--name", "Invoice Export", "--payload-file", str(path),
        ],
    )  # fmt: skip


def _dag(project):
    return project / ".aio-agentic-sdlc" / "intention-dag.yaml"


def test_the_guides_payload_shows_every_field_intake_must_fill(payload):
    assert set(payload) == set(IntentIR.model_fields)
    assert payload["provenance"][0]["source_type"] == "human_statement"
    assert payload["ambiguities"][0]["status"] == "open"


def test_a_stated_want_becomes_a_node_that_waits_for_review(project, payload):
    result = _create(project, payload)

    assert result.exit_code == 0, result.output
    node = DAGManager.load(str(_dag(project))).get_node(NODE_ID)
    assert node.intent.approval.state == ApprovalState.REVIEW_REQUIRED
    assert node.intent.provenance[0].statement == payload["provenance"][0]["statement"]


@pytest.mark.parametrize("state", ["approved", "rejected"])
def test_a_new_node_cannot_arrive_already_decided(project, payload, state):
    assert _create(project, payload).exit_code == 0
    before = _dag(project).read_bytes()
    payload["approval"] = {
        "state": state,
        "approved_by": "An agent",
        "approved_at": "2026-01-15T14:00:00Z",
    }

    refused = mcp_server.create_intent_node(
        node_id="5f0a3c52-6f0f-4c55-8c39-2f9f4d0f6b22",
        node_type="component",
        name="Another Capability",
        payload_json=json.dumps(payload),
        domain=None,
        description=None,
        project_path=str(project),
    )

    assert "review_required" in str(refused)
    assert _dag(project).read_bytes() == before


def test_a_person_approves_the_recorded_node_as_the_guide_says(project, payload):
    _create(project, payload)
    answered = CliRunner().invoke(
        cli,
        [
            "intent", "answer", "--file", str(_dag(project)),
            "--node-id", NODE_ID, "--question", payload["ambiguities"][0]["question"],
            "--answer", "No limit.", "--answered-by", "Test Reviewer",
            "--expected-revision", "1",
        ],
    )  # fmt: skip
    assert answered.exit_code == 0, answered.output

    result = CliRunner().invoke(
        cli,
        [
            "intent", "decide", "--file", str(_dag(project)),
            "--node-id", NODE_ID, "--state", "approved",
            "--decided-by", "Test Reviewer",
            "--decided-at", "2026-01-15T15:00:00Z",
            "--rationale", "This is what I asked for.",
            "--expected-revision", "2", *seen(_dag(project), NODE_ID),
        ],
    )  # fmt: skip

    assert result.exit_code == 0, result.output
    node = DAGManager.load(str(_dag(project))).get_node(NODE_ID)
    assert node.intent.approval.state == ApprovalState.APPROVED


def test_every_route_into_intake_reaches_the_guide():
    for path in (
        SKILL / "SKILL.md",
        SKILL / "references" / "pipeline.md",
        SKILL / "references" / "roles" / "intake.md",
        ROOT / ".codex" / "agents" / "sdlc_intake.toml",
        ROOT / ".agents" / "agents" / "sdlc_intake" / "agent.md",
    ):
        assert "intent-node.md" in path.read_text(encoding="utf-8"), path
