"""Canonical source-marker parsing shared by Reality and mapping workflows."""

from __future__ import annotations

import ast
import codecs
import hashlib
import io
import json
import re
import tokenize
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import yaml

NODE_MARKER_PREFIX = "aio-sdlc-node:"
MAPPING_APPROVAL_PREFIX = "aio-sdlc-mapping-approval:"
MAX_MAPPING_RECEIPT_BYTES = 16 * 1024
NODE_MARKER_PATTERN = re.compile(
    r"^[ \t]*#\s*aio-sdlc-node:\s*([a-fA-F0-9-]+)\s*$",
    re.MULTILINE,
)
LINE_COMMENT_NODE_MARKER_PATTERN = re.compile(
    r"^[ \t]*//\s*aio-sdlc-node:\s*([a-fA-F0-9-]+)\s*$",
)
MAPPING_APPROVAL_PATTERN = re.compile(
    rb"^(?P<indent>[ \t]*)#\s*aio-sdlc-mapping-approval:\s*"
    rb"(?P<payload>\{.*\})[ \t]*(?P<newline>\r?\n)?$"
)
MAPPING_APPROVAL_CANDIDATE_PATTERN = re.compile(
    rb"^[ \t]*#\s*aio-sdlc-mapping-approval:"
)
LINE_COMMENT_MAPPING_APPROVAL_PATTERN = re.compile(
    rb"^(?P<indent>[ \t]*)//\s*aio-sdlc-mapping-approval:\s*"
    rb"(?P<payload>\{.*\})[ \t]*(?P<newline>\r?\n)?$"
)
LINE_COMMENT_MAPPING_APPROVAL_CANDIDATE_PATTERN = re.compile(
    rb"^[ \t]*//\s*aio-sdlc-mapping-approval:"
)
PYTHON = "python"
TYPESCRIPT = "typescript"
MARKDOWN = "markdown"
# JavaScript is read with the same parser and has the same comments.
JAVASCRIPT_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs")
TYPESCRIPT_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", *JAVASCRIPT_SUFFIXES)
MAPPABLE_SUFFIXES = (".py", *TYPESCRIPT_SUFFIXES)
AGENT_DIRECTORY = ".agents/agents/"
# A definition is part of a file; a module or an agent is the whole file.
WHOLE_FILE_KINDS = {"module", "agent"}
SYMBOL_KINDS = {"class", "function", *WHOLE_FILE_KINDS}
_DIGEST_PATTERN = re.compile(r"^[a-f0-9]{64}$")
_SCHEMA_ONE_FIELDS = {
    "schema_version",
    "intent_id",
    "candidate_reality_id",
    "source_path",
    "symbol_kind",
    "symbol_name",
    "source_sha256",
    "evidence_digest",
    "approved_by",
    "approved_at",
    "rationale",
}
_SCHEMA_TWO_FIELDS = {
    "schema_version",
    "intent_id",
    "candidate_reality_id",
    "source_path",
    "symbol_kind",
    "symbol_name",
    "source_sha256",
    "identity_approval",
    "maintenance_approval",
}
# Optional on both schemas. When present, the receipt binds to the mapped
# symbol's own source instead of the whole file (decided 2026-11-09), so an
# edit elsewhere in the file leaves it fresh.
SYMBOL_DIGEST_FIELD = "symbol_sha256"
_MAINTENANCE_APPROVAL_FIELDS = {
    "evidence_digest",
    "approved_by",
    "approved_at",
    "rationale",
    "supersedes_receipt_sha256",
}


class SourceMarkerError(ValueError):
    """Raised when a source identity annotation is malformed or ambiguous."""


@dataclass(frozen=True)
class MappingReceiptAnnotation:
    """One validated adjacent receipt-marker pair and its neutral source bytes."""

    receipt: dict[str, Any]
    receipt_sha256: str
    annotation_neutral_bytes: bytes
    receipt_line: int
    marker_line: int
    language: str = PYTHON


def uses_tsx_grammar(source_path: str) -> bool:
    """Whether a file is read with the TSX grammar.

    Any JavaScript file may hold JSX, and none holds the angle-bracket casts
    that the TSX grammar can't read.
    """

    return str(source_path).endswith((".tsx", *JAVASCRIPT_SUFFIXES))


