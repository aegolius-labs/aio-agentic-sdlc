"""Usage Evidence: how the framework is used in a project that opted in.

Implements the organization's usage evidence contract, which every kit shares:
https://github.com/aegolius-labs/.github/blob/main/docs/usage-evidence.md

Nothing is recorded in a project that has not run `aio-sdlc usage enable`. The
record is a local file with command names, outcomes and versions, and nothing
from the project. It leaves the machine only when a person posts it, or through
`aio-sdlc usage publish` to a repository that the owner authorized in the config.

Usage is evidence about the framework as a product. It never becomes intent or work.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from aio_agentic_sdlc import __version__

USAGE_DIR = ".aegolius-usage"
CONFIG_FILE = f"{USAGE_DIR}/config.json"
EVENTS_FILE = f"{USAGE_DIR}/events.jsonl"
FEEDBACK_FILE = f"{USAGE_DIR}/feedback.jsonl"
KIT = "aio-agentic-sdlc"
HOST_ENV = "AEGOLIUS_USAGE_HOST"
INITIATOR_ENV = "AEGOLIUS_USAGE_INITIATED_BY"
RUN_ID_ENV = "AEGOLIUS_USAGE_RUN_ID"
MIN_REPORTED_COUNT = 5

HOSTS = ("claude-code", "codex", "antigravity", "unknown")
INITIATORS = ("person", "agent", "unknown")
VERDICTS = ("helped", "neutral", "got_in_the_way")
SOURCES = ("agent-judgment", "person")

_RUN_ID = r"^r-[0-9a-f]{12}$"
_PROCESS_RUN_ID = f"r-{secrets.token_hex(6)}"
# What a friction phrase never holds, because it would come from the project.
_PROJECT_DATA = (
    re.compile(r"[A-Za-z]:[\\/]"),  # Windows path
    re.compile(r"(^|[\s(])[~.]?/[\w.-]"),  # Unix path
    re.compile(r"\w[\\/]\w+\.\w{1,5}\b"),  # relative path to a file
    re.compile(r"\b[\w.-]+\.(py|js|ts|json|md|ya?ml|toml|txt|cfg)\b", re.I),
    re.compile(r"[a-z][a-z0-9+.-]*://|\bwww\.", re.I),  # URL
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),  # email address
    re.compile(r"\b(gh[pousr]_|github_pat_|sk-|xox[abp]-|AKIA)[\w-]{6,}"),
    re.compile(r"\b[A-Fa-f0-9]{32,}\b|\b[A-Za-z0-9+/_-]{40,}\b"),  # hash or token
)


class UsageError(ValueError):
    """A usage command or record breaks the contract."""


def _no_project_data(phrase: str) -> str:
    if any(pattern.search(phrase) for pattern in _PROJECT_DATA):
        raise ValueError(
            "a friction phrase looks like a path, URL, email address or secret. "
            "Describe the friction without project data."
        )
    return phrase


Timestamp = Annotated[
    str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
]
KitName = Literal[
    "aio-agentic-sdlc",
    "agentic-backlog-kit",
    "agentic-qa-kit",
    "agentic-product-playbook",
]
Friction = Annotated[
    str, Field(min_length=1, max_length=80), AfterValidator(_no_project_data)
]


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Publish(_Record):
    repository: str = Field(pattern=r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
    authorized_by: str = Field(pattern=r"\S")
    authorized_at: Timestamp


class UsageConfig(_Record):
    schema_: Literal["aegolius-usage-config/v1"] = Field(alias="schema")
    enabled: bool
    enabled_at: Timestamp
    project_id: str = Field(pattern=r"^u-[0-9a-f]{12}$")
    publish: Publish | None


class UsageEvent(_Record):
    schema_: Literal["aegolius-usage-event/v1"] = Field(alias="schema")
    ts: Timestamp
    kit: KitName
    kit_version: str = Field(min_length=1, max_length=64)
    command: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    outcome: Literal["ok", "refused", "error"]
    error_class: Annotated[str, Field(pattern=r"^[A-Za-z]\w{0,63}$")] | None
    host: Literal["claude-code", "codex", "antigravity", "unknown"]
    initiated_by: Literal["person", "agent", "unknown"]
    run_id: str = Field(pattern=_RUN_ID)


class UsageFeedback(_Record):
    schema_: Literal["aegolius-usage-feedback/v1"] = Field(alias="schema")
    ts: Timestamp
    kit: KitName
    run_id: Annotated[str, Field(pattern=_RUN_ID)] | None
    source: Literal["agent-judgment", "person"]
    verdict: Literal["helped", "neutral", "got_in_the_way"]
    friction: Annotated[list[Friction], Field(max_length=5)]


Model = TypeVar("Model", bound=_Record)


def _parse(model: type[Model], data: Any) -> Model:
    """Validate a record. The error names the fields and never repeats a value."""

    try:
        return model.model_validate(data)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'record'}: {e['msg']}"
            for e in error.errors(include_input=False, include_url=False)
        )
        raise UsageError(f"{model.__name__} is not valid. {problems}") from None


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file(root: str | Path, relative: str) -> Path:
    """Return a file in the usage folder. A link could lead out of the project."""

    path = Path(root) / relative
    if path.parent.is_symlink() or path.is_symlink():
        raise UsageError(f"{relative} goes through a symbolic link")
    return path


def load_usage_config(root: str | Path = ".") -> UsageConfig | None:
    path = _file(root, CONFIG_FILE)
    if not path.is_file():
        return None
    return _parse(UsageConfig, json.loads(path.read_text(encoding="utf-8")))


def _save(root: str | Path, config: UsageConfig) -> None:
    path = _file(root, CONFIG_FILE)
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_name(".config.json.tmp")
    temporary.write_text(
        config.model_dump_json(by_alias=True, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _ignore_folder(root: str | Path) -> None:
    """Keep the record out of Git, without rewriting the project's own lines."""

    path = Path(root) / ".gitignore"
    existing = path.read_bytes() if path.is_file() else b""
    names = {line.strip().strip(b"/") for line in existing.splitlines()}
    if USAGE_DIR.encode() in names:
        return
    separator = b"" if not existing or existing.endswith(b"\n") else b"\n"
    with path.open("ab") as stream:
        stream.write(separator + USAGE_DIR.encode() + b"/\n")


