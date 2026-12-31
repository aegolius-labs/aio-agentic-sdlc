"""`aio-sdlc ui`: the project view as a page, and a person's answers from it."""

import http.client
import importlib.resources
import json
import os
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from aio_agentic_sdlc import ui_server
from aio_agentic_sdlc.ui_sample import MARKER
from aio_agentic_sdlc.ui_server import Access, Project, Refused, fill, serve_ui

TAILNET = {"tailnet_host": "box.example.ts.net", "tailnet_user": "sam@example.test"}
FROM_PAGE = {"Content-Type": "application/json", "X-Aio-Sdlc": "1"}


def _write_sample(folder):
    Project(folder, sample=True).write_sample()


@pytest.fixture
def sample(tmp_path):
    folder = tmp_path / "sample"
    _write_sample(folder)
    return folder


@pytest.fixture
def start(tmp_path):
    servers = []

    def begin(**options):
        server = serve_ui(**{"projects": [], "port": 0, "person": "Sam", **options})
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server

    yield begin
    for server in servers:
        server.shutdown()
        server.server_close()


def _ask(server, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=90)
    data = None if body is None else json.dumps(body)
    sent = {**(FROM_PAGE if data else {}), **(headers or {})}
    connection.request("POST" if data else "GET", path, data, sent)
    response = connection.getresponse()
    content = response.read()
    connection.close()
    if response.headers["Content-Type"] == "application/json":
        content = json.loads(content)
    return response.status, content


def _entry(view, name):
    entries = [*view["requirements"], *view["findings"]]
    return next(e for e in entries if name in (e.get("name"), e.get("title")))


def _act(server, name, action_id, **values):
    entry = _entry(_ask(server, "/api/view/0")[1], name)
    action = next(a for a in entry["actions"] if a["id"] == action_id)
    body = {
        "project": 0,
        "stamp": entry["stamp"],
        "command": action["command"],
        "values": values,
    }
    return _ask(server, "/api/act", body)


def _state(server, name):
    return _entry(_ask(server, "/api/view/0")[1], name)["state"]


def test_the_sample_waits_for_a_person_in_every_way(sample):
    view = Project(sample, sample=True).view()

    assert {r["state"] for r in view["requirements"] if r["needs_you"]} == {
        "question",
        "to_approve",
        "to_decide",
        "on_hold",
        "to_accept",
    }
    (finding,) = view["findings"]
    assert [a["id"] for a in finding["actions"]] == ["request_fix", "leave"]
    assert view["sample"] is True


def test_a_persons_answers_reach_the_project(sample, start):
    server = start(sample=str(sample))

    # A value that looks like an option stays a value.
    status, body = _act(server, "Double a recipe", "answer", answer="--state approved")
    assert status == 200, body
    told = _entry(body["view"], "Double a recipe")
    assert told["state"] == "to_approve"
    assert told["answered"][0]["answer"] == "--state approved"

    status, body = _act(server, "Plan a week", "approve_and_queue", reason="Yes.")
    assert status == 200, body
    approved = _entry(body["view"], "Plan a week")
    assert approved["state"] == "queued" and approved["approval"]["by"] == "Sam"

    assert _act(server, "Search by ingredient", "accept", reason="Yes.")[0] == 200
    assert _state(server, "Search by ingredient") == "working"
    reported = _act(
        server, "Shopping list", "report_problem", check="AC1", reason="Eggs twice."
    )
    assert _entry(reported[1]["view"], "Shopping list")["reported"][0]["by"] == "Sam"


@pytest.mark.parametrize("answer", ["request_fix", "leave"])
def test_a_problem_that_testing_found_gets_an_answer(sample, start, answer):
    server = start(sample=str(sample))
    words = "--Ask for a name instead"

    title = "The app closes on an empty name"
    status, body = _act(server, title, answer, reason=words)

    assert status == 200, body
    view = body["view"]
    assert view["findings"] == []
    planned = [r for r in view["requirements"] if words in " ".join(r["said"])]
    assert [r["state"] for r in planned] == ["to_approve"] * (answer == "request_fix")


