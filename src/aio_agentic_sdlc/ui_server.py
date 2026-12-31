"""`aio-sdlc ui`: the project view as a page in a browser.

The page shows `project_view` and records a person's answers by running the
commands that the view itself gives. It adds no state and no rule of its own.
Only a server that was started with an agent can also draft a requirement from a
person's words, and build what they approved.
`doc/ui.md` describes it.

The server listens on this computer only. Another device reaches it through
Tailscale Serve, which says who is asking. Every request must come from this
computer or from the one Tailscale user that the command names.
"""

from __future__ import annotations

import getpass
import hashlib
import importlib.resources
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from aio_agentic_sdlc.agent_runtime import RUNTIME_ENV, missing_runtime
from aio_agentic_sdlc.core import load_backlog
from aio_agentic_sdlc.person_name import PersonNameError, person_name
from aio_agentic_sdlc.project_view import project_view
from aio_agentic_sdlc.ui_sample import MARKER
from aio_agentic_sdlc.workspace import REALITY_DAG_FILE, WORKSPACE_DIR

LISTEN_ON = "127.0.0.1"
DEFAULT_PORT = 8790
LOCAL_HOSTS = ("127.0.0.1", "localhost")
MODULES = {"aio-sdlc": "cli", "dag-tool": "dag_cli"}
# `build` and `revise_requested` start an agent, so they are jobs. `revise` needs a whole Intent IR.
OFFERED = frozenset(
    {
        "approve_and_queue",
        "approve",
        "reject",
        "answer",
        "review_mapping",
        "approve_mapping",
        "decide_missing",
        "compare",
        "accept",
        "send_back",
        "report_problem",
        "unblock",
        "build_again",
        "request_change",
        "request_fix",
        "leave",
        "confirm_built",
    }
)
MAX_BODY = 64 * 1024
MAX_VALUE = 4_000
COMMAND_SECONDS = 180
IDEA, BUILD, REVISE, CHECK = "idea", "build", "revise", "check"
JOBS = (IDEA, BUILD, REVISE, CHECK)
JOB_SECONDS = {IDEA: 15 * 60, BUILD: 2 * 60 * 60, REVISE: 60 * 60, CHECK: 60 * 60}
MAX_SAID = 1_500
WAIT = "Something is still running. Wait until it is done."
# The view also depends on the code, which this doesn't watch. So read again at times.
KEEP_SECONDS = 30
_PLACEHOLDER = re.compile(r"^\{(\w+)\}$")
_COLOR = re.compile(r"\x1b\[[0-9;]*m")
_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/geist.woff2": ("geist.woff2", "font/woff2"),
}
_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "font-src 'self'; connect-src 'self'; img-src data:; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


class Refused(Exception):
    """A request that can't be done. The message is for the person."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _stamp(entry: dict[str, Any]) -> str:
    """Return a mark that changes when anything the person sees about it does."""

    text = json.dumps(entry, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _entries(view: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield everything in the view that can carry actions."""

    for part in ("requirements", "other_work", "findings"):
        yield from view[part]


def fill(command: list[str], values: dict[str, str]) -> list[str]:
    """Put the values in the command, each joined to its option with `=`.

    Joined, a value that starts with a dash can't become another option.
    """

    filled: list[str] = []
    for part in command:
        if not (match := _PLACEHOLDER.match(part)):
            filled.append(part)
        elif not filled or not filled[-1].startswith("--"):
            raise Refused(500, "This action can't be filled in safely.")
        else:
            filled[-1] += f"={values[match[1]]}"
    return filled


def end_tree(process: subprocess.Popen) -> None:
    """End a command and everything it started, such as an agent."""

    if process.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return
    # It leads its own process group, because it was started in a new session.
    for number, patience in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
        try:
            os.killpg(process.pid, number)
            process.wait(patience)
        except ProcessLookupError:
            return
        except subprocess.TimeoutExpired:
            continue