def enable(root: str | Path = ".") -> UsageConfig:
    """Opt one project in. Running it again changes nothing."""

    config = load_usage_config(root)
    if config is None:
        config = _parse(
            UsageConfig,
            {
                "schema": "aegolius-usage-config/v1",
                "enabled": True,
                "enabled_at": _now(),
                "project_id": f"u-{secrets.token_hex(6)}",
                "publish": None,
            },
        )
        _save(root, config)
    elif not config.enabled:
        config = config.model_copy(update={"enabled": True, "enabled_at": _now()})
        _save(root, config)
    _ignore_folder(root)
    return config


def disable(root: str | Path = ".") -> None:
    """Stop recording, and keep what exists."""

    config = load_usage_config(root)
    if config is not None and config.enabled:
        _save(root, config.model_copy(update={"enabled": False}))


def purge(root: str | Path = ".") -> bool:
    """Delete the usage folder. Returns whether there was one."""

    folder = _file(root, CONFIG_FILE).parent
    if not folder.exists():
        return False
    shutil.rmtree(folder)
    return True


def _append(path: Path, record: _Record) -> None:
    line = json.dumps(
        record.model_dump(by_alias=True), sort_keys=True, separators=(",", ":")
    )
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(line + "\n")


def _from_environment(name: str, allowed: tuple[str, ...]) -> str | None:
    value = os.environ.get(name)
    return value if value in allowed else None


def _host() -> str:
    """The host, only from a signal that a host or its configuration sets."""

    named = _from_environment(HOST_ENV, HOSTS)
    if named is None and os.environ.get("CLAUDECODE") == "1":
        return "claude-code"
    return named or "unknown"


