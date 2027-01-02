"""One setup for the framework and the kits (Product Setup, 3ce32f67)."""

import json
import subprocess
import sys

import pytest

from aio_agentic_sdlc import cli, product_setup
from aio_agentic_sdlc.install_check import run_doctor
from aio_agentic_sdlc.product_setup import KIT_NAMES, report_products
from aio_agentic_sdlc.workspace import BACKLOG_FILE, CONFIG_FILE

BACKLOG_KIT, QA_KIT = KIT_NAMES
CODEX_LIST = """Marketplace `aegolius-labs-backlog`
PLUGIN                                     STATUS              VERSION  SOURCE
agentic-backlog-kit@aegolius-labs-backlog  not installed                /src/abk
agentic-qa-kit@aegolius-labs-qa            installed, enabled  0.1.0    /src/aqk
"""


@pytest.fixture
def project(tmp_path, monkeypatch):
    """An empty project on a machine whose host lists no plugin."""

    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    monkeypatch.setattr(product_setup, "installed_plugins", lambda host: "")
    return root


def _setup(monkeypatch, *args, host="claude-code"):
    monkeypatch.setattr(sys, "argv", ["aio-sdlc", "setup", "--host", host, *args])
    cli.main()


def _config(root):
    return json.loads((root / CONFIG_FILE).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("host", "command"),
    [
        ("claude-code", f"claude plugin install {QA_KIT}@aegolius-labs-qa"),
        ("codex", f"codex plugin add {QA_KIT}@aegolius-labs-qa"),
        (
            "antigravity",
            f"agy plugin install https://github.com/aegolius-labs/{QA_KIT}",
        ),
    ],
)
def test_reports_what_is_present_and_how_to_install_what_is_missing(
    project, monkeypatch, capsys, host, command
):
    bundled = project.parent / "plugin"
    skill = bundled / "skills" / "backlog-init"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("bundled", encoding="utf-8")

    _setup(
        monkeypatch, "--plugin-root", str(bundled),
        "--use", BACKLOG_KIT, "--use", QA_KIT, host=host,
    )  # fmt: skip

    backlog, qa = (
        capsys.readouterr().out.split(f"{BACKLOG_KIT}:")[1].split(f"{QA_KIT}:")
    )
    assert "  installed\n" in backlog
    assert "backlog-init" in backlog
    assert "plugin install" not in backlog
    assert "  not installed\n" in qa
    assert command in qa


def test_a_plugin_that_the_host_only_offers_is_not_installed(project, monkeypatch):
    monkeypatch.setattr(product_setup, "installed_plugins", lambda host: CODEX_LIST)

    backlog, qa = report_products(project, {}, "codex")

    assert (backlog["present"], qa["present"]) == (False, True)


def test_says_when_the_host_cannot_be_asked(project, monkeypatch, capsys):
    monkeypatch.setattr(product_setup, "installed_plugins", lambda host: None)

    _setup(monkeypatch, "--use", QA_KIT)

    out = capsys.readouterr().out
    assert "could not tell whether it is installed" in out
    assert "claude plugin install agentic-qa-kit" in out


def test_a_host_command_that_is_absent_or_fails_is_not_an_answer(monkeypatch):
    monkeypatch.setattr(product_setup.shutil, "which", lambda command: None)
    assert product_setup.installed_plugins("codex") is None

    monkeypatch.setattr(product_setup.shutil, "which", lambda command: sys.executable)
    # `python plugin list` fails, because there is no such file.
    assert product_setup.installed_plugins("codex") is None


def test_setup_finishes_without_the_kits_a_person_declines(
    project, monkeypatch, capsys
):
    _setup(
        monkeypatch, "--delivered-when", "merge",
        "--decline", BACKLOG_KIT, "--decline", QA_KIT,
    )  # fmt: skip

    out = capsys.readouterr().out
    assert out.count("the person declined it") == 2
    assert "plugin install" not in out
    assert (project / BACKLOG_FILE).is_file()
    assert _config(project)["kits"] == dict.fromkeys(KIT_NAMES, "declined")


