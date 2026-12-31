import hashlib
import json
import os
import secrets
import stat
from contextvars import ContextVar
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Annotated

from filelock import FileLock
from mcp import MCPError
from mcp.server import MCPServer
from mcp.types import CallToolResult
from pydantic import Field, ValidationError

from .audit_time import AuditTimeError, audit_time
from .config import ConfigError
from .core import (
    VALID_STATUSES,
    BacklogOperationError,
    add_blocker,
    add_item,
    get_next_item,
    load_backlog,
    prioritize_items,
    remove_item,
    set_status,
    update_item,
)
from .dag_manager import DAGManager, DAGNotFoundError, DAGValidationError
from .dag_models import Node, NodeType
from .dag_store import (
    GuardedPathError,
    dag_file_lock,
    guarded_directory_path,
    guarded_file_path,
)
from .dag_visualization import (
    DAGVisualizationEngine,
    DAGVisualizationError,
    render_dag,
)
from .drift_triage import (
    DriftTriageEngine,
    DriftTriageError,
    TriageDecisionSet,
    read_decisions,
)
from .evidence import (
    EVIDENCE_LEDGER_FILE,
    EvidenceError,
    EvidenceEvaluator,
    load_evidence_ledger,
)
from .intent_consistency import IntentConsistencyChecker, IntentConsistencyError
from .intent_ir import IntentIR
from .intent_store import (
    IntentStoreError,
    create_intent_node_file,
    initial_dag_metadata,
    update_intent_file,
)
from .mapping import MappingApproval, MappingEngine, MappingError
from .person_name import PersonNameError, person_name
from .reality_dag_generator import RealityDAGGenerator, unread_notice
from .reconciliation import ReconciliationEngine, ReconciliationError
from .state import BacklogStateError
from .templating_engine import (
    TemplateNotFoundError,
    TemplateValidationError,
)
from .templating_engine import (
    generate_document as generate_document_from_template,
)
from .usage_evidence import record_event
from .workspace import (
    AUDIT_FILE,
    BACKLOG_FILE,
    CHANGES_DIR,
    CONFIG_FILE,
    INTENTION_DAG_FILE,
    MAPPING_LOCK_FILE,
    REALITY_DAG_FILE,
    SPECS_DIR,
    STATE_LOCK_FILE,
    WORKSPACE_DIR,
    WORKSPACE_MIGRATION_LOCK_FILE,
    WorkspaceMigrationError,
)

_PROTECTED_STATE_PATHS = (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    BACKLOG_FILE,
    CONFIG_FILE,
    AUDIT_FILE,
    STATE_LOCK_FILE,
    MAPPING_LOCK_FILE,
    WORKSPACE_MIGRATION_LOCK_FILE,
    EVIDENCE_LEDGER_FILE,
    f"{EVIDENCE_LEDGER_FILE}.lock",
    f"{WORKSPACE_DIR}/.intention-dag.yaml.lock",
    f"{WORKSPACE_DIR}/.reality-dag.yaml.lock",
    f"{WORKSPACE_DIR}/.spec-promotion.lock",
    f"{WORKSPACE_DIR}/semantic-cache.db",
    f"{WORKSPACE_DIR}/semantic-cache.db-journal",
    f"{WORKSPACE_DIR}/semantic-cache.db-shm",
    f"{WORKSPACE_DIR}/semantic-cache.db-wal",
    f"{WORKSPACE_DIR}/semantic-cache.lock",
)
_PROTECTED_SOURCE_DIRECTORIES = (".agents", ".git", "src")

# What a tool tells the agent about the backlog. Anything else stays sanitized.
_BACKLOG_ERRORS = (
    BacklogOperationError,
    BacklogStateError,
    ConfigError,
    WorkspaceMigrationError,
)


class PromotionError(ValueError):
    """Raised when a guarded spec-promotion transition loses identity."""


@dataclass
class _ToolCallMarker:
    expected_error: bool = False


_TOOL_CALL_MARKER: ContextVar[_ToolCallMarker | None] = ContextVar(
    "aio_sdlc_tool_call_marker",
    default=None,
)


def _expected_error(message: str) -> str:
    """Mark one explicit domain failure while preserving direct Python strings."""

    marker = _TOOL_CALL_MARKER.get()
    if marker is not None:
        marker.expected_error = True
    return message


def _path_identity(path: str | Path) -> str:
    """Return a case-normalized, symlink-resolved absolute path identity."""

    return os.path.normcase(os.path.realpath(os.path.abspath(os.fspath(path))))


def _same_path(first: str | Path, second: str | Path) -> bool:
    if _path_identity(first) == _path_identity(second):
        return True
    try:
        return os.path.samefile(first, second)
    except OSError:
        return False


def _is_within(path: str | Path, directory: str | Path) -> bool:
    candidate = _path_identity(path)
    parent = _path_identity(directory)
    try:
        return os.path.commonpath([candidate, parent]) == parent
    except ValueError:
        return False


def _protected_output_reason(
    project_root: Path,
    output_path: Path,
    *,
    allow_reality_dag: bool = False,
) -> str | None:
    for relative in _PROTECTED_STATE_PATHS:
        protected = project_root / relative
        if _same_path(output_path, protected):
            if (
                allow_reality_dag
                and relative == REALITY_DAG_FILE
                and _path_identity(output_path) == _path_identity(protected)
            ):
                return None
            return "output resolves to protected project state"
    for relative in _PROTECTED_SOURCE_DIRECTORIES:
        if _is_within(output_path, project_root / relative):
            return f"output resolves inside protected source directory '{relative}'"
    return None


def _stat_identity(value: os.stat_result) -> tuple[int, int]:
    return value.st_dev, value.st_ino