def test_code_that_is_already_there_can_be_linked(sample, start):
    server = start(sample=str(sample))

    status, body = _act(server, "Print a recipe", "review_mapping")
    assert status == 200, body
    (found,) = body["candidates"]
    assert found["name"] == "PrintARecipe" and "recipes.py" in found["location"]

    values = {k: found[k] for k in ("candidate", "digest")}
    status, body = _act(
        server, "Print a recipe", "approve_mapping", reason="Yes.", **values
    )
    assert status == 200, body
    # The code was read again, so the link counts at once. Its check is still open.
    assert _entry(body["view"], "Print a recipe")["state"] == "queued"


def test_only_what_the_person_saw_and_the_view_offers_can_run(sample, start):
    server = start(sample=str(sample))
    entry = _entry(_ask(server, "/api/view/0")[1], "Plan a week")
    good = {
        "project": 0,
        "stamp": entry["stamp"],
        "command": entry["actions"][0]["command"],
        "values": {"reason": "Yes."},
    }

    for change in (
        {"stamp": "0" * 16},
        {"command": ["aio-sdlc", "remove", "Timers"]},
        {"command": [*good["command"], "--decided-by=Eve"]},
    ):
        assert _ask(server, "/api/act", {**good, **change})[0] == 409
    assert _ask(server, "/api/act", {**good, "values": {}})[0] == 400
    assert _ask(server, "/api/act", {**good, "project": 7})[0] == 404
    # The name comes from the server, whatever the page sends.
    values = {"reason": "Yes.", "person": "Eve"}
    status, body = _ask(server, "/api/act", {**good, "values": values})
    assert status == 200
    assert _entry(body["view"], "Plan a week")["approval"]["by"] == "Sam"
    # The same answer again is about something that has changed.
    assert _ask(server, "/api/act", good)[0] == 409


def test_a_read_only_project_offers_nothing_and_runs_nothing(sample, start):
    before = {p: p.read_bytes() for p in sample.rglob("*") if p.is_file()}
    offered = _entry(Project(sample).view(), "Plan a week")
    server = start(read_only=[str(sample)])

    view = _ask(server, "/api/view/0")[1]
    assert not any(r["actions"] for r in view["requirements"])
    body = {
        "project": 0,
        "stamp": offered["stamp"],
        "command": offered["actions"][0]["command"],
        "values": {"reason": "Yes."},
    }
    assert _ask(server, "/api/act", body)[0] == 403
    assert _ask(server, "/api/reset", {"project": 0})[0] == 403
    assert {p: p.read_bytes() for p in sample.rglob("*") if p.is_file()} == before


def test_a_page_without_an_agent_starts_none(sample, start):
    server = start(sample=str(sample))
    view = _ask(server, "/api/view/0")[1]

    offered = {a["id"] for r in view["requirements"] for a in r["actions"]}
    assert offered and offered <= ui_server.OFFERED
    assert not {"build", "revise", "revise_requested"} & ui_server.OFFERED
    assert view["agent"] is False
    assert _ask(server, "/api/build", {"project": 0})[0] == 403
    assert _ask(server, "/api/revise", {"project": 0})[0] == 403
    assert _ask(server, "/api/propose", {"project": 0, "words": "Hi"})[0] == 403


