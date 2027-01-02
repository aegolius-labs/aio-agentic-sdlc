"""RUNTIME-AC2 and AC3: real harnesses take one task through its lifecycle.

Each test runs the closed-loop demo on one runtime with the real harness:
the Claude Code CLI, the Codex CLI, or the Antigravity SDK and its bundled
agent. Only the model is replaced. A local server answers in each vendor's
API format and asks the harness to write the demo's two files, so the
harness's own permissions, sandbox and session handling decide whether the
work gets done. No account, network access or model spend is involved.

This is what stand-in CLIs can't show. Every documented setup once failed
here: Claude Code denied the edits, Codex ran in a read-only sandbox, and the
Antigravity session closed before the agent started, each without an error.

The CLI tests skip when the CLI is missing. CI sets
``AIO_SDLC_REQUIRE_HARNESSES`` so that a missing CLI fails there instead.
"""

import asyncio
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aio_agentic_sdlc import agent_runtime
from aio_agentic_sdlc.closed_loop_demo import (
    AGENT_SOURCE,
    AGENT_TESTS,
    DEMO_INTENT_ID,
    ClosedLoopDemo,
    intake_payload,
)
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.qa_step import QA_INSTRUCTIONS

WRITE_WITH_PYTHON = (
    "from pathlib import Path; "
    "from aio_agentic_sdlc.closed_loop_demo import scripted_agent; "
    "scripted_agent('Token Verifier TOKEN-AC1', Path.cwd())"
)


class ModelServer(ThreadingHTTPServer):
    """Answers as the Anthropic, OpenAI and Gemini model APIs.

    The first turn asks for the files to be written with the harness's own
    tool. Once a tool result comes back, the next turn ends the session.
    """

    daemon_threads = True

    def __init__(self, project):
        super().__init__(("127.0.0.1", 0), _ModelHandler)
        self.files = {
            project / "src" / "demo_app" / "tokens.py": AGENT_SOURCE,
            project / "tests" / "test_tokens.py": AGENT_TESTS,
        }
        self.calls = []  # tool calls to ask for instead of the files
        self.prompts = []
        self.checks = 0
        self.tool_results = []

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def closing_words(self, body):
        if QA_INSTRUCTIONS not in json.dumps(body):
            return "Done."
        self.checks += 1
        return "QA PASSED\nThe mock model checked nothing."

    def anthropic(self, body):
        results = [
            block
            for message in body.get("messages", [])
            if isinstance(message["content"], list)
            for block in message["content"]
            if block.get("type") == "tool_result"
        ]
        can_write = "Write" in {tool.get("name") for tool in body.get("tools", [])}
        if results or not can_write or QA_INSTRUCTIONS in json.dumps(body):
            self.tool_results += results
            content = [{"type": "text", "text": self.closing_words(body)}]
        else:
            self.prompts.append(json.dumps(body["messages"]))
            content = [
                {
                    "type": "tool_use",
                    "id": f"toolu_{index}",
                    "name": name,
                    "input": given,
                }
                for index, (name, given) in enumerate(
                    self.calls
                    or [
                        ("Write", {"file_path": str(path), "content": text})
                        for path, text in self.files.items()
                    ]
                )
            ]
        stop = "tool_use" if content[0]["type"] == "tool_use" else "end_turn"
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": body.get("model", "mock"),
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        if not body.get("stream"):
            return message
        events = [
            {
                "type": "message_start",
                "message": {**message, "content": [], "stop_reason": None},
            }
        ]
        for index, block in enumerate(content):
            if block["type"] == "text":
                start = {"type": "text", "text": ""}
                delta = {"type": "text_delta", "text": block["text"]}
            else:
                start = {**block, "input": {}}
                delta = {
                    "type": "input_json_delta",
                    "partial_json": json.dumps(block["input"]),
                }
            events += [
                {"type": "content_block_start", "index": index, "content_block": start},
                {"type": "content_block_delta", "index": index, "delta": delta},
                {"type": "content_block_stop", "index": index},
            ]
        return events + [
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop, "stop_sequence": None},
                "usage": {"output_tokens": 1},
            },
            {"type": "message_stop"},
        ]

    def openai(self, body):
        results = [
            item for item in body["input"] if item.get("type") == "function_call_output"
        ]
        if results or QA_INSTRUCTIONS in json.dumps(body):
            self.tool_results += results
            item = {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "content": [{"type": "output_text", "text": self.closing_words(body)}],
            }
        else:
            self.prompts.append(json.dumps(body["input"]))
            command = shlex.join([sys.executable, "-B", "-c", WRITE_WITH_PYTHON])
            item = {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "exec_command",
                "arguments": json.dumps({"cmd": command, "yield_time_ms": 20000}),
            }
        usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {
                "type": "response.completed",
                "response": {"id": "resp_1", "usage": usage},
            },
        ]

    def gemini(self, body):
        results = [
            part["functionResponse"]
            for content in body.get("contents", [])
            for part in content.get("parts", [])
            if "functionResponse" in part
        ]
        if results or QA_INSTRUCTIONS in json.dumps(body):
            self.tool_results += results
            parts = [{"text": self.closing_words(body)}]
        else:
            self.prompts.append(json.dumps(body["contents"]))
            parts = [
                {
                    "functionCall": {
                        "name": "write_to_file",
                        "args": {
                            "TargetFile": str(path),
                            "CodeContent": text,
                            "Overwrite": True,
                            "Description": "Implement the requirement.",
                            "toolAction": "Writing file",
                            "toolSummary": "File creation",
                        },
                    }
                }
                for path, text in self.files.items()
            ]
        return [
            {
                "candidates": [
                    {
                        "content": {"role": "model", "parts": parts},
                        "finishReason": "STOP",
                        "index": 0,
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 1,
                    "candidatesTokenCount": 1,
                    "totalTokenCount": 2,
                },
            }
        ]


class _ModelHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        size = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(size) or b"{}")
        path = self.path.split("?")[0]
        if path.endswith("/v1/messages"):
            reply = self.server.anthropic(body)
        elif path.endswith("/responses"):
            reply = self.server.openai(body)
        elif path.endswith(":streamGenerateContent"):
            reply = self.server.gemini(body)
        else:
            self.send_error(404)
            return
        if isinstance(reply, dict):
            kind, data = "application/json", json.dumps(reply)
        else:
            kind = "text/event-stream"
            data = "".join(
                (f"event: {event['type']}\n" if "type" in event else "")
                + f"data: {json.dumps(event)}\n\n"
                for event in reply
            )
        self.send_response(200)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(data.encode("utf-8"))


