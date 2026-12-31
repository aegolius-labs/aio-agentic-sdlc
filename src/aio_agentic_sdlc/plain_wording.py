"""Plain wording for a requirement, for a person who doesn't read the technical text.

The agent that writes a requirement also writes the wording. `aio-sdlc view` looks
it up, so showing it uses no model. Each entry is kept under the exact text it
rewords: when that text changes, the wording is no longer found, and the person
sees the original until someone rewords it again.

The wording has no authority. A person's approval covers the requirement, never
its paraphrase, so writing one needs no approval and changes no revision.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID

from filelock import FileLock
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from aio_agentic_sdlc.workspace import WORDING_FILE, _atomic_write, workspace_file_path

MAX_TITLE = 60
MAX_TEXT = 300
NOTICE_UNREADABLE = (
    f"The plain wording in {WORDING_FILE} can't be read, so the original text is shown."
)

_Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
# The states whose note is somebody's technical reason. The others are plain already.
_NOTED_STATES = ("set_aside", "rejected")


class _WordingFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    # GUID of the requirement -> original text -> plain wording.
    requirements: dict[UUID, dict[_Line, _Line]] = {}


# aio-sdlc-mapping-approval: {"approved_at":"2026-12-31T01:32:15.568523+00:00","approved_by":"Felix","candidate_reality_id":"ae21aae9-a51b-5c50-a2be-ea1f9ee06417","evidence_digest":"bc0a714df45beea09faf41025b64cfe9e53e41ccdcf4b43353c10a7c8a6bf4fd","intent_id":"b6abe93d-5d16-47c3-8e36-f1e80ff7457e","rationale":"PlainWording holds the wording and looks it up. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/plain_wording.py","source_sha256":"896e75ded050878f2590a9d5474dd3ed25e081a44a660fcd085e86921744edf3","symbol_kind":"class","symbol_name":"PlainWording","symbol_sha256":"7995290f5f02d7f91b43b3dad990105fbdccfd35e4c4b87131de140d13b9c076"}
# aio-sdlc-node: b6abe93d-5d16-47c3-8e36-f1e80ff7457e
class PlainWording:
    """The plain wording of a project's requirements."""

    def __init__(self, texts: dict[str, dict[str, str]], unreadable: bool = False):
        self.texts = texts
        self.unreadable = unreadable

    def of(self, intent_id: str, original: str | None) -> str | None:
        if original is None:
            return None
        return self.texts.get(intent_id, {}).get(original.strip())


def _load(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    stored = _WordingFile.model_validate_json(path.read_text(encoding="utf-8"))
    return {str(guid): texts for guid, texts in stored.requirements.items()}


def load_wording(root: str | Path) -> PlainWording:
    """Return the project's plain wording. A broken file never hides a requirement."""

    try:
        return PlainWording(_load(Path(root) / WORDING_FILE))
    except (OSError, UnicodeError, ValidationError):
        return PlainWording({}, unreadable=True)


def _originals(requirement: dict[str, Any]) -> list[str]:
    """Return every text of a requirement that a person reads, the name first."""

    texts = [
        requirement["name"],
        requirement["description"],
        *requirement["questions"],
        *(check["statement"] for check in requirement["checks"]),
    ]
    if requirement["state"] in _NOTED_STATES:
        texts.append(requirement["note"])
    return list(dict.fromkeys(t.strip() for t in texts if t and t.strip()))


def missing_wording(
    view: dict[str, Any], root: str | Path, intent_id: str | None = None
) -> dict[str, dict[str, str]]:
    """Return a form to fill in: each text without plain wording, with an empty value.

    Without an `intent_id`, rejected requirements are left out.
    """

    stored = _load(Path(root) / WORDING_FILE)
    wanted = str(UUID(intent_id)) if intent_id else None
    known = {r["id"]: r for r in view["requirements"]}
    if wanted and wanted not in known:
        raise ValueError(f"There is no requirement {wanted}.")
    form = {}
    for guid, requirement in known.items():
        if guid != wanted if wanted else requirement["state"] == "rejected":
            continue
        have = stored.get(guid, {})
        if empty := {t: "" for t in _originals(requirement) if t not in have}:
            form[guid] = empty
    return form


def _problems(
    requirement: dict[str, Any] | None, guid: str, texts: dict[str, str]
) -> list[str]:
    if requirement is None:
        return [f"There is no requirement {guid}."]
    current = _originals(requirement)
    problems = []
    for original, plain in texts.items():
        limit = MAX_TITLE if original == current[0] else MAX_TEXT
        if original not in current:
            problems.append(f'{guid} has no text "{original}". Copy it word for word.')
        elif "\n" in plain:
            problems.append(f'{guid}: the wording of "{original}" must be one line.')
        elif len(plain) > limit:
            problems.append(
                f'{guid}: the wording of "{original}" has {len(plain)} characters. '
                f"At most {limit} fit."
            )
    return problems


def set_wording(view: dict[str, Any], root: str | Path, payload: str) -> int:
    """Store a filled-in form and return how many texts it reworded.

    An empty value is skipped. Wording for a text that a named requirement no
    longer has is dropped. Nothing is stored if any entry has a problem.
    """

    form = json.loads(payload)
    if not isinstance(form, dict) or not all(
        isinstance(texts, dict) and all(isinstance(v, str) for v in texts.values())
        for texts in form.values()
    ):
        raise ValueError("Expected each requirement's GUID with its texts and wording.")
    filled = {
        str(UUID(guid)): {o.strip(): p.strip() for o, p in texts.items() if p.strip()}
        for guid, texts in form.items()
    }
    known = {r["id"]: r for r in view["requirements"]}
    problems = [
        problem
        for guid, texts in filled.items()
        for problem in _problems(known.get(guid), guid, texts)
    ]
    if problems:
        raise ValueError("\n".join(problems))
    path = workspace_file_path(root, WORDING_FILE)
    with FileLock(f"{path}.lock"):
        stored = _load(path)
        for guid, texts in filled.items():
            merged = stored.get(guid, {}) | texts
            stored[guid] = {
                o: merged[o] for o in _originals(known[guid]) if o in merged
            }
        document = {
            "schema_version": 1,
            "requirements": {g: stored[g] for g in sorted(stored) if stored[g]},
        }
        text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        _atomic_write(path, text.encode("utf-8"))
    return sum(map(len, filled.values()))