AGENT = """
import json, re, sys, time
from pathlib import Path

order = sys.stdin.read()
if "sdlc_intake" in order[:200]:
    if "wants a requirement changed" in order[:200]:
        print(json.dumps({
            "description": "Prints a recipe in large type.",
            "checks": ["The type is large"],
        }))
    elif "Say nothing useful" in order:
        print("I would rather not.")
    else:
        print(json.dumps({
            "name": "Guest list",
            "description": "Remembers who comes to dinner.",
            "checks": ["You can add a guest"],
            "impact": 4,
            "effort": 2,
        }))
elif "sdlc_qa" in order[:200]:
    print("I ran it.\\nCODE RUN: YES\\nQA PASSED")
else:
    Path("agent.pid").touch()
    while not Path("go").exists():
        time.sleep(0.05)
    with open("src/recipes.py", "a", encoding="utf-8") as code:
        code.write("\\n\\nclass ShareARecipe:\\n    pass\\n")
    name = "test_share" if Path("honest").exists() else "test_broken"
    tests = Path("tests/test_recipes.py")
    text = tests.read_text(encoding="utf-8")
    check = f"    def {name}(self):\\n        assert {name!r} == 'test_share'\\n\\n"
    tests.write_text(
        text.replace("    def test_save", check + "    def test_save", 1),
        encoding="utf-8",
    )
    print("Built.")
    print("BUILT")
    print("code -> src/recipes.py::ShareARecipe")
    print(f"test:share-1 -> tests/test_recipes.py::RecipesTest::{name}")
"""


@pytest.fixture
def agent(tmp_path, monkeypatch):
    script = tmp_path / "agent.py"
    script.write_text(AGENT, encoding="utf-8")
    argv = [sys.executable.replace("\\", "/"), script.as_posix()]
    monkeypatch.setenv("AIO_SDLC_RUNTIME_COMMAND", shlex.join(argv))
    return "command"


def _finished(server):
    for _ in range(600):
        view = _ask(server, "/api/view/0")[1]
        if view["job"]["state"] != "running":
            return view
        time.sleep(0.1)
    raise AssertionError(view["job"])


def test_an_idea_becomes_a_plan_that_waits_for_the_person(sample, start, agent):
    server = start(sample=str(sample), agent=agent)

    words = "--Remember who comes to dinner"
    status, body = _ask(server, "/api/propose", {"project": 0, "words": words})
    assert status == 200, body
    view = _finished(server)

    assert view["job"]["state"] == "done", view["job"]
    plan = _entry(view, "Guest list")
    assert plan["id"] == view["job"]["requirement"]["id"]
    assert plan["state"] == "to_approve" and plan["said"] == [words]
    assert plan["approval"]["by"] is None

    # An idea that fails says so, and the words are still there to send again.
    words = "Say nothing useful"
    _ask(server, "/api/propose", {"project": 0, "words": words})
    job = _finished(server)["job"]
    assert (job["state"], job["words"]) == ("failed", words)
    assert "no usable draft" in job["said"]


def test_a_change_takes_the_yes_back_and_the_agent_rewrites_the_plan(
    sample, start, agent
):
    server = start(sample=str(sample), agent=agent)
    name = "Print a recipe"

    status, body = _act(server, name, "request_change", change="Large type, please")
    assert status == 200, body
    plan = _entry(body["view"], name)
    assert plan["state"] == "revising" and plan["approval"]["by"] is None

    assert _ask(server, "/api/revise", {"project": 0})[0] == 200
    view = _finished(server)
    assert view["job"]["state"] == "done", view["job"]
    plan = _entry(view, name)
    assert plan["state"] == "to_approve"
    assert [c["statement"] for c in plan["checks"]] == ["The type is large"]
    assert plan["said"][-1] == "Large type, please"


def test_a_build_runs_alone(sample, start, agent):
    server = start(sample=str(sample), agent=agent)

    assert _ask(server, "/api/build", {"project": 0})[0] == 200
    assert _ask(server, "/api/build", {"project": 0})[0] == 409
    assert _ask(server, "/api/reset", {"project": 0})[0] == 409
    assert _act(server, "Timers", "unblock")[0] == 409

    (sample / "go").touch()
    view = _finished(server)
    assert view["job"]["state"] == "done", view["job"]
    assert _entry(view, "Share a recipe")["state"] == "on_hold"
    assert "ShareARecipe" in (sample / "src/recipes.py").read_text(encoding="utf-8")
    assert _act(server, "Timers", "unblock")[0] == 200