def _run_id() -> str:
    value = os.environ.get(RUN_ID_ENV, "")
    return value if re.match(_RUN_ID, value) else _PROCESS_RUN_ID


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-30T15:16:28.373703+00:00","approved_by":"Felix","candidate_reality_id":"03c87913-0c58-5eed-8dbd-2438d0133ee0","evidence_digest":"f5fddb8d37f7f29a3652cb8da254b050d7c4f7cb020010ced456064953aef895","intent_id":"2ad66d30-77c4-4fec-bcb6-8134ff314efe","rationale":"record_event writes the one event that each command and tool call leaves; the rest of its module manages that record. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/usage_evidence.py","source_sha256":"9da4ee7321067de78add8a2023ae1ee1572d0335787c8b37b3c8ae06fa9bb625","symbol_kind":"function","symbol_name":"record_event","symbol_sha256":"2966103c391b5ddb82e51913dbbf2c4a83f0f465d3673445f82ca06d1771753b"}
# aio-sdlc-node: 2ad66d30-77c4-4fec-bcb6-8134ff314efe
def record_event(
    command: str,
    outcome: str,
    error_class: str | None = None,
    *,
    root: str | Path = ".",
) -> None:
    """Append one event if the project opted in. It never fails a command."""

    try:
        config = load_usage_config(root)
        if config is None or not config.enabled:
            return
        event = _parse(
            UsageEvent,
            {
                "schema": "aegolius-usage-event/v1",
                "ts": _now(),
                "kit": KIT,
                "kit_version": __version__,
                "command": command,
                "outcome": outcome,
                "error_class": error_class,
                "host": _host(),
                "initiated_by": _from_environment(INITIATOR_ENV, INITIATORS)
                or "unknown",
                "run_id": _run_id(),
            },
        )
        _append(_file(root, EVENTS_FILE), event)
    except (OSError, ValueError):
        return


def _outcome(error: BaseException) -> tuple[str, str | None]:
    """Read a command's outcome from how it ended.

    Commands print a problem and exit, so what went wrong is the error that was
    being handled at the exit. A bad value is a refusal, anything else an error.
    """

    cause: BaseException | None = error
    if isinstance(error, SystemExit):
        if not error.code:
            return "ok", None
        cause = error.__context__
        # Click turns a command's own error into one of its own.
        if cause is not None and type(cause).__module__.startswith("click"):
            cause = cause.__context__ or cause
    if cause is None:
        return "refused", None
    refused = isinstance(cause, ValueError) or type(cause).__module__.startswith(
        ("click", "argparse")
    )
    return ("refused" if refused else "error"), type(cause).__name__.lstrip("_")


@contextmanager
def recorded(command: str | None, root: str | Path = ".") -> Iterator[None]:
    """Record how the command inside ends. `None` is not a known command."""

    try:
        yield
    except BaseException as error:
        if command is not None:
            record_event(command, *_outcome(error), root=root)
        raise
    if command is not None:
        record_event(command, "ok", root=root)


def add_feedback(
    verdict: str, *, source: str, friction: Iterable[str] = (), root: str | Path = "."
) -> None:
    """Append one note on whether the framework helped."""

    config = load_usage_config(root)
    if config is None or not config.enabled:
        raise UsageError(
            "This project doesn't record usage. A person turns it on with "
            "`aio-sdlc usage enable`."
        )
    note = _parse(
        UsageFeedback,
        {
            "schema": "aegolius-usage-feedback/v1",
            "ts": _now(),
            "kit": KIT,
            "run_id": _run_id(),
            "source": source,
            "verdict": verdict,
            "friction": [phrase.strip() for phrase in friction],
        },
    )
    _append(_file(root, FEEDBACK_FILE), note)


def _read(path: Path, model: type[Model]) -> tuple[list[Model], int]:
    found, rejected = [], 0
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                found.append(_parse(model, json.loads(line)))
            except ValueError:
                rejected += 1
    return found, rejected


def _counts(values: Iterable[str]) -> dict[str, int | str]:
    """Count values. A small count is withheld, so that no one is singled out."""

    return {
        key: count if count >= MIN_REPORTED_COUNT else f"<{MIN_REPORTED_COUNT}"
        for key, count in sorted(Counter(values).items())
    }


