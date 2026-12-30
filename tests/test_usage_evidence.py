"""Usage Evidence, under the organization's contract that every kit shares.

`tests/fixtures/usage/` is the contract's fixture. Each kit carries a
byte-identical copy.
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aio_agentic_sdlc import cli, dag_cli
from aio_agentic_sdlc import usage_evidence as usage
from aio_agentic_sdlc.mcp_server import mcp

FIXTURE = Path(__file__).parent / "fixtures" / "usage"
FIXTURE_MODELS = {
    "config.json": usage.UsageConfig,
    "events.jsonl": usage.UsageEvent,
    "feedback.jsonl": usage.UsageFeedback,
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "secret-project"
    root.mkdir()
    monkeypatch.chdir(root)
    for name in (
        *("CLAUDECODE", usage.HOST_ENV, usage.INITIATOR_ENV, usage.RUN_ID_ENV),
    ):
        monkeypatch.delenv(name, raising=False)
    return root


def _run(monkeypatch, *arguments, expect=0):
    program, *rest = arguments
    monkeypatch.setattr(sys, "argv", [program, *rest])
    try:
        {"aio-sdlc": cli.main, "dag-tool": dag_cli.cli}[program]()
        code = 0
    except SystemExit as stop:
        code = stop.code or 0
    assert code == expect


def _events(root):
    path = root / usage.EVENTS_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return [json.loads(line) for line in lines]


def test_the_shared_fixture_is_accepted():
    for name, model in FIXTURE_MODELS.items():
        text = (FIXTURE / name).read_text(encoding="utf-8")
        for record in [text] if name == "config.json" else text.splitlines():
            usage._parse(model, json.loads(record))


@pytest.mark.parametrize(
    "extra",
    [
        {"path": "src/app.py"},
        {"repository": "owner/repo"},
        {"message": "boom"},
        {"command": "add 'Secret feature'"},
        {"error_class": "could not open C:/x"},
    ],
)
def test_an_event_cannot_carry_project_data(extra):
    line = (FIXTURE / "events.jsonl").read_text(encoding="utf-8").splitlines()[0]
    with pytest.raises(usage.UsageError) as refused:
        usage._parse(usage.UsageEvent, json.loads(line) | extra)
    assert "Secret" not in str(refused.value)


def test_a_project_that_did_not_opt_in_gets_no_file(project, monkeypatch):
    _run(monkeypatch, "aio-sdlc", "next")
    _run(monkeypatch, "dag-tool", "validate", "--file", "missing.yaml", expect=2)
    asyncio.run(mcp.call_tool("get_next_task", {"project_path": str(project)}))

    assert not (project / usage.USAGE_DIR).exists()
    assert not (project / ".gitignore").exists()


def test_each_command_leaves_one_event_and_nothing_from_the_project(
    project, monkeypatch
):
    (project / ".gitignore").write_bytes(b"dist/\r\nbuild/")
    _run(monkeypatch, "aio-sdlc", "usage", "enable")
    _run(monkeypatch, "aio-sdlc", "usage", "enable")
    _run(monkeypatch, "aio-sdlc", "init")
    _run(monkeypatch, "aio-sdlc", "add", "Secret feature", expect=2)
    _run(monkeypatch, "aio-sdlc", "remove", "Secret nothing", expect=1)
    _run(monkeypatch, "dag-tool", "validate", "--file", "secret.yaml", expect=2)
    _run(monkeypatch, "dag-tool", "secret-command", expect=2)
    _run(monkeypatch, "dag-tool", "mapping", "receipt", "--help")
    _run(
        *(monkeypatch, "dag-tool", "mapping", "receipt", "check"),
        *("--project-path", str(project)),
    )
    asyncio.run(mcp.call_tool("get_next_task", {"project_path": str(project)}))
    with pytest.raises(Exception):
        asyncio.run(mcp.call_tool("secret_tool", {}))

    events = _events(project)
    assert [(e["command"], e["outcome"]) for e in events] == [
        ("init", "ok"),
        ("add", "refused"),
        ("remove", "refused"),
        ("validate", "refused"),
        ("mapping-receipt-check", "ok"),
        ("get-next-task", "ok"),
    ]
    for event in events:
        usage._parse(usage.UsageEvent, event)
        assert (event["host"], event["initiated_by"]) == ("unknown", "unknown")
    assert "secret" not in json.dumps(events).lower()
    assert (project / ".gitignore").read_bytes() == (
        b"dist/\r\nbuild/\n.aegolius-usage/\n"
    )


def test_an_event_goes_to_the_project_the_command_names(project, monkeypatch, tmp_path):
    usage.enable(project)
    monkeypatch.chdir(tmp_path)
    check = ("dag-tool", "mapping", "receipt", "check")
    _run(monkeypatch, *check, f"--project-path={project}")
    assert [e["command"] for e in _events(project)] == ["mapping-receipt-check"]


def test_host_initiator_and_run_come_only_from_explicit_signals(project, monkeypatch):
    usage.enable()
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv(usage.INITIATOR_ENV, "agent")
    monkeypatch.setenv(usage.RUN_ID_ENV, "r-0123456789ab")
    usage.record_event("next", "ok")
    monkeypatch.setenv(usage.HOST_ENV, "codex")
    monkeypatch.setenv(usage.INITIATOR_ENV, "robot")
    monkeypatch.setenv(usage.RUN_ID_ENV, "my run")
    usage.record_event("next", "ok")

    first, second = _events(project)
    assert (first["host"], first["initiated_by"]) == ("claude-code", "agent")
    assert first["run_id"] == "r-0123456789ab"
    assert (second["host"], second["initiated_by"]) == ("codex", "unknown")
    assert second["run_id"].startswith("r-")


def test_a_crash_is_an_error_and_a_broken_record_never_fails_a_command(project):
    usage.enable()
    with pytest.raises(OSError), usage.recorded("next"):
        raise OSError("secret")
    (project / usage.CONFIG_FILE).write_text("{", encoding="utf-8")
    with usage.recorded("next"):
        pass

    (event,) = _events(project)
    assert (event["outcome"], event["error_class"]) == ("error", "OSError")


def test_disable_stops_and_purge_deletes(project, monkeypatch):
    usage.enable()
    first = usage.load_usage_config()
    _run(monkeypatch, "aio-sdlc", "usage", "disable")
    usage.record_event("next", "ok")
    assert _events(project) == []

    assert usage.enable().project_id == first.project_id
    _run(monkeypatch, "aio-sdlc", "usage", "purge")
    assert not (project / usage.USAGE_DIR).exists()


@pytest.mark.skipif(sys.platform == "win32", reason="needs symbolic links")
def test_a_linked_folder_is_never_written_or_deleted(project, tmp_path):
    usage.enable(tmp_path)
    (project / usage.USAGE_DIR).symlink_to(tmp_path / usage.USAGE_DIR)

    usage.record_event("next", "ok")
    with pytest.raises(usage.UsageError, match="symbolic link"):
        usage.purge()
    assert not (tmp_path / usage.EVENTS_FILE).exists()


def test_feedback_needs_the_opt_in_and_takes_no_project_data(
    project, monkeypatch, capsys
):
    note = ("aio-sdlc", "usage", "feedback", "--verdict", "helped", "--source")
    _run(monkeypatch, *note, "person", expect=1)
    assert "aio-sdlc usage enable" in capsys.readouterr().err
    usage.enable()
    for phrase in (
        *("failed on C:\\work\\repo", "see /home/me/project", "broke in src/app.py"),
        *("check https://example.com/x", "mail me at a@b.co"),
        *("token ghp_abcdefghijklmnop", "hash 0123456789abcdef0123456789abcdef"),
    ):
        _run(monkeypatch, *note, "agent-judgment", "--friction", phrase, expect=1)
        error = capsys.readouterr().err
        assert "looks like a path" in error and phrase not in error
    _run(monkeypatch, *note, "agent-judgment", "--friction", "too many questions")

    (line,) = (project / usage.FEEDBACK_FILE).read_text("utf-8").splitlines()
    assert json.loads(line)["friction"] == ["too many questions"]


def test_the_report_withholds_small_counts_and_labels_a_models_opinion(
    project, monkeypatch, capsys
):
    usage.enable()
    for _ in range(5):
        usage.record_event("next", "ok")
    usage.record_event("apply", "refused")
    usage.add_feedback("helped", source="agent-judgment")
    with (project / usage.EVENTS_FILE).open("a", encoding="utf-8") as stream:
        stream.write('{"path": "src/app.py"}\n')

    _run(monkeypatch, "aio-sdlc", "usage", "report")
    report = json.loads(capsys.readouterr().out)
    assert report["by_command"] == {
        "aio-agentic-sdlc apply": "<5",
        "aio-agentic-sdlc next": 5,
    }
    assert report["ok_rate"] == {"numerator": 5, "denominator": 6, "withheld": False}
    assert report["rejected_lines"] == 1

    _run(monkeypatch, "aio-sdlc", "usage", "report", "--share")
    shared = capsys.readouterr().out
    assert "5 of 6" in shared and "a model's opinion, not user evidence" in shared
    assert "secret" not in shared and "app.py" not in shared


def test_publish_needs_the_owners_authorization_and_keeps_one_issue(project):
    config = usage.enable()
    calls = []

    def github(method, path, body=None):
        calls.append((method, path))
        if method == "GET":
            return [{"number": 7, "title": config.project_id}] if len(calls) > 3 else []
        return {"number": 7, "html_url": "https://github.com/o/r/issues/7#c"}

    with pytest.raises(usage.UsageError, match="authorization"):
        usage.publish(call=github)
    assert calls == []

    path = project / usage.CONFIG_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["publish"] = {
        "repository": "o/r",
        "authorized_by": "the owner",
        "authorized_at": "2026-12-30T12:00:00Z",
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    usage.publish(call=github)
    usage.publish(call=github)

    assert [path for method, path in calls if method == "POST"] == [
        "repos/o/r/issues",
        "repos/o/r/issues/7/comments",
        "repos/o/r/issues/7/comments",
    ]


def test_the_installed_commands_record_their_use(project):
    usage.enable()
    scripts = Path(sys.executable).parent
    suffix = ".exe" if os.name == "nt" else ""
    for name, *arguments in (("aio-sdlc", "next"), ("dag-tool", "guids")):
        subprocess.run(
            [str(scripts / f"{name}{suffix}"), *arguments], capture_output=True
        )
    assert [e["command"] for e in _events(project)] == ["next", "guids"]