def test_a_build_can_be_stopped_with_everything_it_started(sample, start, agent):
    server = start(sample=str(sample), agent=agent)
    job = _ask(server, "/api/build", {"project": 0})[1]["view"]["job"]
    for _ in range(300):  # until the agent itself is at work
        if (sample / "agent.pid").exists():
            break
        time.sleep(0.1)
    assert _state(server, "Share a recipe") == "building"
    assert _ask(server, "/api/stop", {"project": 0, "job": "another"})[0] == 409

    status, body = _ask(server, "/api/stop", {"project": 0, "job": job["id"]})

    assert status == 200 and body["view"]["job"]["state"] == "stopped", body
    # It is up next again, and the agent isn't left behind.
    assert _state(server, "Share a recipe") == "queued"
    (sample / "go").touch()
    time.sleep(1)
    assert "ShareARecipe" not in (sample / "src/recipes.py").read_text(encoding="utf-8")
    assert _ask(server, "/api/stop", {"project": 0, "job": job["id"]})[0] == 409
    assert _ask(server, "/api/build", {"project": 0})[0] == 200
    assert _finished(server)["job"]["state"] == "done"


@pytest.mark.parametrize("honest", [True, False])
def test_a_finished_build_is_proven_by_its_own_tests(sample, start, agent, honest):
    server = start(sample=str(sample), agent=agent)
    (sample / "go").touch()
    if honest:
        (sample / "honest").touch()
    _ask(server, "/api/build", {"project": 0})
    _finished(server)

    status, body = _act(server, "Share a recipe", "confirm_built", reason="Go on.")
    assert status == 200, body
    assert body["view"]["job"]["kind"] == "check"
    assert _act(server, "Timers", "unblock")[0] == 409
    view = _finished(server)

    built = _entry(view, "Share a recipe")
    if honest:
        assert view["job"]["state"] == "done", view["job"]
        assert built["state"] == "to_accept"
        assert built["checks"][0]["satisfied"] is True
        assert _act(server, "Share a recipe", "accept", reason="Yes.")[0] == 200
        assert _state(server, "Share a recipe") == "working"
    else:
        assert view["job"]["state"] == "failed"
        assert "test_broken" in view["job"]["said"]
        assert built["state"] == "on_hold" and not built["checks"][0]["satisfied"]


def test_starting_over_replaces_the_sample_and_nothing_else(sample, tmp_path, start):
    server = start(sample=str(sample))
    assert _act(server, "Timers", "unblock")[0] == 200
    assert _ask(server, "/api/reset", {"project": 0})[0] == 200
    assert _state(server, "Timers") == "on_hold"

    other = tmp_path / "other"
    other.mkdir()
    (other / "thesis.txt").write_text("mine", encoding="utf-8")
    with pytest.raises(ValueError, match="something else"):
        serve_ui(projects=[], sample=str(other), port=0)
    (sample / MARKER).unlink()
    with pytest.raises(Refused):
        Project(sample, sample=True).write_sample()
    assert (other / "thesis.txt").exists() and (sample / "src").is_dir()


def test_the_server_listens_on_this_computer_only(sample, start):
    assert start(sample=str(sample)).server_address[0] == "127.0.0.1"


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"Host": "127.0.0.1:8790"}, "Owner"),
        ({"Host": "localhost"}, "Owner"),
        ({"Host": "evil.example"}, None),
        ({}, None),
        # Through Tailscale, the host and the user must both be the named ones.
        (
            {
                "Host": "box.example.ts.net",
                "Tailscale-User-Login": "sam@example.test",
                "Tailscale-User-Name": "=?utf-8?q?Zo=C3=AB?=",
            },
            "Zoë",
        ),
        ({"Host": "box.example.ts.net"}, None),
        # An address would end up in the project's files, so it is never the name.
        (
            {"Host": "box.example.ts.net", "Tailscale-User-Login": "sam@example.test"},
            None,
        ),
        (
            {"Host": "box.example.ts.net", "Tailscale-User-Login": "eve@example.test"},
            None,
        ),
        (
            {
                "Host": "box.example.ts.net",
                "Tailscale-User-Login": "sam@example.test",
                "Tailscale-Funnel-Request": "?1",
            },
            None,
        ),
        # A passed-on request can't call itself local.
        ({"Host": "localhost", "X-Forwarded-For": "100.64.0.9"}, None),
        ({"Host": "localhost", "Tailscale-User-Login": "eve@example.test"}, None),
    ],
)
def test_who_may_use_the_page(monkeypatch, headers, expected):
    monkeypatch.setattr(ui_server.getpass, "getuser", lambda: "Owner")
    access = Access(**TAILNET)

    if expected:
        assert access.who(headers) == expected
    else:
        with pytest.raises(Refused):
            access.who(headers)