def test_setup_runs_nothing_but_the_hosts_own_plugin_list(
    tmp_path, monkeypatch, capsys
):
    calls = []

    def run(command, **kwargs):
        calls.append(command[1:])
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(product_setup.shutil, "which", lambda command: command)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr("socket.socket.connect", _no_network)

    _setup(
        monkeypatch, "--delivered-when", "merge",
        "--use", BACKLOG_KIT, "--use", QA_KIT,
    )  # fmt: skip

    assert calls == [["plugin", "list"]]
    assert not (tmp_path / ".agentic-backlog").exists()


def _no_network(*_args):
    raise AssertionError("setup opened a connection")


def test_running_again_keeps_every_choice(project, monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv",
        ["aio-sdlc", "init", "--empty", "--hierarchy", "deep", "--validation",
         "strict", "--delivered-when", "release"],
    )  # fmt: skip
    cli.main()
    _setup(monkeypatch, "--decline", QA_KIT)
    before = (project / CONFIG_FILE).read_bytes()

    _setup(monkeypatch)
    assert (project / CONFIG_FILE).read_bytes() == before

    # A new answer changes that answer only.
    _setup(monkeypatch, "--use", BACKLOG_KIT)
    assert _config(project) == {
        **json.loads(before),
        "kits": {QA_KIT: "declined", BACKLOG_KIT: "use"},
    }
    assert _config(project)["core"]["validation_mode"] == "strict"
    assert _config(project)["delivered_when"] == "release"


def test_a_contradictory_answer_writes_nothing(project, monkeypatch, capsys):
    with pytest.raises(SystemExit):
        _setup(monkeypatch, "--use", QA_KIT, "--decline", QA_KIT)

    assert list(project.iterdir()) == []


def test_asks_what_counts_as_delivered_when_an_older_project_never_chose(
    project, monkeypatch, capsys
):
    _setup(monkeypatch, "--delivered-when", "merge")
    config = _config(project)
    del config["delivered_when"]
    (project / CONFIG_FILE).write_text(json.dumps(config), encoding="utf-8")

    _setup(monkeypatch)

    assert "--delivered-when merge or release" in capsys.readouterr().out
    assert "delivered_when" not in _config(project)


SKILL = "skills/aio-agentic-sdlc/SKILL.md"


def test_the_project_skill_is_left_out_when_the_plugin_brings_the_full_one(
    project, monkeypatch, capsys
):
    skill = project.parent / "plugin" / "skills" / "manage-sdlc" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("the plugin's", encoding="utf-8")

    _setup(monkeypatch, "--plugin-root", str(project.parent / "plugin"))

    assert not list(project.glob("**/SKILL.md"))
    assert "Agentic-Backlog" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("version", "suffix"), [("1.2.3", "@v1.2.3"), ("1.2.4.dev5+gabc", "")]
)
def test_the_project_skill_names_the_release_that_wrote_it(
    project, monkeypatch, capsys, version, suffix
):
    monkeypatch.setattr(cli, "__version__", version)
    _setup(monkeypatch)

    printed = capsys.readouterr().out
    for folder in (".agents", ".claude"):
        text = (project / folder / SKILL).read_text(encoding="utf-8")
        assert f"uvx --from {cli.SOURCE_URL}{suffix}`" in text
        assert f"{folder}/{SKILL}" in printed


def test_doctor_shows_the_kits_a_person_chose(project, monkeypatch):
    _setup(monkeypatch, "--use", BACKLOG_KIT, "--decline", QA_KIT)

    def kits():
        checks = {c["name"]: c for c in run_doctor(project, mcp=False)["checks"]}
        return checks["kits"]["data"]["kits"]

    assert kits() == {
        BACKLOG_KIT: "chosen, not set up in this project yet",
        QA_KIT: "declined",
    }
    board = project / ".agentic-backlog" / "manifest.json"
    board.parent.mkdir()
    board.write_text("{}", encoding="utf-8")
    assert kits()[BACKLOG_KIT] == "chosen and set up"


@pytest.mark.parametrize("host", ["claude-code", "codex"])
def test_setup_says_when_the_agent_cannot_run_tests(project, monkeypatch, capsys, host):
    _setup(monkeypatch, host=host)
    said = "can't run the project's tests" in capsys.readouterr().out

    assert said == (host == "claude-code")  # the other one has a sandbox

    config = _config(project) | {"agent_commands": ["npm test"]}
    (project / CONFIG_FILE).write_text(json.dumps(config), encoding="utf-8")
    _setup(monkeypatch, host=host)
    assert "can't run the project's tests" not in capsys.readouterr().out