class Project:
    """One project folder that the page shows."""

    def __init__(
        self,
        root: Path,
        *,
        read_only: bool = False,
        sample: bool = False,
        agent: str | None = None,
    ):
        self.root = root.resolve()
        self.read_only = read_only
        # The runtime that jobs use here. Without one, the page starts no agent.
        self.agent = None if read_only else agent
        self.job: dict[str, Any] | None = None
        self._process: subprocess.Popen | None = None
        self._stopped = False
        self.sample = sample
        self._lock = threading.RLock()
        self._kept: tuple[Any, float, dict[str, Any]] | None = None

    def _files(self) -> Any:
        folder = self.root / WORKSPACE_DIR
        paths = [
            *folder.glob("*.yaml"),
            *folder.glob("*.json"),
            *folder.glob("changes/decisions.json"),
            *folder.glob("inbox/findings/*.md"),
        ]
        found = []
        for path in sorted(paths):
            try:
                found_at = path.stat()
            except FileNotFoundError:
                continue
            found.append((path.name, found_at.st_mtime_ns, found_at.st_size))
        return found

    def view(self) -> dict[str, Any]:
        """Return the project view, with what the page may do with each entry."""

        with self._lock:
            files = self._files()
            now = time.monotonic()
            if self._kept and self._kept[0] == files:
                if now - self._kept[1] < KEEP_SECONDS:
                    return self._kept[2]
            view = project_view(self.root)
            for entry in _entries(view):
                entry["actions"] = [
                    action
                    for action in entry["actions"]
                    if action["id"] in OFFERED and not self.read_only
                ]
                entry["stamp"] = _stamp(entry)
            # The person who started the server chose the agent, or chose none.
            unset = missing_runtime(str(self.root))
            view["notices"] = [n for n in view["notices"] if n != unset]
            view["read_only"] = self.read_only
            view["sample"] = self.sample
            self._kept = (files, now, view)
            return view

    def shown(self) -> dict[str, Any]:
        """Return the view with what an agent is doing now."""

        return {**self.view(), "agent": self.agent is not None, "job": self.job}

    def _busy(self, *kinds: str) -> bool:
        return bool(
            self.job and self.job["state"] == "running" and self.job["kind"] in kinds
        )

    def start(self, kind: str, words: str = "") -> None:
        """Start an agent that drafts, builds or rewrites a requirement."""

        if self.agent is None:
            raise Refused(403, "This page may not start an agent here.")
        words = words.strip() if isinstance(words, str) else ""
        if kind == IDEA and not words:
            raise Refused(400, "Say what you want first.")
        if len(words) > MAX_VALUE or "\0" in words:
            raise Refused(400, "That is too long.")
        command = ["revise" if kind == REVISE else "apply"]
        if kind == IDEA:
            command = ["propose", "--format", "json", "--", words]
        self._begin(kind, command, words=words)

    def _begin(
        self,
        kind: str,
        command: list[str],
        *,
        words: str = "",
        requirement: dict[str, Any] | None = None,
    ) -> None:
        """Run a command that takes long, beside the page and one at a time."""

        with self._lock:
            if self._busy(*JOBS):
                raise Refused(409, WAIT)
            job = {
                "id": secrets.token_hex(8),
                "kind": kind,
                "state": "running",
                "words": words,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "said": None,
                "requirement": requirement,
            }
            self.job, self._process, self._stopped = job, None, False
        threading.Thread(target=self._work, args=(job, command), daemon=True).start()

    def _work(self, job: dict[str, Any], command: list[str]) -> None:
        """Run the command to its end, and keep what came of it."""

        state, said, requirement = "failed", None, job["requirement"]
        env = dict(os.environ)
        if self.agent:
            env[RUNTIME_ENV] = self.agent
        before = self._in_progress()
        try:
            process = subprocess.Popen(
                [sys.executable, "-X", "utf8", "-m", "aio_agentic_sdlc.cli", *command],
                cwd=self.root,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                start_new_session=sys.platform != "win32",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            with self._lock:
                self._process = process
                if self._stopped:  # before there was anything to stop
                    end_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=JOB_SECONDS[job["kind"]])
            except subprocess.TimeoutExpired:
                end_tree(process)
                process.communicate()
                raise
            output = _COLOR.sub("", stdout).strip()
            if process.returncode:
                said = _COLOR.sub("", stderr).strip() or output
            else:
                state = "done"
                if job["kind"] == IDEA:
                    requirement = json.loads(output.splitlines()[-1])
                elif job["kind"] == BUILD:
                    # What `apply` says itself comes after the agent's own words.
                    last = output.splitlines()[-1] if output else ""
                    said = last if last.startswith("Apply completed") else None
        except subprocess.TimeoutExpired:
            said = "It took too long, so it was stopped."
        except Exception as error:  # a job that ends must never look like it runs
            state, said = "failed", f"{type(error).__name__}: {error}"
        with self._lock:
            self._process = None
            if self._stopped and state == "failed":
                state, said = "stopped", None
            if job["kind"] == BUILD and state != "done":
                # The build was cut short, so nobody works on its task any more.
                for name in self._in_progress() - before:
                    try:
                        self._run(["aio-sdlc", "status", name, "New"])
                    except Refused as error:
                        said = f"{said or ''}\n{error}".strip()
            self._kept = None
            said = said[-MAX_SAID:] if said else None
            self.job = {
                **job,
                "state": state,
                "said": said,
                "requirement": requirement,
            }

    def _in_progress(self) -> set[str]:
        """Return the names of the tasks that an agent is marked as building."""

        items = (load_backlog(self.root) or {}).get("nodes") or {}
        return {n for n, item in items.items() if item.get("status") == "In Progress"}

    def stop(self, job_id: Any) -> None:
        """Stop what is running now, if it is still what the person saw."""

        with self._lock:
            if not self._busy(*JOBS) or self.job["id"] != job_id:
                raise Refused(409, "That isn't running any more.")
            self._stopped = True
            process = self._process
        if process is None:  # it hasn't started yet, and won't get far
            return
        end_tree(process)
        for _ in range(100):  # so that the page shows how it ended
            if not self._busy(*JOBS):
                return
            time.sleep(0.1)

    def _run(self, command: list[str]) -> str:
        program, *arguments = command
        module = f"aio_agentic_sdlc.{MODULES[program]}"
        try:
            done = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", module, *arguments],
                cwd=self.root,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=COMMAND_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise Refused(504, "This took too long, so it was stopped.") from None
        finally:
            self._kept = None
        if done.returncode:
            said = _COLOR.sub("", done.stderr or done.stdout).strip()
            raise Refused(422, said or "The command failed without saying why.")
        return done.stdout

    def _find(self, request: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return the entry and its action, if the person still sees the entry as it is now."""

        if self.read_only:
            raise Refused(
                403, "This project is only shown here. Nothing can change it."
            )
        view = self.view()
        for entry in _entries(view):
            if entry["stamp"] != request.get("stamp"):
                continue
            for action in entry["actions"]:
                if action["command"] == request.get("command"):
                    return entry, action
        raise Refused(409, "This changed while you were looking. Check it again.")

    def act(self, request: dict[str, Any], person: str) -> dict[str, Any]:
        """Run one action of the view with the person's values."""

        given = request.get("values") or {}
        if not isinstance(given, dict):
            raise Refused(400, "The values are not readable.")
        with self._lock:
            if self._busy(BUILD, REVISE, CHECK):
                # A build is checked for approvals that change meanwhile. A revision
                # or a check must not meet an answer to the version before it.
                raise Refused(409, WAIT)
            entry, action = self._find(request)
            values = {**given, "person": person}
            for name in action["needs"]:
                value = values.get(name)
                if not isinstance(value, str) or not value.strip():
                    raise Refused(400, "Something is missing from your answer.")
                if len(value) > MAX_VALUE or "\0" in value:
                    raise Refused(400, "Your answer is too long.")
            command = fill(action["command"], values)
            if action["id"] == "review_mapping":
                return {"candidates": self._candidates(command)}
            if action["id"] == "confirm_built":
                # It runs the project's own tests, which can take minutes.
                about = {"id": entry["id"], "name": entry["name"]}
                self._begin(CHECK, command[1:], requirement=about)
                return {"view": self.shown()}
            self._run(command)
            if action["id"] == "approve_mapping":
                # The link is in the code now, so the code has to be read again.
                name = self.view()["project"]["name"]
                self._run(
                    ["dag-tool", "generate-reality", "--dir", "."]
                    + [f"--system={name}", "--output", REALITY_DAG_FILE]
                )
            return {"view": self.shown()}

    def _candidates(self, command: list[str]) -> list[dict[str, Any]]:
        """Return the code a person can link, as the mapping review shows it."""

        review = json.loads(self._run([*command, "--format", "json"]))
        # More than one match, or none, needs a choice this page can't show.
        if len(review["candidates"]) != 1 or not review["approval"]["supported"]:
            return []
        found = review["candidates"][0]
        code = review["decision_brief"]["implementation"]
        return [
            {
                "candidate": found["reality"]["id"],
                "digest": review["evidence_digest"],
                "name": code["symbol"],
                "location": code["location"],
                "description": code["docstring"],
            }
        ]

    def write_sample(self) -> None:
        """Write the sample, and drop the one that is there."""

        if not self.sample:
            raise Refused(403, "Only the sample can be started again.")
        with self._lock:
            if self._busy(*JOBS):
                raise Refused(409, WAIT)
            self.job = None
            self.root.mkdir(parents=True, exist_ok=True)
            there = list(self.root.iterdir())
            if there and not (self.root / MARKER).is_file():
                raise Refused(409, f"{self.root} holds something else than the sample.")
            # Git writes its objects read-only, and Windows doesn't delete such files.
            for folder, _, names in os.walk(self.root / ".git"):
                for name in names:
                    os.chmod(os.path.join(folder, name), stat.S_IREAD | stat.S_IWRITE)
            # The marker goes last, so a stop halfway can be repeated.
            for path in sorted(there, key=lambda p: p.name == MARKER):
                shutil.rmtree(path) if path.is_dir() else path.unlink()
            done = subprocess.run(
                [sys.executable, "-X", "utf8", "-m", "aio_agentic_sdlc.ui_sample"],
                cwd=self.root,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self._kept = None
            if done.returncode:
                raise Refused(500, f"The sample wasn't written. {done.stderr.strip()}")


def _decoded(value: str) -> str:
    """Return a header that Tailscale may have encoded, as text."""

    try:
        return str(make_header(decode_header(value)))
    except (HeaderParseError, LookupError, UnicodeError):
        return value


class Access:
    """Who may use the page, and under which name their answers are recorded."""

    def __init__(
        self,
        *,
        person: str | None = None,
        tailnet_host: str | None = None,
        tailnet_user: str | None = None,
    ):
        if bool(tailnet_host) != bool(tailnet_user):
            raise ValueError("give both --tailnet-host and --tailnet-user, or neither")
        # The name is written to the project's files, so an address is refused.
        self.person = person_name(person) if person else None
        self.tailnet_host = (tailnet_host or "").rstrip(".").casefold()
        self.tailnet_user = (tailnet_user or "").casefold()

    def who(self, headers: Any) -> str:
        """Return the person's name, or refuse the request."""

        host = (headers.get("Host") or "").rpartition(":")
        name = (host[0] or host[2]).rstrip(".").casefold()
        forwarded = headers.get("X-Forwarded-For") or any(
            key.casefold().startswith("tailscale-") for key in headers.keys()
        )
        if name in LOCAL_HOSTS and not forwarded:
            return self.person or getpass.getuser()
        if not self.tailnet_host or name != self.tailnet_host:
            raise Refused(403, "This address isn't allowed.")
        login = _decoded(headers.get("Tailscale-User-Login") or "").casefold()
        if headers.get("Tailscale-Funnel-Request") or login != self.tailnet_user:
            raise Refused(403, "This Tailscale user isn't allowed.")
        shown = _decoded(headers.get("Tailscale-User-Name") or "").strip()
        try:
            if self.person or shown:
                return self.person or person_name(shown)
        except PersonNameError:
            pass
        raise Refused(
            403, "Start the page with --person to say whose answers these are."
        )


class _Handler(BaseHTTPRequestHandler):
    server: "UiServer"
    protocol_version = "HTTP/1.1"
    timeout = 30
    all_read = False

    def log_message(self, *_args: Any) -> None:
        """Log nothing: without a console there is nowhere to write it."""

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", _POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if not self.all_read:  # the rest would be taken for the next request
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def _answer(self, handle: Any) -> None:
        try:
            person = self.server.access.who(self.headers)
            result = handle(person)
            if isinstance(result, tuple):
                self._send(200, *result)
                return
            status = 200
        except Refused as error:
            status, result = error.status, {"error": str(error)}
        except Exception as error:  # the page shows it, and the server goes on
            status, result = 500, {"error": f"{type(error).__name__}: {error}"}
        self._send(status, json.dumps(result).encode("utf-8"), "application/json")

    def do_GET(self) -> None:
        sent = self.headers.get("Content-Length"), self.headers.get("Transfer-Encoding")
        self.all_read = sent == (None, None)
        self._answer(self._get)

    def do_POST(self) -> None:
        # Read all of it before any refusal, so that the connection can stay open: on
        # Windows an answer can get lost when the connection closes right after it.
        length = self.headers.get("Content-Length") or ""
        self.all_read = (
            re.fullmatch(r"[0-9]{1,9}", length) is not None
            and int(length) <= MAX_BODY
            and self.headers.get("Transfer-Encoding") is None
        )
        body = self.rfile.read(int(length)) if self.all_read else b""
        self._answer(lambda person: self._post(person, body))

    def _get(self, person: str) -> Any:
        if self.path in _FILES:
            name, content_type = _FILES[self.path]
            folder = importlib.resources.files("aio_agentic_sdlc").joinpath("ui")
            return folder.joinpath(name).read_bytes(), content_type
        if self.path == "/api/projects":
            shown = []
            for project in self.server.projects:
                view = project.view()
                shown.append(
                    {
                        "name": view["project"]["name"],
                        "needs_you": view["summary"]["needs_you"],
                        "read_only": project.read_only,
                        "sample": project.sample,
                    }
                )
            return {"projects": shown, "person": person}
        if match := re.fullmatch(r"/api/view/(\d{1,3})", self.path):
            return self._project(int(match[1])).shown()
        raise Refused(404, "There is nothing here.")

    def _project(self, number: Any) -> Project:
        if isinstance(number, int) and 0 <= number < len(self.server.projects):
            return self.server.projects[number]
        raise Refused(404, "This project isn't shown here.")

    def _post(self, person: str, body: bytes) -> Any:
        # Another site can't send this header or this type without being let in.
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        own = origin is None or origin.partition("://")[2] == host
        kind = (self.headers.get("Content-Type") or "").partition(";")[0]
        if not own or kind != "application/json" or not self.headers.get("X-Aio-Sdlc"):
            raise Refused(403, "This request didn't come from the page.")
        try:
            request = json.loads(body)
            if not isinstance(request, dict):
                raise ValueError
        except ValueError:
            raise Refused(400, "This request isn't readable.") from None
        project = self._project(request.get("project"))
        if self.path == "/api/act":
            return project.act(request, person)
        if self.path == "/api/reset":
            project.write_sample()
            return {"view": project.shown()}
        if self.path == "/api/propose":
            project.start(IDEA, request.get("words"))
            return {"view": project.shown()}
        if self.path in ("/api/build", "/api/revise"):
            project.start(BUILD if self.path == "/api/build" else REVISE)
            return {"view": project.shown()}
        if self.path == "/api/stop":
            project.stop(request.get("job"))
            return {"view": project.shown()}
        raise Refused(404, "There is nothing here.")


class UiServer(ThreadingHTTPServer):
    """The page for some projects. It listens on this computer only."""

    daemon_threads = True
    # On Windows, reuse would let a second server take the same port unseen.
    allow_reuse_address = sys.platform != "win32"

    def __init__(self, projects: list[Project], access: Access, port: int):
        self.projects = projects
        self.access = access
        super().__init__((LISTEN_ON, port), _Handler)


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-31T01:55:28.548024+00:00","approved_by":"Felix","candidate_reality_id":"8c34d223-0734-5d19-8fb0-0ff64338286e","evidence_digest":"668ae343b8e3665b23d42799bd0b076bdb9eacc64c3d88ad12bf07ec690f4352","intent_id":"7b0f1c52-6f0a-4b9e-9d55-2c1e64c0a8d1","rationale":"serve_ui builds the server that shows the projects and records the answers; the rest of its module works out its parts. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/ui_server.py","source_sha256":"43583661676eba87f9a78025a94f05b31488c3b0ad8480cfb3722547da897e23","symbol_kind":"function","symbol_name":"serve_ui","symbol_sha256":"c6b0f755d5608552d1912763e22d1a2300197c87fd114c6498fdf71cd4dc00b5"}
# aio-sdlc-node: 7b0f1c52-6f0a-4b9e-9d55-2c1e64c0a8d1
def serve_ui(
    *,
    projects: list[str],
    read_only: list[str] = (),
    sample: str | None = None,
    agent: str | None = None,
    port: int = DEFAULT_PORT,
    person: str | None = None,
    tailnet_host: str | None = None,
    tailnet_user: str | None = None,
) -> UiServer:
    """Return a server that shows these projects and records a person's answers."""

    access = Access(person=person, tailnet_host=tailnet_host, tailnet_user=tailnet_user)
    shown = []
    if sample:
        shown.append(Project(Path(sample), sample=True, agent=agent))
        if not (shown[0].root / WORKSPACE_DIR).is_dir():
            try:
                shown[0].write_sample()
            except Refused as error:
                raise ValueError(str(error)) from None
    for folders, fixed in ((projects, False), (read_only, True)):
        for folder in folders:
            root = Path(folder)
            if not (root / WORKSPACE_DIR).is_dir():
                raise ValueError(
                    f"{folder} doesn't use the framework yet. Run `aio-sdlc setup` "
                    "there first."
                )
            shown.append(Project(root, read_only=fixed, agent=agent))
    return UiServer(shown, access, port)