def test_an_address_is_no_name():
    with pytest.raises(ValueError, match="email address"):
        Access(person="sam@example.test")
    headers = {
        "Host": "box.example.ts.net",
        "Tailscale-User-Login": "sam@example.test",
    }
    assert Access(person="Sam", **TAILNET).who(headers) == "Sam"


def test_a_tailnet_name_needs_its_user():
    with pytest.raises(ValueError, match="both"):
        Access(tailnet_host="box.example.ts.net")


def test_another_site_cannot_send_an_answer(sample, start):
    server = start(sample=str(sample))
    body = {"project": 0}

    for headers in (
        {"Origin": "https://evil.example"},
        {"Content-Type": "text/plain"},
        {"X-Aio-Sdlc": ""},
        {"Host": "evil.example"},
    ):
        assert _ask(server, "/api/reset", body, headers)[0] == 403
    assert _ask(server, "/api/view/0", headers={"Host": "evil.example"})[0] == 403


def test_a_refused_answer_still_says_why(sample, start):
    server = start(sample=str(sample))
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=90)
    sent = {**FROM_PAGE, "Origin": "https://evil.example"}
    connection.request("POST", "/api/reset", b"x" * 60_000, sent)
    # A body left unread makes the closing connection drop the answer.
    time.sleep(0.5)

    response = connection.getresponse()
    assert response.status == 403
    assert b"didn't come from the page" in response.read()

    # A close right after an answer can lose it, so the connection goes on.
    used = connection.sock
    connection.request("GET", "/api/view/9")
    assert connection.getresponse().read() and connection.sock is used
    connection.close()


@pytest.mark.parametrize(
    "unread",
    [{"Content-Length": "65537"}, {"Transfer-Encoding": "chunked"}],
)
def test_a_request_that_is_not_read_ends_the_connection(sample, start, unread):
    server = start(sample=str(sample))
    for method in ("GET", "POST"):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
        connection.putrequest(method, "/api/view/9")
        for name, value in {**FROM_PAGE, **unread}.items():
            connection.putheader(name, value)
        connection.endheaders()
        response = connection.getresponse()
        assert response.status in (400, 404)
        assert response.headers["Connection"] == "close"
        connection.close()


def test_the_page_loads_nothing_from_elsewhere(sample, start):
    server = start(sample=str(sample))
    assert _ask(server, "/")[0] == 200
    # The packaged file, because an ad blocker can add its own script on the way.
    folder = importlib.resources.files("aio_agentic_sdlc").joinpath("ui")
    text = folder.joinpath("index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in text
    assert "src=" not in text and "fonts.googleapis" not in text
    assert _ask(server, "/geist.woff2")[1][:4] == b"wOF2"
    for path in ("/index.html", "/../cli.py", "/api/view/9"):
        assert _ask(server, path)[0] == 404


def test_a_value_joins_its_option():
    assert fill(["aio-sdlc", "x", "--why", "{why}"], {"why": "-1"}) == [
        "aio-sdlc",
        "x",
        "--why=-1",
    ]
    with pytest.raises(Refused):
        fill(["aio-sdlc", "{why}"], {"why": "-1"})


def test_a_folder_without_the_framework_is_named(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "aio_agentic_sdlc.cli", "ui", "--port", "0"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "PYTHONUTF8": "1"},
    )

    assert done.returncode == 1 and "aio-sdlc setup" in done.stderr
    assert not list(Path(tmp_path).iterdir())