def build_usage_report(roots: Iterable[str | Path]) -> dict[str, Any]:
    """Summarize the usage of every kit in one or more projects."""

    events: list[UsageEvent] = []
    notes: list[UsageFeedback] = []
    projects = rejected = 0
    for root in roots:
        if not _file(root, CONFIG_FILE).parent.is_dir():
            continue
        projects += 1
        found, bad = _read(_file(root, EVENTS_FILE), UsageEvent)
        events += found
        given, unread = _read(_file(root, FEEDBACK_FILE), UsageFeedback)
        notes += given
        rejected += bad + unread
    times = sorted(record.ts for record in [*events, *notes])
    friction = Counter(phrase for note in notes for phrase in note.friction)
    shown = len(events) >= MIN_REPORTED_COUNT
    return {
        "schema": "aegolius-usage-report/v1",
        "projects": projects,
        "period": {"from": times[0], "to": times[-1]} if times else None,
        "events": len(events),
        "by_kit": _counts(e.kit for e in events),
        "by_command": _counts(f"{e.kit} {e.command}" for e in events),
        "by_outcome": _counts(e.outcome for e in events),
        "by_host": _counts(e.host for e in events),
        "by_initiator": _counts(e.initiated_by for e in events),
        "ok_rate": {
            "numerator": sum(e.outcome == "ok" for e in events) if shown else None,
            "denominator": len(events) if shown else None,
            "withheld": not shown,
        },
        "feedback": {
            source: _counts(n.verdict for n in notes if n.source == source)
            for source in SOURCES
        },
        "friction": {
            phrase: count
            for phrase, count in sorted(friction.items())
            if count >= MIN_REPORTED_COUNT
        },
        "friction_withheld": sum(c < MIN_REPORTED_COUNT for c in friction.values()),
        "rejected_lines": rejected,
    }


def render_usage_report(report: dict[str, Any]) -> str:
    """Render the summary as Markdown that a person can post."""

    period, rate = report["period"], report["ok_rate"]
    few = f"fewer than {MIN_REPORTED_COUNT} events"
    lines = [
        "## Kit usage summary",
        "",
        f"Projects: {report['projects']}. Events: {report['events']}."
        + (f" Period: {period['from']} to {period['to']}." if period else ""),
        "",
        "Commands that finished ok: "
        + (
            f"withheld ({few})."
            if rate["withheld"]
            else f"{rate['numerator']} of {rate['denominator']}."
        ),
    ]
    for title, counts in (
        ("By kit", report["by_kit"]),
        ("By command", report["by_command"]),
        ("By outcome", report["by_outcome"]),
        ("By host", report["by_host"]),
        ("By initiator (self-reported)", report["by_initiator"]),
        ("Feedback from people", report["feedback"]["person"]),
        (
            "Feedback by agent judgment (a model's opinion, not user evidence)",
            report["feedback"]["agent-judgment"],
        ),
        ("Friction phrases", report["friction"]),
    ):
        if counts:
            lines += ["", f"### {title}", "", "| Value | Count |", "| --- | --- |"]
            lines += [f"| {key} | {count} |" for key, count in counts.items()]
    if report["friction_withheld"]:
        lines += ["", f"Rarer friction phrases withheld: {report['friction_withheld']}"]
    return "\n".join(lines) + "\n"


def _gh(method: str, path: str, body: dict[str, str] | None = None) -> Any:
    """Call the GitHub API through the person's own signed-in `gh`."""

    command = shutil.which("gh")
    if command is None:
        raise UsageError("Posting needs the GitHub CLI, `gh`, signed in.")
    result = subprocess.run(
        [command, "api", "--method", method, path, *(["--input", "-"] if body else [])],
        input=json.dumps(body) if body else "",
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(f"GitHub refused the request: {result.stderr.strip()}")
    return json.loads(result.stdout)


def publish(
    root: str | Path = ".", call: Callable[..., Any] | None = None
) -> dict[str, Any]:
    """Post this project's summary where its owner authorized it."""

    call = call or _gh
    config = load_usage_config(root)
    if config is None or config.publish is None:
        raise UsageError(
            "Posting needs the owner's recorded authorization. The project's owner "
            f"adds `publish` to {CONFIG_FILE} themselves."
        )
    issues = f"repos/{config.publish.repository}/issues"
    number = None
    page = 1
    while number is None:
        listed = call("GET", f"{issues}?state=all&per_page=100&page={page}")
        number = next(
            (
                issue["number"]
                for issue in listed
                if issue["title"] == config.project_id and "pull_request" not in issue
            ),
            None,
        )
        if len(listed) < 100:
            break
        page += 1
    if number is None:
        body = "Usage summaries for one project that opted in."
        number = call("POST", issues, {"title": config.project_id, "body": body})[
            "number"
        ]
    summary = render_usage_report(build_usage_report([root]))
    comment = call("POST", f"{issues}/{number}/comments", {"body": summary})
    return {"issue": number, "url": comment["html_url"]}
