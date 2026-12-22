"""`aio-sdlc plan` hands inbox documents to the architect and archives only the
ones an Intention node cites."""

import argparse
import json

from click.testing import CliRunner

from aio_agentic_sdlc import agent_runtime, cli
from aio_agentic_sdlc.dag_cli import cli as dag_cli
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata
from tests.test_intake_intent_node import NODE_ID
from tests.test_intake_intent_node import payload as payload  # noqa: F401


def test_plan_instructs_the_architect_and_archives_what_it_covered(
    tmp_path, monkeypatch, capsys, payload  # noqa: F811
):
    monkeypatch.chdir(tmp_path)
    state = tmp_path / ".aio-agentic-sdlc"
    (state / "inbox").mkdir(parents=True)
    for name in ("invoices.md", "ignored.md"):
        (state / "inbox" / name).write_text("# Wanted\n", encoding="utf-8")
    DAGManager(Metadata(name="Shop", version="1.0"), [], []).save(
        str(state / "reality-dag.yaml")
    )
    payload["provenance"][0]["reference"] = ".aio-agentic-sdlc/inbox/invoices.md#goal"
    (tmp_path / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    seen = []

    async def architect(instructions, prompt, **_):
        seen.append((instructions, prompt))
        result = CliRunner().invoke(
            dag_cli,
            [
                "intent", "create-node", "--file", str(state / "intention-dag.yaml"),
                "--node-id", NODE_ID, "--type", "component",
                "--name", "Invoice Export", "--payload-file", "payload.json",
            ],
        )  # fmt: skip
        assert result.exit_code == 0, result.output

    monkeypatch.setattr(agent_runtime, "run_agent", architect)

    cli.plan_cmd(argparse.Namespace())

    ((instructions, prompt),) = seen
    assert "dag-tool intent create-node" in instructions
    assert "invoices.md" in prompt
    assert [p.name for p in (state / "archive").iterdir()] == ["invoices.md"]
    assert [p.name for p in (state / "inbox").iterdir()] == ["ignored.md"]
    diff = json.loads(capsys.readouterr().out)
    assert any("Invoice Export" in name for name in diff["nodes"])