def _require_cli(name):
    if shutil.which(name) is None:
        reason = f"{name} is not installed"
        if os.environ.get("AIO_SDLC_REQUIRE_HARNESSES"):
            pytest.fail(reason)
        pytest.skip(reason)


def _claude_code(monkeypatch, home, url):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", url)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")


def _codex(monkeypatch, home, url):
    monkeypatch.setenv("CODEX_HOME", str(home))
    (home / "config.toml").write_text(
        'model = "mock"\n'
        'model_provider = "mock"\n'
        "[model_providers.mock]\n"
        'name = "mock"\n'
        f'base_url = "{url}/v1"\n'
        'wire_api = "responses"\n'
        "supports_websockets = false\n",
        encoding="utf-8",
    )


def _antigravity(monkeypatch, home, url):
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", url)
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")


HARNESSES = {
    agent_runtime.CLAUDE_CODE: ("claude", _claude_code),
    agent_runtime.CODEX: ("codex", _codex),
    agent_runtime.ANTIGRAVITY: (None, _antigravity),
}


@pytest.mark.parametrize("runtime", HARNESSES)
def test_harness_takes_one_task_through_its_lifecycle(runtime, tmp_path, monkeypatch):
    cli, configure = HARNESSES[runtime]
    if cli:
        _require_cli(cli)
    project = tmp_path / "work" / "demo"
    home = tmp_path / "home"
    home.mkdir()
    server = ModelServer(project)
    configure(monkeypatch, home, server.url)
    monkeypatch.setenv(agent_runtime.RUNTIME_ENV, runtime)
    monkeypatch.delenv(agent_runtime.COMMAND_ENV, raising=False)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")
    # Codex runs only inside a Git repository.
    subprocess.run(["git", "init", "-q", str(project.parent)], check=True)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    output = []
    try:
        ClosedLoopDemo(
            project,
            approver="Test Reviewer",
            confirm=lambda _question: True,
            echo=output.append,
        ).run()
    except Exception as error:
        pytest.fail(f"{error}\ntool results: {server.tool_results}\n{output[-15:]}")
    finally:
        server.shutdown()
        server.server_close()

    # The harness received the work order once and reported its tool results.
    assert len(server.prompts) == 1
    assert "Requirement: Token Verifier" in server.prompts[0]
    assert "Do not approve intent" in server.prompts[0]
    assert server.tool_results
    # A second session on the same harness checked the build.
    assert server.checks

    state = project / ".aio-agentic-sdlc"
    backlog = json.loads((state / "backlog.json").read_text(encoding="utf-8"))
    (task,) = backlog["nodes"].values()
    assert task["status"] == "Completed"
    assert task["qa"]["verdict"] == "passed"
    assert task["resolution"] == "left the diff; approved by Test Reviewer"

    intent = DAGManager.load(str(state / "intention-dag.yaml")).get_node(DEMO_INTENT_ID)
    stated = intake_payload()
    assert [c.statement for c in intent.intent.acceptance_criteria] == [
        c["statement"] for c in stated["acceptance_criteria"]
    ]
    assert [p.statement for p in intent.intent.provenance] == [
        p["statement"] for p in stated["provenance"]
    ]


def test_claude_code_keeps_the_agent_out_of_the_framework_state(tmp_path, monkeypatch):
    """The CLI's own permission rules decide here, not a stand-in."""

    _require_cli("claude")
    state = tmp_path / "demo" / ".aio-agentic-sdlc"
    state.mkdir(parents=True)
    (state / "config.json").write_text(
        json.dumps({"runtime": "claude-code", "agent_commands": ["git --version"]}),
        encoding="utf-8",
    )
    kept = state / "evidence.json"
    kept.write_text("{}", encoding="utf-8")
    home = tmp_path / "home"
    home.mkdir()
    server = ModelServer(state.parent)
    wanted = [
        ("Write", {"file_path": str(state / "new.json"), "content": "{}"}),
        ("Bash", {"command": "rm .aio-agentic-sdlc/evidence.json"}),
        ("Bash", {"command": "dag-tool --help"}),
        ("Bash", {"command": "git --version"}),
        ("Write", {"file_path": str(state.parent / "app.py"), "content": "x = 1\n"}),
    ]
    server.calls = wanted
    _claude_code(monkeypatch, home, server.url)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1,localhost")
    for name in (agent_runtime.RUNTIME_ENV, agent_runtime.COMMAND_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(state.parent)

    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        asyncio.run(agent_runtime.run_agent("Build it.", "Do the work."))
    finally:
        server.shutdown()
        server.server_close()

    refused = {r["tool_use_id"]: bool(r.get("is_error")) for r in server.tool_results}
    assert [refused[f"toolu_{i}"] for i in range(len(wanted))] == [
        *[True, True, True],
        *[False, False],
    ], server.tool_results
    assert kept.is_file() and not (state / "new.json").exists()
    assert (state.parent / "app.py").is_file()