def source_language(source_path: str) -> str:
    """Return the language whose comment syntax a mapped source file uses."""

    if str(source_path).endswith(TYPESCRIPT_SUFFIXES):
        return TYPESCRIPT
    return MARKDOWN if str(source_path).endswith(".md") else PYTHON


def is_mappable_source(source_path: str) -> bool:
    """Return whether a project-relative file can carry a mapping receipt."""

    return source_path.endswith(MAPPABLE_SUFFIXES) or (
        source_path.endswith(".md") and source_path.startswith(AGENT_DIRECTORY)
    )


def frontmatter_leading_comments(content: str) -> list[tuple[int, str]]:
    """Return (zero-based line, text) for the YAML comments that open an agent
    definition's frontmatter.

    Only the lines between the opening fence and the first key are read. There,
    `#` always starts a comment, so text inside a value never counts.
    """

    lines = content.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return []
    comments = []
    for index, line in enumerate(lines[1:], start=1):
        if not line.startswith("#"):
            break
        comments.append((index, line))
    return comments


def module_annotation_line(content: str) -> int:
    """Return the one-based line where a whole-file annotation can be inserted.

    A shebang and a Python encoding comment only work on the first lines, so
    they stay there.
    """

    lines = content.splitlines()
    index = 1 if lines and lines[0].startswith("#!") else 0
    if index < len(lines) and re.match(
        r"^[ \t\f]*#.*?coding[:=][ \t]*[-\w.]+", lines[index]
    ):
        index += 1
    return index + 1


def comment_prefix(language: str) -> str:
    return "//" if language == TYPESCRIPT else "#"


def _approval_pattern(language: str):
    if language == TYPESCRIPT:
        return LINE_COMMENT_MAPPING_APPROVAL_PATTERN
    return MAPPING_APPROVAL_PATTERN


def _marker_for(language: str, line: str) -> str | None:
    if language == TYPESCRIPT:
        return canonical_line_comment_marker(line)
    return canonical_node_marker(line)


def _typescript_comments(content: bytes, *, tsx: bool):
    """Return (zero-based line, text) for every real TypeScript comment."""

    from aio_agentic_sdlc.parsers.typescript_parser import parse_typescript

    try:
        tree = parse_typescript(content, tsx=tsx)
    except (ValueError, UnicodeDecodeError) as error:
        raise SourceMarkerError("mapping source cannot be parsed") from error
    comments = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "comment":
            comments.append((node.start_point.row, node.text.decode("utf-8")))
            continue
        stack.extend(node.children)
    return sorted(comments)


def _canonical_guid(value: Any, *, label: str) -> str:
    if not isinstance(value, str):
        raise SourceMarkerError(f"mapping receipt {label} must be a canonical UUID")
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError) as error:
        raise SourceMarkerError(
            f"mapping receipt {label} must be a canonical UUID"
        ) from error
    if value != canonical:
        raise SourceMarkerError(f"mapping receipt {label} must be a canonical UUID")
    return canonical


def _require_digest(value: Any, *, label: str) -> str:
    if not isinstance(value, str) or not _DIGEST_PATTERN.fullmatch(value):
        raise SourceMarkerError(f"mapping receipt {label} must be a SHA-256 digest")
    return value