def _is_link_like_stat(value: os.stat_result) -> bool:
    return stat.S_ISLNK(value.st_mode) or bool(
        getattr(value, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _path_matches_regular_identity(path: Path, identity: tuple[int, int]) -> bool:
    try:
        current = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    return (
        stat.S_ISREG(current.st_mode)
        and not _is_link_like_stat(current)
        and _stat_identity(current) == identity
    )


def _open_verified_regular_leaf(path: Path) -> tuple[int, os.stat_result]:
    """Open one regular leaf and bind its descriptor to the observed path identity."""

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        opened = os.fstat(descriptor)
        leaf = os.stat(path, follow_symlinks=False)
        if (
            not stat.S_ISREG(opened.st_mode)
            or _is_link_like_stat(opened)
            or _is_link_like_stat(leaf)
            or _stat_identity(opened) != _stat_identity(leaf)
        ):
            raise PromotionError("spec destination changed during promotion")
        return descriptor, opened
    except Exception:
        os.close(descriptor)
        raise


def _install_spec_no_replace(source: Path, destination: Path) -> None:
    """Atomically install a spec only while its canonical destination is absent."""

    try:
        MappingEngine._move_no_replace(source, destination)
    except MappingError as error:
        raise PromotionError("spec destination changed during promotion") from error


def _move_source_to_promotion_backup(source: Path, backup: Path) -> None:
    """Atomically vacate the public source without replacing a private leaf."""

    try:
        MappingEngine._move_no_replace(source, backup)
    except MappingError as error:
        raise PromotionError("spec source changed during promotion") from error


def _restore_source_no_replace(recovery_copy: Path, destination: Path) -> None:
    """Restore a verified copy without overwriting a newly occupied source."""

    try:
        MappingEngine._move_no_replace(recovery_copy, destination)
    except MappingError as error:
        raise PromotionError(
            "spec source path changed during rollback; recovery copy retained"
        ) from error


def _descriptor_sha256(descriptor: int) -> str:
    current_offset = os.lseek(descriptor, 0, os.SEEK_CUR)
    digest = hashlib.sha256()
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        while chunk := os.read(descriptor, 1024 * 1024):
            digest.update(chunk)
        return digest.hexdigest()
    finally:
        os.lseek(descriptor, current_offset, os.SEEK_SET)


def _regular_leaf_matches_snapshot(
    path: Path,
    *,
    identity: tuple[int, int],
    mode: int,
    sha256: str,
) -> bool:
    try:
        descriptor, opened = _open_verified_regular_leaf(path)
    except (OSError, PromotionError):
        return False
    try:
        return (
            _stat_identity(opened) == identity
            and opened.st_nlink == 1
            and stat.S_IMODE(opened.st_mode) == mode
            and _descriptor_sha256(descriptor) == sha256
        )
    finally:
        os.close(descriptor)


def _regular_leaf_matches_content(
    path: Path,
    *,
    mode: int,
    sha256: str,
) -> bool:
    try:
        descriptor, opened = _open_verified_regular_leaf(path)
    except (OSError, PromotionError):
        return False
    try:
        return (
            opened.st_nlink == 1
            and stat.S_IMODE(opened.st_mode) == mode
            and _descriptor_sha256(descriptor) == sha256
        )
    finally:
        os.close(descriptor)


def _promotion_recovery_directory(project_root: Path) -> Path:
    recovery_leaf = guarded_file_path(
        project_root / WORKSPACE_DIR / "backups" / "spec-promotions" / ".reservation",
        create_parent=True,
    )
    return guarded_directory_path(recovery_leaf.parent)


def _reserve_promotion_recovery_leaf(
    recovery_directory: Path,
    source_name: str,
    *,
    suffix: str,
) -> Path:
    recovery_directory = guarded_directory_path(recovery_directory)
    for _ in range(16):
        candidate = recovery_directory / (
            f".{source_name}.{secrets.token_hex(16)}{suffix}"
        )
        if os.path.lexists(candidate):
            continue
        return guarded_file_path(candidate)
    raise PromotionError("could not allocate a private spec recovery path")


def _copy_regular_file_from_fd_to_recovery(
    descriptor: int,
    destination: Path,
    mode: int,
    recovery_directory: Path,
) -> Path:
    temporary = _reserve_promotion_recovery_leaf(
        recovery_directory,
        destination.name,
        suffix=".rollback",
    )
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    temporary_descriptor = os.open(temporary, flags, mode)
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        handle = os.fdopen(temporary_descriptor, "wb")
    except Exception:
        os.close(temporary_descriptor)
        raise
    with handle:
        while chunk := os.read(descriptor, 1024 * 1024):
            handle.write(chunk)
        handle.flush()
        os.fsync(handle.fileno())
        if hasattr(os, "fchmod"):
            os.fchmod(handle.fileno(), mode)
    return temporary


def _copy_regular_file_to_atomic_temp(source: Path, recovery_dir: Path) -> Path:
    """Copy one verified source handle without following a swapped leaf."""

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    source_fd = os.open(source, flags)
    temp_path: Path | None = None
    try:
        opened = os.fstat(source_fd)
        leaf = os.stat(source, follow_symlinks=False)
        if (
            not stat.S_ISREG(opened.st_mode)
            or _is_link_like_stat(opened)
            or _is_link_like_stat(leaf)
            or opened.st_nlink != 1
            or leaf.st_nlink != 1
            or _stat_identity(opened) != _stat_identity(leaf)
        ):
            raise PromotionError("spec source changed during promotion")

        temp_path = _reserve_promotion_recovery_leaf(
            recovery_dir,
            source.name,
            suffix=".tmp",
        )
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        temp_fd = os.open(temp_path, flags, stat.S_IMODE(opened.st_mode))
        try:
            destination_handle = os.fdopen(temp_fd, "wb")
        except Exception:
            os.close(temp_fd)
            raise
        with (
            os.fdopen(source_fd, "rb", closefd=False) as source_file,
            destination_handle as destination_file,
        ):
            while chunk := source_file.read(1024 * 1024):
                destination_file.write(chunk)
            destination_file.flush()
            os.fsync(destination_file.fileno())
            if hasattr(os, "fchmod"):
                os.fchmod(destination_file.fileno(), stat.S_IMODE(opened.st_mode))
        return temp_path
    finally:
        os.close(source_fd)


def _move_spec_leaf_to_recovery(
    path: Path,
    recovery_directory: Path,
    source_name: str,
    *,
    suffix: str,
) -> Path | None:
    """Atomically preserve the current leaf without deleting any replacement."""

    recovery = _reserve_promotion_recovery_leaf(
        recovery_directory,
        source_name,
        suffix=suffix,
    )
    try:
        MappingEngine._move_no_replace(path, recovery)
    except MappingError as error:
        if not os.path.lexists(path):
            return None
        raise PromotionError("spec path changed during rollback") from error
    return recovery


# aio-sdlc-mapping-approval: {"candidate_reality_id":"55bef33d-15b7-588b-8712-a2ed3502be62","identity_approval":{"approved_at":"2026-08-21T23:03:05.512658-04:00","approved_by":"Felix","candidate_reality_id":"55bef33d-15b7-588b-8712-a2ed3502be62","evidence_digest":"e8f0cc340f146fc08809192ed143f0c36b0dc10c345ef05a382e5382ce295094","intent_id":"86367041-79ce-5415-b107-ef60cf721bf3","rationale":"Felix approved _SanitizingMCPServer as the source identity anchor for MCP SDK v2 Integration because it is the instantiated MCPServer subclass owning the public server adapter and sanitized protocol error boundary; behavioral acceptance remains governed separately by QA evidence.","schema_version":1,"source_path":"src/aio_agentic_sdlc/mcp_server.py","source_sha256":"992b2d5362ecf7d2b1f6a8b49eed1b08c1b2b1d1b0e560c4d3bd5bf690e53021","symbol_kind":"class","symbol_name":"_SanitizingMCPServer"},"intent_id":"86367041-79ce-5415-b107-ef60cf721bf3","maintenance_approval":{"approved_at":"2026-12-30T15:16:38.269817+00:00","approved_by":"Felix","evidence_digest":"8e9f3aff24ad7802f507e1209261db261aa789582fa550405b1c359b68321cf0","rationale":"The symbol keeps its responsibility; it now also records its own use in a project that opted in, or shows a reported problem. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"0e23196000315b5c99be1a5284c4fb14b91a4ea4195d213ad4da3b64b5e1ee68"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/mcp_server.py","source_sha256":"5a5beb5b3e58289aa44faa3aa9f9501430ba87e1afe1b96c634f5f04fc8c5c4d","symbol_kind":"class","symbol_name":"_SanitizingMCPServer","symbol_sha256":"203da546cb9227cc723784fc47e0de95b9c6132ece89a691718d02ac0eda18eb"}
# aio-sdlc-node: 86367041-79ce-5415-b107-ef60cf721bf3
class _SanitizingMCPServer(MCPServer):
    """Keep unexpected tool failures useful without exposing internal details."""

    async def call_tool(self, name, arguments, context=None):
        try:
            result = await self._call_tool(name, arguments, context)
        except Exception as error:
            await self._record(name, arguments, "error", type(error).__name__)
            raise
        refused = isinstance(result, CallToolResult) and result.is_error
        await self._record(name, arguments, "refused" if refused else "ok")
        return result

    async def _record(self, name, arguments, outcome, error_class=None):
        """Record the use of a real tool. Any other name could be project data."""

        if name in {tool.name for tool in await self.list_tools()}:
            root = (arguments or {}).get("project_path")
            record_event(
                name.replace("_", "-"),
                outcome,
                error_class,
                root=root if isinstance(root, str) else ".",
            )

    async def _call_tool(self, name, arguments, context=None):
        marker = _ToolCallMarker()
        token = _TOOL_CALL_MARKER.set(marker)
        try:
            result = await super().call_tool(name, arguments, context)
        except MCPError:
            raise
        except Exception:
            raise RuntimeError(f"Tool '{name}' failed.") from None
        finally:
            _TOOL_CALL_MARKER.reset(token)
        if (
            isinstance(result, CallToolResult)
            and marker.expected_error
            and not result.is_error
        ):
            return result.model_copy(update={"is_error": True})
        return result


# Create the MCP server instance
def _server_version() -> str:
    """Report the installed distribution version, or a marker when running from source."""

    try:
        return metadata.version("aio-agentic-sdlc")
    except metadata.PackageNotFoundError:
        return "0.0.0+unknown"


mcp = _SanitizingMCPServer(
    "aio-agentic-sdlc",
    title="AIO Agentic SDLC",
    version=_server_version(),
)


@mcp.resource("backlog://current")
def read_current_backlog() -> str:
    """Read the complete prioritized project backlog as JSON from the current working directory."""
    data = load_backlog()
    return json.dumps(data, indent=2)


@mcp.resource("backlog://hierarchy-rules")
def read_hierarchy_rules() -> str:
    """Read the validation mode and graph hierarchy rules."""
    from .config import load_config

    config = load_config(".")
    return json.dumps(
        {
            "hierarchy": config.get(
                "hierarchy", {"1": ["Epic"], "2": ["Feature"], "3": ["Task", "Bug"]}
            ),
            "validation_mode": config.get("core", {}).get("validation_mode", "flex"),
        },
        indent=2,
    )


@mcp.prompt("pick-next-task")
def pick_next_task_prompt() -> str:
    """Prompt the agent to pick the next workable task from the backlog."""
    return (
        "Please read the project backlog (you can use get_next_task or the backlog://current resource), "
        "identify the highest priority workable task, and execute it."
    )


@mcp.tool()
def get_next_task(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Find and return the highest-priority workable task from the backlog."""
    try:
        target_data, warning = get_next_item(project_path)
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")
    if not target_data:
        return f"Warning: {warning}"
    return json.dumps({"target": target_data, "warning": warning}, indent=2)


@mcp.tool()
def add_task(
    name: str = Field(..., description="The name of the new task"),
    impact: int = Field(..., description="Impact score from 1-5"),
    effort: int = Field(..., description="Effort score from 1-5 (1=Easy, 5=Hard)"),
    category: str = Field(..., description="Category (e.g. Core, Feature, Bug)"),
    description: str = Field(..., description="Detailed task description"),
    requires: str = Field(
        "", description="Comma-separated list of required task names"
    ),
    status: str = Field("New", description="Initial status"),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    item_type: str = Field(
        "Task", description="Type of the item based on hierarchy rules"
    ),
    parent_id: str | None = Field(None, description="Parent item ID if applicable"),
) -> str:
    """Add a new task to the project backlog."""
    if status not in VALID_STATUSES:
        return _expected_error(f"Error: Status must be one of {VALID_STATUSES}")
    try:
        warnings = add_item(
            name=name,
            impact=impact,
            effort=effort,
            category=category,
            description=description,
            requires=requires,
            ai_driven=True,
            status=status,
            project_path=project_path,
            item_type=item_type,
            parent_id=parent_id,
        )
        msg = f"Task '{name}' added successfully."
        if warnings:
            msg += "\nWarnings:\n" + "\n".join(warnings)
        return msg
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def update_task(
    name: str = Field(..., description="The name of the task to update"),
    impact: int | None = Field(None, description="Impact score from 1-5"),
    effort: int | None = Field(
        None, description="Effort score from 1-5 (1=Easy, 5=Hard)"
    ),
    category: str | None = Field(
        None, description="Category (e.g. Core, Feature, Bug)"
    ),
    description: str | None = Field(None, description="Detailed task description"),
    requires: str | None = Field(
        None, description="Comma-separated list of required task names"
    ),
    status: str | None = Field(None, description="Status"),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    item_type: str | None = Field(
        None, description="Type of the item based on hierarchy rules"
    ),
    parent_id: str | None = Field(None, description="Parent item ID if applicable"),
) -> str:
    """Update an existing task in the project backlog."""
    if status is not None and status not in VALID_STATUSES:
        return _expected_error(f"Error: Status must be one of {VALID_STATUSES}")
    try:
        warnings = update_item(
            name=name,
            impact=impact,
            effort=effort,
            category=category,
            description=description,
            requires=requires,
            ai_driven=None,
            status=status,
            blockers=None,
            project_path=project_path,
            item_type=item_type,
            parent_id=parent_id,
        )
        msg = f"Task '{name}' updated successfully."
        if warnings:
            msg += "\nWarnings:\n" + "\n".join(warnings)
        return msg
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def update_task_status(
    name: str = Field(..., description="Task name"),
    new_status: str = Field(
        ..., description="New status ('New', 'In Progress', 'Completed', 'Blocked')"
    ),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Quickly update the status of an existing task."""
    if new_status not in VALID_STATUSES:
        return _expected_error(f"Error: Status must be one of {VALID_STATUSES}")
    try:
        set_status(name, new_status, project_path)
        return f"Task '{name}' status set to '{new_status}'."
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def remove_task(
    name: str = Field(..., description="Task name"),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Remove a task entirely from the backlog."""
    try:
        remove_item(name, project_path)
        return f"Task '{name}' completely removed."
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def prioritize_backlog(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Force an immediate topological sort and priority re-calculation of the backlog."""
    try:
        if prioritize_items(project_path):
            return "Backlog successfully prioritized."
        return "Backlog is empty."
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def block_task(
    name: str = Field(..., description="Task name"),
    reason: str = Field(..., description="Why is it blocked?"),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Add a blocker to a task, preventing it from being worked on."""
    try:
        add_blocker(name, reason, project_path)
        return f"Blocker added to '{name}'."
    except _BACKLOG_ERRORS as e:
        return _expected_error(f"Error: {str(e)}")


@mcp.tool()
def generate_document(
    template_name: str = Field(
        ..., description="Name of the template file (e.g. prd_template.md)"
    ),
    data_json: str = Field(
        ..., description="JSON string containing the data to populate the template"
    ),
    output_filename: str = Field(..., description="Name of the output file"),
    target_dir: Annotated[
        str, Field(description="Directory where the document will be saved")
    ] = CHANGES_DIR,
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
) -> str:
    """Generate a document from a template using the provided data."""
    try:
        data = json.loads(data_json)
        if not isinstance(project_path, str):
            project_path = "."

        project_root = guarded_directory_path(project_path)
        abs_target = Path(
            os.path.abspath(
                target_dir
                if os.path.isabs(target_dir)
                else os.path.join(project_root, target_dir)
            )
        )

        if not _is_within(abs_target, project_root):
            return _expected_error(
                "Error generating document: target_dir resolves outside of the project root."
            )

        output_path = Path(os.path.abspath(os.path.join(abs_target, output_filename)))

        if not _is_within(output_path, abs_target):
            return _expected_error(
                "Error generating document: output_filename resolves outside of target_dir."
            )

        protected_reason = _protected_output_reason(project_root, output_path)
        if protected_reason:
            return _expected_error(f"Error generating document: {protected_reason}.")
        output_path = guarded_file_path(output_path, create_parent=True)

        generate_document_from_template(
            template_name,
            data,
            output_path,
            project_path=str(project_root),
        )
        return f"Document successfully generated at {output_path}."
    except (
        json.JSONDecodeError,
        GuardedPathError,
        TemplateNotFoundError,
        TemplateValidationError,
        WorkspaceMigrationError,
    ) as e:
        return _expected_error(f"Error generating document: {str(e)}")


@mcp.tool()
def check_duplicate_prd(
    proposed_content: str = Field(
        ..., description="The content of the proposed PRD to check for duplicates"
    ),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    similarity_threshold: float = Field(
        0.2,
        description="Cosine distance threshold (lower = more strict similarity, 0.2 means 80% similar)",
    ),
) -> str:
    """Check if a proposed PRD is similar to canonical project specs."""
    try:
        from .semantic_dedup import SemanticCacheError, find_duplicate_prds

        try:
            results = find_duplicate_prds(
                proposed_content, project_path, similarity_threshold
            )
        except SemanticCacheError as error:
            return _expected_error(f"Error checking for duplicates: {error}")
        if not results:
            return "No duplicates found."

        output = "Potential duplicates found:\n"
        for res in results:
            output += (
                f"- {res['filepath']} (Similarity: {res['similarity_score']:.2f})\n"
            )
        return output
    except ModuleNotFoundError as error:
        # Only a module the extra provides means the extra is missing. Any other
        # import failure is a broken install and must surface as itself.
        if error.name not in {"sentence_transformers", "numpy", "sqlite_vec"}:
            raise
        return _expected_error(
            "Error: Semantic search is an optional extra. Install "
            "aio-agentic-sdlc[semantic] to enable duplicate PRD detection."
        )
    except WorkspaceMigrationError as e:
        return _expected_error(f"Error checking for duplicates: {str(e)}")


@mcp.tool()
def validate_traceability(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Validate that every node named in source, agents and specs exists."""
    try:
        from .core import TraceabilityValidator
        from .guid_extractor import GuidExtractionError

        problems, notes = TraceabilityValidator(project_path).validate()
        lines = (
            ["Traceability problems found:", *problems]
            if problems
            else ["Traceability validation passed."]
        )
        if notes:
            lines += ["Not linked to a node (information only):", *notes]
        return "\n".join(lines)
    except GuidExtractionError as e:
        return _expected_error(f"Error validating traceability: {str(e)}")


@mcp.tool()
def reconcile_dags(
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
    max_items: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum evidence records returned; totals remain complete",
        ),
    ] = 100,
    max_candidates: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum candidate identities retained per evidence record",
        ),
    ] = 20,
    include_acceptance: Annotated[
        bool,
        Field(
            description=(
                "Grade each node's acceptance criteria against the project's "
                "evidence ledger; never changes a classification"
            ),
        ),
    ] = False,
) -> str:
    """Classify Intention/Reality identity evidence without mutating project state."""

    try:
        project_root = os.path.abspath(project_path)
        intention = DAGManager.load(os.path.join(project_root, INTENTION_DAG_FILE))
        reality = DAGManager.load(os.path.join(project_root, REALITY_DAG_FILE))
        evaluator = (
            EvidenceEvaluator(
                load_evidence_ledger(os.path.join(project_root, EVIDENCE_LEDGER_FILE)),
                project_root=project_root,
            )
            if include_acceptance
            else None
        )
        report = ReconciliationEngine(intention, reality, evidence=evaluator).analyze(
            max_items=max_items,
            max_candidates=max_candidates,
        )
        return json.dumps(report, indent=2)
    except (
        DAGValidationError,
        DAGNotFoundError,
        EvidenceError,
        ReconciliationError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error reconciling DAGs: {str(e)}")


@mcp.tool()
def visualize_dag(
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
    view: Annotated[
        str,
        Field(description="DAG view: intention, reality, or comparison"),
    ] = "comparison",
    focus_node_id: Annotated[
        str,
        Field(description="Optional canonical node GUID for a focused neighborhood"),
    ] = "",
    depth: Annotated[
        int,
        Field(ge=0, description="Incoming and outgoing neighborhood depth"),
    ] = 1,
    max_items: Annotated[
        int,
        Field(ge=1, description="Maximum records; totals remain complete"),
    ] = 100,
    max_edges: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum intended and observed relationships per collection",
        ),
    ] = 200,
    max_candidates: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum candidates and nested source locations per record",
        ),
    ] = 20,
    output_format: Annotated[
        str,
        Field(description="Output format: human, mermaid, or json"),
    ] = "human",
) -> str:
    """Render canonical DAG evidence without mutating project state."""

    try:
        engine = DAGVisualizationEngine.from_project(project_path)
        report = engine.build_report(
            view=view,
            focus_node_id=focus_node_id or None,
            depth=depth,
            max_items=max_items,
            max_edges=max_edges,
            max_candidates=max_candidates,
        )
        return render_dag(report, output_format)
    except (
        DAGValidationError,
        DAGVisualizationError,
        DAGNotFoundError,
        ReconciliationError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error visualizing DAGs: {str(e)}")


@mcp.tool()
def triage_reconciliation_drift(
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
    decisions_json: Annotated[
        str,
        Field(
            description=(
                "Optional digest-bound TriageDecisionSet JSON; leave empty to "
                "use the decisions recorded in the project's "
                ".aio-agentic-sdlc/changes/decisions.json"
            )
        ),
    ] = "",
    max_items: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum triage records returned; totals remain complete",
        ),
    ] = 100,
    include_acceptance: Annotated[
        bool,
        Field(
            description=(
                "Keep confirmed nodes whose acceptance criteria lack required "
                "evidence in triage, graded against the project's evidence ledger"
            ),
        ),
    ] = True,
) -> str:
    """Classify safe reconciliation work before backlog execution."""

    try:
        project_root = os.path.abspath(project_path)
        intention = DAGManager.load(os.path.join(project_root, INTENTION_DAG_FILE))
        reality = DAGManager.load(os.path.join(project_root, REALITY_DAG_FILE))
        decisions = (
            TriageDecisionSet.model_validate_json(decisions_json)
            if decisions_json.strip()
            else read_decisions(None, os.path.join(project_root, WORKSPACE_DIR))[0]
        )
        evaluator = (
            EvidenceEvaluator(
                load_evidence_ledger(os.path.join(project_root, EVIDENCE_LEDGER_FILE)),
                project_root=project_root,
            )
            if include_acceptance
            else None
        )
        report = DriftTriageEngine(intention, reality, evidence=evaluator).analyze(
            decisions=decisions,
            max_items=max_items,
        )
        return json.dumps(report, indent=2)
    except (
        DAGValidationError,
        DriftTriageError,
        DAGNotFoundError,
        EvidenceError,
        ReconciliationError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error triaging reconciliation drift: {str(e)}")


@mcp.tool()
def review_mapping(
    intent_id: Annotated[str, Field(description="Canonical Intention node GUID")],
    candidate_reality_id: Annotated[
        str | None,
        Field(
            description=(
                "Optional explicit current observed Reality GUID; omit for automatic "
                "name matching"
            )
        ),
    ] = None,
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
) -> str:
    """Return a human-first decision brief plus fresh source-bound audit evidence."""

    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        report = MappingEngine(project_path, intention_path).review(
            intent_id,
            candidate_reality_id=candidate_reality_id,
        )
        return json.dumps(report, indent=2)
    except (
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        MappingError,
        ValidationError,
        WorkspaceMigrationError,
    ) as e:
        return _expected_error(f"Error reviewing mapping: {str(e)}")
    except FileNotFoundError:
        return _expected_error(
            "Error reviewing mapping: required source was not found."
        )


@mcp.tool()
def approve_mapping(
    intent_id: Annotated[str, Field(description="Canonical Intention node GUID")],
    candidate_reality_id: Annotated[
        str, Field(description="Reality candidate GUID from the exact mapping review")
    ],
    evidence_digest: Annotated[
        str, Field(description="Evidence digest from the exact mapping review")
    ],
    approved_by: Annotated[
        str,
        Field(
            description="The approver's name, as they want it recorded. Never an email address"
        ),
    ],
    rationale: Annotated[str, Field(description="Reason for approving this mapping")],
    approved_at: Annotated[
        str | None,
        Field(description="Timezone-aware ISO-8601 time; leave out to use now"),
    ] = None,
    selection_mode: Annotated[
        str,
        Field(
            description=(
                "Selection mode from the exact review: automatic_name_match or "
                "explicit_observed_guid"
            )
        ),
    ] = "automatic_name_match",
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
) -> str:
    """Approve one fresh candidate and atomically persist verified source evidence."""

    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        approval = MappingApproval.model_validate(
            {
                "approved_by": person_name(approved_by),
                "approved_at": audit_time(approved_at, "approved_at"),
                "rationale": rationale,
            }
        )
        result = MappingEngine(project_path, intention_path).approve(
            intent_id,
            candidate_reality_id,
            evidence_digest,
            approval,
            selection_mode=selection_mode,
        )
        return json.dumps(result, indent=2)
    except (
        AuditTimeError,
        PersonNameError,
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        MappingError,
        ValidationError,
        WorkspaceMigrationError,
    ) as e:
        return _expected_error(f"Error approving mapping: {str(e)}")
    except FileNotFoundError:
        return _expected_error(
            "Error approving mapping: required source was not found."
        )


@mcp.tool()
def review_mapping_receipt(
    intent_id: Annotated[str, Field(description="Confirmed Intention node GUID")],
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
) -> str:
    """Review fresh maintenance evidence for one confirmed source receipt."""

    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        report = MappingEngine(project_path, intention_path).review_receipt_refresh(
            intent_id
        )
        return json.dumps(report, indent=2)
    except (
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        MappingError,
        ValidationError,
        WorkspaceMigrationError,
    ) as error:
        return _expected_error(f"Error reviewing mapping receipt: {str(error)}")
    except FileNotFoundError:
        return _expected_error(
            "Error reviewing mapping receipt: required source was not found."
        )


@mcp.tool()
def refresh_mapping_receipt(
    intent_id: Annotated[str, Field(description="Confirmed Intention node GUID")],
    evidence_digest: Annotated[
        str, Field(description="Evidence digest from the exact receipt review")
    ],
    approved_by: Annotated[
        str,
        Field(
            description="The approver's name, as they want it recorded. Never an email address"
        ),
    ],
    rationale: Annotated[str, Field(description="Reason for refreshing this receipt")],
    approved_at: Annotated[
        str | None,
        Field(description="Timezone-aware ISO-8601 time; leave out to use now"),
    ] = None,
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
) -> str:
    """Atomically refresh one confirmed source receipt from exact approved evidence."""

    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        approval = MappingApproval.model_validate(
            {
                "approved_by": person_name(approved_by),
                "approved_at": audit_time(approved_at, "approved_at"),
                "rationale": rationale,
            }
        )
        result = MappingEngine(project_path, intention_path).refresh_receipt(
            intent_id,
            evidence_digest,
            approval,
        )
        return json.dumps(result, indent=2)
    except (
        AuditTimeError,
        PersonNameError,
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        MappingError,
        ValidationError,
        WorkspaceMigrationError,
    ) as error:
        return _expected_error(f"Error refreshing mapping receipt: {str(error)}")
    except FileNotFoundError:
        return _expected_error(
            "Error refreshing mapping receipt: required source was not found."
        )


def _parse_intent(payload_json: str) -> IntentIR:
    try:
        payload = json.loads(payload_json)
    except json.JSONDecodeError as error:
        raise IntentStoreError(f"payload_json is not valid JSON: {error}") from error
    return IntentIR.model_validate(payload)


@mcp.tool()
def set_intent(
    node_id: str = Field(..., description="Canonical Intention DAG node GUID"),
    payload_json: str = Field(
        ..., description="Complete JSON-encoded Intent IR v1 payload"
    ),
    expected_revision: int = Field(
        ..., ge=0, description="Current revision, or zero for creation"
    ),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Create or revise one Intent IR payload with optimistic revision protection."""
    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        intent = _parse_intent(payload_json)
        revision = update_intent_file(
            intention_path,
            node_id,
            intent,
            expected_revision=expected_revision,
        )
        return f"Intent IR for node '{node_id}' saved at revision {revision}."
    except (
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        IntentStoreError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error setting Intent IR: {str(e)}")


@mcp.tool()
def create_intent_node(
    node_id: str = Field(..., description="Canonical Intention DAG node GUID"),
    node_type: str = Field(
        ...,
        description="Canonical DAG node type: "
        + ", ".join(kind.value for kind in NodeType),
    ),
    name: str = Field(..., description="Human-readable node name"),
    payload_json: str = Field(
        ..., description="Initial JSON-encoded Intent IR v1 payload"
    ),
    domain: str | None = Field(None, description="Optional architectural domain"),
    description: str | None = Field(None, description="Optional node description"),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Atomically create a canonical node with its initial Intent IR payload."""
    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        node = Node(
            id=node_id,
            type=node_type,
            name=name,
            domain=domain,
            description=description,
            intent=_parse_intent(payload_json),
        )
        create_with = initial_dag_metadata(intention_path)
        revision = create_intent_node_file(
            intention_path, node, create_with=create_with
        )
        return f"Node '{node_id}' created with Intent IR revision {revision}."
    except (
        DAGValidationError,
        DAGNotFoundError,
        GuardedPathError,
        IntentStoreError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error creating intent node: {str(e)}")


@mcp.tool()
def validate_intent(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    require_all: bool = Field(True, description="Require Intent IR on every node"),
) -> str:
    """Validate Intent IR payloads and coverage in the canonical Intention DAG."""
    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        manager = DAGManager.load(intention_path)
        manager.validate_intent_ir(require_all=require_all)
        return "Intent IR validation passed."
    except (DAGNotFoundError, DAGValidationError, ValidationError) as e:
        return _expected_error(f"Error validating Intent IR: {str(e)}")


@mcp.tool()
def check_intent_consistency(
    project_path: Annotated[
        str, Field(description="Absolute path to the project directory")
    ] = ".",
    max_items: Annotated[
        int,
        Field(
            ge=1,
            description="Maximum findings returned; totals remain complete",
        ),
    ] = 100,
) -> str:
    """Report internal contradictions in the Intention DAG without mutating it."""
    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        report = IntentConsistencyChecker(DAGManager.load(intention_path)).analyze(
            max_items=max_items
        )
        return json.dumps(report, indent=2)
    except (
        DAGNotFoundError,
        DAGValidationError,
        IntentConsistencyError,
        ValidationError,
    ) as e:
        return _expected_error(f"Error checking Intention DAG consistency: {str(e)}")


@mcp.tool()
def review_intent(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    node_id: str | None = Field(None, description="Optional node GUID to review"),
) -> str:
    """Render a human-readable review of canonical Intent IR payloads."""
    try:
        intention_path = os.path.join(os.path.abspath(project_path), INTENTION_DAG_FILE)
        return DAGManager.load(intention_path).render_intent_summary(node_id=node_id)
    except (DAGNotFoundError, DAGValidationError, ValidationError) as e:
        return _expected_error(f"Error reviewing Intent IR: {str(e)}")


@mcp.tool()
def promote_spec(
    feature_name: str = Field(
        ..., description="The name of the feature spec file (e.g. feature-123.md)"
    ),
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
) -> str:
    """Move a validated micro-spec from changes to canonical specs."""
    try:
        if Path(feature_name).name != feature_name or feature_name in {"", ".", ".."}:
            return _expected_error(
                "Error promoting spec: feature_name must be one file name without traversal."
            )

        project_root = guarded_directory_path(project_path)
        changes_dir = guarded_directory_path(project_root / CHANGES_DIR)
        specs_dir = guarded_directory_path(project_root / SPECS_DIR)
        src_path = guarded_file_path(changes_dir / feature_name)
        dst_path = guarded_file_path(specs_dir / feature_name)
        lock_path = guarded_file_path(
            project_root / ".aio-agentic-sdlc" / ".spec-promotion.lock",
            create_parent=True,
        )

        with FileLock(lock_path, timeout=30, preserve_lock_file=True):
            src_path = guarded_file_path(src_path)
            dst_path = guarded_file_path(dst_path)
            if not src_path.exists():
                return _expected_error(
                    f"Error: Spec '{feature_name}' not found in {CHANGES_DIR}/."
                )
            if dst_path.exists():
                return _expected_error(
                    f"Error promoting spec: Spec '{feature_name}' already exists in {SPECS_DIR}/."
                )
            source_stat = os.stat(src_path, follow_symlinks=False)
            source_identity = _stat_identity(source_stat)
            source_mode = stat.S_IMODE(source_stat.st_mode)
            recovery_directory = _promotion_recovery_directory(project_root)
            temp_path = _copy_regular_file_to_atomic_temp(
                src_path,
                recovery_directory,
            )
            destination_fd: int | None = None
            destination_identity: tuple[int, int] | None = None
            source_digest: str | None = None
            source_backup: Path | None = None
            try:
                src_path = guarded_file_path(src_path)
                if not _path_matches_regular_identity(src_path, source_identity):
                    raise PromotionError("spec source changed during promotion")
                dst_path = guarded_file_path(dst_path)
                if dst_path.exists():
                    raise PromotionError("spec destination changed during promotion")
                _install_spec_no_replace(temp_path, dst_path)

                destination_fd, committed_stat = _open_verified_regular_leaf(dst_path)
                destination_identity = _stat_identity(committed_stat)
                source_digest = _descriptor_sha256(destination_fd)
                dst_path = guarded_file_path(dst_path)
                if not _path_matches_regular_identity(dst_path, destination_identity):
                    raise PromotionError("spec destination changed during promotion")

                src_path = guarded_file_path(src_path)
                if not _regular_leaf_matches_snapshot(
                    src_path,
                    identity=source_identity,
                    mode=source_mode,
                    sha256=source_digest,
                ):
                    raise PromotionError("spec source changed during promotion")
                dst_path = guarded_file_path(dst_path)
                if not _path_matches_regular_identity(dst_path, destination_identity):
                    raise PromotionError("spec destination changed during promotion")

                source_backup = _reserve_promotion_recovery_leaf(
                    recovery_directory,
                    feature_name,
                    suffix=".source-backup",
                )
                _move_source_to_promotion_backup(src_path, source_backup)
                if not _regular_leaf_matches_snapshot(
                    source_backup,
                    identity=source_identity,
                    mode=source_mode,
                    sha256=source_digest,
                ):
                    raise PromotionError(
                        "spec source changed during promotion; recovery artifact retained"
                    )
                if os.path.lexists(src_path):
                    raise PromotionError("spec source path changed during promotion")

                dst_path = guarded_file_path(dst_path)
                if not _path_matches_regular_identity(dst_path, destination_identity):
                    raise PromotionError("spec destination changed during promotion")
                if not _regular_leaf_matches_snapshot(
                    source_backup,
                    identity=source_identity,
                    mode=source_mode,
                    sha256=source_digest,
                ):
                    raise PromotionError(
                        "spec source recovery identity changed during promotion"
                    )
                if not _regular_leaf_matches_snapshot(
                    dst_path,
                    identity=destination_identity,
                    mode=source_mode,
                    sha256=source_digest,
                ):
                    raise PromotionError("spec destination changed during promotion")
            except Exception as transition_error:
                rollback_error: Exception | None = None
                source_recovery_copy: Path | None = None
                if destination_fd is not None:
                    try:
                        source_recovery_copy = _copy_regular_file_from_fd_to_recovery(
                            destination_fd,
                            src_path,
                            source_mode,
                            recovery_directory,
                        )
                    except Exception as error:
                        rollback_error = error
                    os.close(destination_fd)
                    destination_fd = None
                if source_digest is not None and rollback_error is None:
                    try:
                        _move_spec_leaf_to_recovery(
                            dst_path,
                            recovery_directory,
                            feature_name,
                            suffix=".destination-rollback",
                        )
                        # Retain the retired leaf whether it is ours or a concurrent
                        # replacement. Source recovery uses the independent backup.
                    except Exception as error:
                        rollback_error = error
                source_is_expected = (
                    source_digest is not None
                    and _regular_leaf_matches_snapshot(
                        src_path,
                        identity=source_identity,
                        mode=source_mode,
                        sha256=source_digest,
                    )
                )
                backup_is_expected = (
                    source_backup is not None
                    and source_digest is not None
                    and _regular_leaf_matches_snapshot(
                        source_backup,
                        identity=source_identity,
                        mode=source_mode,
                        sha256=source_digest,
                    )
                )
                if not source_is_expected and rollback_error is None:
                    if backup_is_expected:
                        try:
                            _restore_source_no_replace(source_backup, src_path)
                            if not _regular_leaf_matches_snapshot(
                                src_path,
                                identity=source_identity,
                                mode=source_mode,
                                sha256=source_digest,
                            ):
                                raise PromotionError(
                                    "spec source changed during rollback"
                                )
                        except Exception as error:
                            rollback_error = error
                    elif source_recovery_copy is not None:
                        try:
                            _restore_source_no_replace(source_recovery_copy, src_path)
                            if not _regular_leaf_matches_content(
                                src_path,
                                mode=source_mode,
                                sha256=source_digest,
                            ):
                                raise PromotionError(
                                    "spec source changed during rollback"
                                )
                        except Exception as error:
                            rollback_error = error

                if destination_fd is not None:
                    os.close(destination_fd)
                    destination_fd = None
                if rollback_error is not None:
                    raise PromotionError(
                        "spec promotion rollback failed closed; recovery copy retained"
                    ) from rollback_error
                raise transition_error
            finally:
                if destination_fd is not None:
                    os.close(destination_fd)

        if not dst_path.exists():
            return _expected_error(
                f"Error promoting spec: '{feature_name}' did not remain in "
                f"{SPECS_DIR}/ after promotion; check the promotion recovery directory."
            )
        return f"Successfully promoted spec '{feature_name}' to {SPECS_DIR}/."
    except (
        GuardedPathError,
        PromotionError,
        WorkspaceMigrationError,
    ) as e:
        return _expected_error(f"Error promoting spec: {str(e)}")
    except FileNotFoundError:
        return _expected_error(
            "Error promoting spec: required project artifact was not found."
        )
    except OSError:
        return _expected_error("Error promoting spec: filesystem transition failed.")


@mcp.tool()
def generate_reality(
    project_path: str = Field(
        ".", description="Absolute path to the project directory"
    ),
    output: str = Field(
        REALITY_DAG_FILE, description="Output filename for the Reality DAG"
    ),
    system: str = Field(
        "system_root", description="System root context for DAG generation"
    ),
) -> str:
    """Scan the codebase and update the Reality DAG in-process."""
    try:
        project_root = guarded_directory_path(project_path)
        requested_output = Path(output)
        output_path = (
            requested_output
            if requested_output.is_absolute()
            else project_root / requested_output
        )
        output_path = Path(os.path.abspath(output_path))
        if not _is_within(output_path, project_root):
            return _expected_error(
                "Error generating Reality DAG: output resolves outside of the project root."
            )
        protected_reason = _protected_output_reason(
            project_root,
            output_path,
            allow_reality_dag=True,
        )
        if protected_reason:
            return _expected_error(f"Error generating Reality DAG: {protected_reason}.")
        output_path = guarded_file_path(output_path, create_parent=True)

        with dag_file_lock(output_path) as locked_output:
            reality = RealityDAGGenerator(
                str(project_root),
                system,
            ).generate()
            reality.save(str(guarded_file_path(locked_output)))
        notice = unread_notice(project_root)
        return f"Reality DAG successfully generated at {output}." + (
            f" {notice}" if notice else ""
        )
    except (
        DAGValidationError,
        GuardedPathError,
        WorkspaceMigrationError,
    ) as e:
        return _expected_error(f"Error generating Reality DAG: {str(e)}")
    except (OSError, ValueError):
        return _expected_error("Error generating Reality DAG: generation failed.")


def main():
    mcp.run()


if __name__ == "__main__":
    main()
