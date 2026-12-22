"""Tests for importing tasks a person already listed in another format."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from aio_agentic_sdlc.detect import import_existing_tasks


class TestImportExistingTasks:
    def test_a_project_without_a_task_list_gets_no_invented_work(self, tmp_path):
        (tmp_path / "package.json").write_text("{}")
        (tmp_path / "pyproject.toml").write_text("")
        assert import_existing_tasks(str(tmp_path)) == {}

    def test_generate_openspec(self, tmp_path):
        (tmp_path / "tasks.md").write_text(
            "- [ ] OpenSpec task 1\n- [x] OpenSpec task 2"
        )
        items = import_existing_tasks(str(tmp_path))
        assert "OpenSpec task 1" in items
        assert items["OpenSpec task 1"]["status"] == "New"
        assert items["OpenSpec task 1"]["category"] == "Open-Spec Task"
        assert "OpenSpec task 2" in items
        assert items["OpenSpec task 2"]["status"] == "Completed"

    def test_generate_speckit(self, tmp_path):
        specs_dir = tmp_path / "specs"
        specs_dir.mkdir()
        (specs_dir / "tasks.md").write_text("- [ ] SpecKit task 1")
        items = import_existing_tasks(str(tmp_path))
        assert "SpecKit task 1" in items
        assert items["SpecKit task 1"]["category"] == "Spec-Kit Task (tasks.md)"


class TestInitCmdIntegration:
    @pytest.fixture(autouse=True)
    def clean_backlog(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr("builtins.input", lambda *args: "1")

    def test_init_empty(self):
        import argparse

        from aio_agentic_sdlc.cli import init_cmd, load_backlog

        init_cmd(argparse.Namespace(empty=True))
        data = load_backlog()
        assert data["nodes"] == {}

    def test_init_does_not_invent_work(self, tmp_path):
        import argparse

        from aio_agentic_sdlc.cli import init_cmd, load_backlog

        (tmp_path / "pyproject.toml").write_text("")
        init_cmd(argparse.Namespace(empty=False))
        assert load_backlog()["nodes"] == {}

    def test_init_imports_tasks_a_person_already_listed(self, tmp_path):
        import argparse

        from aio_agentic_sdlc.cli import init_cmd, load_backlog

        (tmp_path / "tasks.md").write_text("- [ ] Ship it")
        init_cmd(argparse.Namespace(empty=False))
        assert load_backlog()["nodes"]["Ship it"]["item_type"] == "Task"