def _require_text(value: Any, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SourceMarkerError(f"mapping receipt {label} must be non-empty text")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise SourceMarkerError(
            f"mapping receipt {label} must contain only Unicode scalar values"
        ) from error
    return value


def _require_timestamp(value: Any, *, label: str) -> str:
    text = _require_text(value, label=label)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise SourceMarkerError(
            f"mapping receipt {label} must be a valid ISO-8601 timestamp"
        ) from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SourceMarkerError(f"mapping receipt {label} must be timezone-aware")
    return text


def _strict_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SourceMarkerError(f"duplicate mapping receipt JSON key: {key}")
        result[key] = value
    return result


def split_byte_order_mark(content: bytes) -> tuple[bytes, bytes]:
    """Split off the mark that Windows editors may write before the first line."""

    if content.startswith(codecs.BOM_UTF8):
        return codecs.BOM_UTF8, content[len(codecs.BOM_UTF8) :]
    return b"", content


def _receipt_comment_line_indexes(
    content: bytes, language: str = PYTHON, *, tsx: bool = False
) -> list[int]:
    """Return zero-based lines for real receipt comments only, never strings."""

    if language == TYPESCRIPT:
        return [
            row
            for row, text in _typescript_comments(content, tsx=tsx)
            if LINE_COMMENT_MAPPING_APPROVAL_CANDIDATE_PATTERN.match(
                text.encode("utf-8")
            )
        ]
    if language == MARKDOWN:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise SourceMarkerError("mapping source must be UTF-8") from error
        return [
            row
            for row, comment in frontmatter_leading_comments(text)
            if MAPPING_APPROVAL_CANDIDATE_PATTERN.match(comment.encode("utf-8"))
        ]
    try:
        tokens = tokenize.tokenize(io.BytesIO(content).readline)
        return [
            token.start[0] - 1
            for token in tokens
            if token.type == tokenize.COMMENT
            and MAPPING_APPROVAL_CANDIDATE_PATTERN.match(token.string.encode("utf-8"))
        ]
    except (
        IndentationError,
        SyntaxError,
        UnicodeDecodeError,
        tokenize.TokenError,
    ) as error:
        raise SourceMarkerError(
            "mapping source cannot be tokenized for receipt comments"
        ) from error


def _has_field_shape(receipt: dict[str, Any], fields: set[str]) -> bool:
    keys = set(receipt)
    if keys == fields:
        return True
    if keys == fields | {SYMBOL_DIGEST_FIELD}:
        _require_digest(receipt[SYMBOL_DIGEST_FIELD], label=SYMBOL_DIGEST_FIELD)
        return True
    return False


def _validate_schema_one(receipt: dict[str, Any]) -> dict[str, Any]:
    if not _has_field_shape(receipt, _SCHEMA_ONE_FIELDS):
        raise SourceMarkerError("mapping receipt schema 1 has an unknown field shape")
    if receipt.get("schema_version") != 1:
        raise SourceMarkerError("mapping receipt schema_version must be 1 or 2")
    _canonical_guid(receipt["intent_id"], label="intent_id")
    _canonical_guid(receipt["candidate_reality_id"], label="candidate_reality_id")
    _require_text(receipt["source_path"], label="source_path")
    if receipt["symbol_kind"] not in SYMBOL_KINDS:
        raise SourceMarkerError(
            "mapping receipt symbol_kind must be class, function, module or agent"
        )
    _require_text(receipt["symbol_name"], label="symbol_name")
    _require_digest(receipt["source_sha256"], label="source_sha256")
    _require_digest(receipt["evidence_digest"], label="evidence_digest")
    _require_text(receipt["approved_by"], label="approved_by")
    _require_timestamp(receipt["approved_at"], label="approved_at")
    _require_text(receipt["rationale"], label="rationale")
    return receipt


def _validate_schema_two(receipt: dict[str, Any]) -> dict[str, Any]:
    if not _has_field_shape(receipt, _SCHEMA_TWO_FIELDS):
        raise SourceMarkerError("mapping receipt schema 2 has an unknown field shape")
    if receipt.get("schema_version") != 2:
        raise SourceMarkerError("mapping receipt schema_version must be 1 or 2")
    _canonical_guid(receipt["intent_id"], label="intent_id")
    _canonical_guid(receipt["candidate_reality_id"], label="candidate_reality_id")
    _require_text(receipt["source_path"], label="source_path")
    if receipt["symbol_kind"] not in SYMBOL_KINDS:
        raise SourceMarkerError(
            "mapping receipt symbol_kind must be class, function, module or agent"
        )
    _require_text(receipt["symbol_name"], label="symbol_name")
    _require_digest(receipt["source_sha256"], label="source_sha256")
    identity = receipt["identity_approval"]
    if not isinstance(identity, dict):
        raise SourceMarkerError("mapping receipt identity_approval must be an object")
    _validate_schema_one(identity)
    maintenance = receipt["maintenance_approval"]
    if not isinstance(maintenance, dict) or set(maintenance) != (
        _MAINTENANCE_APPROVAL_FIELDS
    ):
        raise SourceMarkerError(
            "mapping receipt maintenance_approval has an unknown field shape"
        )
    _require_digest(maintenance["evidence_digest"], label="evidence_digest")
    _require_text(maintenance["approved_by"], label="approved_by")
    _require_timestamp(maintenance["approved_at"], label="approved_at")
    _require_text(maintenance["rationale"], label="rationale")
    _require_digest(
        maintenance["supersedes_receipt_sha256"],
        label="supersedes_receipt_sha256",
    )
    stable_fields = (
        "intent_id",
        "candidate_reality_id",
        "symbol_kind",
    )
    # The path and the name may differ: a named approver confirmed that the
    # code was moved or renamed, and the identity approval keeps the originals.
    if any(receipt[field] != identity[field] for field in stable_fields):
        raise SourceMarkerError(
            "mapping receipt identity_approval does not match stable identity fields"
        )
    return receipt


def _claimed_intent_id(line: bytes, language: str) -> str | None:
    """Return the requirement a receipt line names, without validating the rest."""

    match = _approval_pattern(language).fullmatch(line)
    try:
        receipt = json.loads(match.group("payload").decode("utf-8")) if match else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    claimed = receipt.get("intent_id") if isinstance(receipt, dict) else None
    return claimed.lower() if isinstance(claimed, str) else None


def _annotation_line_indexes(content: bytes, source_path: str) -> set[int]:
    """Return the zero-based lines of every receipt and the marker under it."""

    if MAPPING_APPROVAL_PREFIX.encode("utf-8") not in content:
        return set()
    receipts = _receipt_comment_line_indexes(
        content, source_language(source_path), tsx=uses_tsx_grammar(source_path)
    )
    return {line for index in receipts for line in (index, index + 1)}


def _without_annotations(content: bytes, source_path: str) -> bytes:
    """Drop the pairs of other requirements: linking them changes no code."""

    skipped = _annotation_line_indexes(content, source_path)
    if not skipped:
        return content
    bom, text = split_byte_order_mark(content)
    return bom + b"".join(
        line
        for index, line in enumerate(text.splitlines(keepends=True))
        if index not in skipped
    )


def parse_mapping_receipt_annotation(
    content: bytes,
    *,
    intent_id: str,
    source_path: str,
    symbol_kind: str,
    symbol_name: str,
    marker_line: int,
    allow_moved: bool = False,
) -> MappingReceiptAnnotation:
    """Validate one exact receipt-marker pair and return annotation-neutral bytes.

    A file may carry pairs for other requirements. They stay in the neutral bytes.

    With ``allow_moved`` the receipt may name another path or symbol name than
    the ones given: the marker traveled with code that was moved or renamed.
    """

    canonical_intent_id = _canonical_guid(intent_id, label="intent_id")
    language = source_language(source_path)
    bom, text = split_byte_order_mark(content)
    lines = text.splitlines(keepends=True)
    receipt_lines = _receipt_comment_line_indexes(
        content, language, tsx=uses_tsx_grammar(source_path)
    )
    if not receipt_lines:
        raise SourceMarkerError("missing mapping approval receipt")
    marker_index = marker_line - 1
    receipt_index = marker_index - 1
    for index in receipt_lines:
        if index != receipt_index and (
            _claimed_intent_id(lines[index], language) == canonical_intent_id
        ):
            raise SourceMarkerError("duplicate mapping approval receipt")
    if receipt_index not in receipt_lines:
        raise SourceMarkerError(
            "mapping approval receipt must be immediately adjacent to its marker"
        )
    if marker_index >= len(lines):
        raise SourceMarkerError("mapping marker line is outside the source file")

    receipt_line = lines[receipt_index]
    if len(receipt_line) > MAX_MAPPING_RECEIPT_BYTES:
        raise SourceMarkerError("mapping approval receipt exceeds the size limit")
    match = _approval_pattern(language).fullmatch(receipt_line)
    if match is None:
        raise SourceMarkerError("mapping approval receipt comment is malformed")
    try:
        receipt = json.loads(
            match.group("payload").decode("utf-8"),
            object_pairs_hook=_strict_object,
        )
    except UnicodeDecodeError as error:
        raise SourceMarkerError("mapping approval receipt must be UTF-8") from error
    except json.JSONDecodeError as error:
        raise SourceMarkerError("mapping approval receipt JSON is malformed") from error
    if not isinstance(receipt, dict):
        raise SourceMarkerError("mapping approval receipt must be a JSON object")
    schema_version = receipt.get("schema_version")
    if schema_version == 1:
        _validate_schema_one(receipt)
    elif schema_version == 2:
        _validate_schema_two(receipt)
    else:
        raise SourceMarkerError("mapping receipt schema_version must be 1 or 2")

    try:
        marker_text = lines[marker_index].decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise SourceMarkerError("mapping marker must be UTF-8") from error
    marker_guid = _marker_for(language, marker_text)
    if marker_guid != canonical_intent_id:
        raise SourceMarkerError("mapping receipt marker does not match the Intent GUID")
    marker_indent = lines[marker_index][
        : len(lines[marker_index]) - len(lines[marker_index].lstrip())
    ]
    if match.group("indent") != marker_indent:
        raise SourceMarkerError("mapping receipt indentation does not match its marker")

    expected = {
        "intent_id": canonical_intent_id,
        "source_path": source_path,
        "symbol_kind": symbol_kind,
        "symbol_name": symbol_name,
    }
    for field, value in expected.items():
        if allow_moved and field in ("source_path", "symbol_name"):
            continue
        if receipt[field] != value:
            raise SourceMarkerError(
                f"mapping receipt {field} does not match the symbol"
            )

    try:
        canonical_receipt = json.dumps(
            receipt,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    except UnicodeEncodeError as error:
        raise SourceMarkerError(
            "mapping receipt must contain only Unicode scalar values"
        ) from error
    neutral = bom + b"".join(
        line
        for index, line in enumerate(lines)
        if index not in {receipt_index, marker_index}
    )
    return MappingReceiptAnnotation(
        receipt=receipt,
        receipt_sha256=hashlib.sha256(canonical_receipt).hexdigest(),
        annotation_neutral_bytes=neutral,
        receipt_line=receipt_index + 1,
        marker_line=marker_index + 1,
        language=language,
    )


def canonical_node_marker(line: str) -> str | None:
    """Return a canonical UUID only when the entire comment is a valid marker."""

    match = NODE_MARKER_PATTERN.fullmatch(line.rstrip("\r\n"))
    if not match:
        return None
    try:
        return str(UUID(match.group(1)))
    except ValueError:
        return None


def canonical_line_comment_marker(line: str) -> str | None:
    """Return a canonical UUID from a `// aio-sdlc-node:` comment, as TypeScript
    writes it, only when the entire comment is a valid marker."""

    match = LINE_COMMENT_NODE_MARKER_PATTERN.fullmatch(line.rstrip("\r\n"))
    if not match:
        return None
    try:
        return str(UUID(match.group(1)))
    except ValueError:
        return None


def iter_canonical_node_markers(content: str, source_path: str = ""):
    """Return canonical UUIDs from actual comments only, never strings.

    Python comments are read by default; a TypeScript or JavaScript source path
    reads ``//`` comments instead, and a ``.md`` path reads an agent
    definition's leading frontmatter comments and its ``metadata.node_id``.
    """

    if source_language(source_path) == MARKDOWN:
        return iter(_agent_markers(content))

    if source_language(source_path) == TYPESCRIPT:
        comments = _typescript_comments(
            content.encode("utf-8"), tsx=uses_tsx_grammar(source_path)
        )
        return iter(
            marker
            for marker in (canonical_line_comment_marker(text) for _, text in comments)
            if marker is not None
        )
    try:
        tokens = tokenize.generate_tokens(io.StringIO(content).readline)
        markers = []
        for token in tokens:
            if token.type != tokenize.COMMENT:
                continue
            marker = canonical_node_marker(token.string)
            if marker is not None:
                markers.append(marker)
        return iter(markers)
    except (IndentationError, SyntaxError, tokenize.TokenError) as error:
        raise SourceMarkerError(
            "mapping source cannot be tokenized for canonical markers"
        ) from error


def agent_frontmatter(content: str) -> dict[str, Any] | None:
    """Return an agent definition's parsed frontmatter, or None."""

    if not content.startswith("---"):
        return None
    parts = content.split("---", 2)
    if len(parts) < 3:
        return None
    try:
        data = yaml.safe_load(parts[1])
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def _agent_markers(content: str) -> list[str]:
    markers = [
        marker
        for _, comment in frontmatter_leading_comments(content)
        if (marker := canonical_node_marker(comment)) is not None
    ]
    metadata = (agent_frontmatter(content) or {}).get("metadata")
    if isinstance(metadata, dict):
        try:
            markers.append(str(UUID(str(metadata.get("node_id")))))
        except ValueError:
            pass
    return markers


def _source_sha256(content: bytes, newline: bytes = b"\n") -> str:
    """Hash source with one kind of line ending, whichever kind it has on disk.

    Git may check the same commit out with other line endings, which changes no
    code. New digests use LF; ``newline`` recomputes one made from a CRLF file.
    """

    text = content.replace(b"\r\n", b"\n")
    return hashlib.sha256(text.replace(b"\n", newline)).hexdigest()


def _whole_file_sha256(
    content: bytes, *, kind: str, name: str, path: str, newline: bytes
) -> str:
    """Hash a module or an agent definition, whose source is the whole file."""

    if kind == "module":
        current = path.rsplit("/", 1)[-1]
    else:
        try:
            current = (agent_frontmatter(content.decode("utf-8")) or {}).get("name")
        except UnicodeDecodeError as error:
            raise SourceMarkerError("mapping source must be UTF-8") from error
    if current != name:
        raise SourceMarkerError(f"the file no longer defines {kind} {name!r}")
    return _source_sha256(content, newline)


def symbol_source_sha256(
    neutral_content: bytes,
    *,
    symbol_kind: str,
    symbol_name: str,
    start_line: int,
    source_path: str = "",
    newline: bytes = b"\n",
) -> str:
    """Hash the exact source of the one definition that starts at ``start_line``.

    ``neutral_content`` is the file without its receipt and marker, so the
    definition, decorators included, starts on the line the receipt occupied.
    The digest covers only that definition's lines: moving it or editing the
    rest of the file leaves the digest unchanged, while any edit inside it,
    including a rename, changes or invalidates it. Line endings do not count.

    In a TypeScript or JavaScript source path a definition
    starts at its decorators or its ``export``. A module or an agent is the
    whole file.
    """

    if symbol_kind in WHOLE_FILE_KINDS:
        return _whole_file_sha256(
            _without_annotations(neutral_content, source_path),
            kind=symbol_kind,
            name=symbol_name,
            path=source_path,
            newline=newline,
        )

    if source_language(source_path) == TYPESCRIPT:
        from aio_agentic_sdlc.parsers.typescript_parser import definition_spans

        try:
            spans = definition_spans(neutral_content, tsx=uses_tsx_grammar(source_path))
        except (ValueError, UnicodeDecodeError) as error:
            raise SourceMarkerError("mapping source cannot be parsed") from error
        matches = [
            (first, last)
            for kind, name, first, last in spans
            if kind == symbol_kind and name == symbol_name and first == start_line
        ]
    else:
        matches = _python_definition_spans(
            neutral_content,
            symbol_kind=symbol_kind,
            symbol_name=symbol_name,
            start_line=start_line,
        )
    if len(matches) != 1:
        raise SourceMarkerError(
            f"no single {symbol_kind} {symbol_name!r} follows its mapping marker: "
            "it was renamed, moved or removed"
        )
    first, last = matches[0]
    lines = neutral_content.splitlines(keepends=True)
    skipped = _annotation_line_indexes(neutral_content, source_path)
    return _source_sha256(
        b"".join(
            line
            for index, line in enumerate(lines[first - 1 : last], first - 1)
            if index not in skipped
        ),
        newline,
    )


def _python_definition_spans(
    neutral_content: bytes,
    *,
    symbol_kind: str,
    symbol_name: str,
    start_line: int,
) -> list[tuple[int, int]]:
    kinds = (
        (ast.ClassDef,)
        if symbol_kind == "class"
        else (ast.FunctionDef, ast.AsyncFunctionDef)
    )
    try:
        tree = ast.parse(neutral_content)
    except (SyntaxError, ValueError) as error:
        raise SourceMarkerError("mapping source cannot be parsed") from error
    matches = []
    for node in ast.walk(tree):
        if not isinstance(node, kinds) or node.name != symbol_name:
            continue
        first = min([node.lineno, *(item.lineno for item in node.decorator_list)])
        if first == start_line and node.end_lineno is not None:
            matches.append((first, node.end_lineno))
    return matches


def annotation_symbol_sha256(
    annotation: MappingReceiptAnnotation,
    newline: bytes = b"\n",
    *,
    source_path: str | None = None,
    symbol_name: str | None = None,
) -> str:
    """Hash the symbol under the marker, by default the one the receipt names."""

    receipt = annotation.receipt
    return symbol_source_sha256(
        annotation.annotation_neutral_bytes,
        symbol_kind=receipt["symbol_kind"],
        symbol_name=symbol_name or receipt["symbol_name"],
        start_line=annotation.receipt_line,
        source_path=source_path or receipt["source_path"],
        newline=newline,
    )


def mapping_receipt_freshness(content: bytes, source_path: str) -> list[dict[str, Any]]:
    """Check whether each mapping receipt in one source file still matches it.

    A file has one receipt for each requirement it implements. A receipt with
    ``symbol_sha256`` binds to its symbol's source; an older one binds to the
    whole annotation-neutral file through ``source_sha256``. The status is
    ``fresh`` when the source the receipt binds to is unchanged, ``stale`` when
    it changed since approval, and
    ``invalid`` when the receipt cannot be validated at all. Read-only: a stale
    receipt is refreshed only through ``dag-tool mapping receipt refresh`` with
    a named approver.
    """

    if MAPPING_APPROVAL_PREFIX.encode("utf-8") not in content:
        return []
    try:
        indexes = _receipt_comment_line_indexes(
            content,
            source_language(source_path),
            tsx=uses_tsx_grammar(source_path),
        )
    except SourceMarkerError as error:
        return [{"source_path": source_path, "status": "invalid", "error": str(error)}]
    return [_receipt_freshness(content, source_path, index) for index in indexes]


def _receipt_freshness(content: bytes, source_path: str, index: int) -> dict[str, Any]:
    report: dict[str, Any] = {"source_path": source_path, "receipt_line": index + 1}
    language = source_language(source_path)
    try:
        lines = split_byte_order_mark(content)[1].splitlines(keepends=True)
        match = _approval_pattern(language).fullmatch(lines[index])
        if match is None:
            raise SourceMarkerError("mapping approval receipt comment is malformed")
        try:
            claimed = json.loads(match.group("payload").decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise SourceMarkerError(
                "mapping approval receipt JSON is malformed"
            ) from error
        if not isinstance(claimed, dict):
            raise SourceMarkerError("mapping approval receipt must be a JSON object")
        annotation = parse_mapping_receipt_annotation(
            content,
            intent_id=claimed.get("intent_id"),
            source_path=source_path,
            symbol_kind=claimed.get("symbol_kind"),
            symbol_name=claimed.get("symbol_name"),
            marker_line=index + 2,
            allow_moved=True,
        )
    except SourceMarkerError as error:
        return {**report, "status": "invalid", "error": str(error)}
    receipt = annotation.receipt
    neutral = annotation.annotation_neutral_bytes
    file_unchanged = receipt["source_sha256"] in {
        _source_sha256(text, newline)
        for text in (neutral, _without_annotations(neutral, source_path))
        for newline in (b"\n", b"\r\n")
    }
    # A symbol's digest says nothing about the code around it, so say that too.
    report["file_changed"] = not file_unchanged
    identity = {
        "intent_id": receipt["intent_id"],
        "symbol_kind": receipt["symbol_kind"],
        "symbol_name": receipt["symbol_name"],
    }
    if receipt["source_path"] != source_path:
        return {
            **report,
            **identity,
            "status": "stale",
            "error": (
                f"{receipt['symbol_name']} moved from {receipt['source_path']} to "
                f"{source_path} since its mapping receipt was approved"
            ),
        }
    if SYMBOL_DIGEST_FIELD in receipt:
        try:
            current = annotation_symbol_sha256(annotation)
            if annotation_symbol_sha256(annotation, b"\r\n") == (
                receipt[SYMBOL_DIGEST_FIELD]
            ):
                current = receipt[SYMBOL_DIGEST_FIELD]
        except SourceMarkerError as error:
            # The symbol under the marker is gone or renamed: its identity
            # changed, which is exactly what a person must review again.
            return {
                **report,
                **identity,
                "status": "stale",
                "binding": "symbol",
                "error": str(error),
                "receipt_symbol_sha256": receipt[SYMBOL_DIGEST_FIELD],
                "current_symbol_sha256": None,
            }
        return {
            **report,
            **identity,
            "status": ("fresh" if current == receipt[SYMBOL_DIGEST_FIELD] else "stale"),
            "binding": "symbol",
            "receipt_symbol_sha256": receipt[SYMBOL_DIGEST_FIELD],
            "current_symbol_sha256": current,
        }
    return {
        **report,
        **identity,
        "status": "fresh" if file_unchanged else "stale",
        "binding": "file",
        "receipt_source_sha256": receipt["source_sha256"],
        "current_source_sha256": (
            receipt["source_sha256"] if file_unchanged else _source_sha256(neutral)
        ),
    }
