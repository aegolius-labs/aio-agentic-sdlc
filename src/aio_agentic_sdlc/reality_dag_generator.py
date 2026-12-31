import os
import re
from collections import Counter
from typing import Any, Dict, List

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Metadata, NodeType
from aio_agentic_sdlc.dag_models import Node as DAGNode
from aio_agentic_sdlc.parsers.factory import ParserFactory
from aio_agentic_sdlc.source_locations import SourceLocation
from aio_agentic_sdlc.source_markers import JAVASCRIPT_SUFFIXES

IGNORED_DIRECTORIES = {
    ".aio-agentic-sdlc",
    ".aio-sdlc",  # Deprecated state directory; exclude during migration cleanup.
    ".git",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".qa-sandbox",
    ".ruff_cache",
    ".tox",
    ".uv-cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "htmlcov",
    "lcov-report",
    ".next",
    ".nuxt",
    ".svelte-kit",
    "bower_components",
    "node_modules",
    "site-packages",
}


TEST_DIRECTORIES = {"test", "tests", "__tests__"}

TEST_FILENAME_PREFIXES = ("test_", "conftest")
TEST_FILENAME_SUFFIXES = ("_test.py",)
_SCRIPT_TEST = re.compile(r"\.(?:test|spec)\.[cm]?[jt]sx?")

# Source this generator can't read yet. Code in it looks missing, so a person has
# to be told before that is taken for a fact.
UNREAD_LANGUAGES = {
    ".c": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".cs": "C#",
    ".dart": "Dart",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".go": "Go",
    ".java": "Java",
    ".kt": "Kotlin",
    ".php": "PHP",
    ".rb": "Ruby",
    ".rs": "Rust",
    ".scala": "Scala",
    ".svelte": "Svelte",
    ".swift": "Swift",
    ".vue": "Vue",
}


def is_ignored_directory(directory: str, parent: str | os.PathLike = "") -> bool:
    """Return whether one directory is outside deterministic Reality evidence.

    With its ``parent``, a Python virtual environment is recognized under any name.
    """

    normalized = directory.casefold()
    return (
        normalized in IGNORED_DIRECTORIES
        or normalized.endswith(".egg-info")
        or bool(parent)
        and os.path.isfile(os.path.join(parent, directory, "pyvenv.cfg"))
    )


_is_ignored_directory = is_ignored_directory


def is_test_directory(directory: str) -> bool:
    """Return whether one directory name holds tests rather than the system itself."""

    return directory.casefold() in TEST_DIRECTORIES


def is_test_file(filename: str) -> bool:
    """Return whether one file name holds tests rather than the system itself."""

    normalized = filename.casefold()
    return (
        normalized.startswith(TEST_FILENAME_PREFIXES)
        or normalized.endswith(TEST_FILENAME_SUFFIXES)
        or _SCRIPT_TEST.search(normalized) is not None
    )


def _walk_source(root_dir: str):
    """Yield (directory, sorted file names) for the system's own files."""

    for root, dirs, files in os.walk(root_dir):
        # Tests are evidence *about* the system, not the system itself, so
        # they belong to the QA evidence layer rather than to Reality. See
        # doc/authority-model.md.
        dirs[:] = sorted(
            directory
            for directory in dirs
            if not is_ignored_directory(directory, root)
            and not is_test_directory(directory)
        )
        yield root, sorted(file for file in files if not is_test_file(file))


def unread_languages(root_dir: str | os.PathLike) -> dict[str, int]:
    """Count the project's source files in languages Reality can't read."""

    counts = Counter(
        UNREAD_LANGUAGES[extension]
        for _, files in _walk_source(os.fspath(root_dir))
        for file in files
        if (extension := os.path.splitext(file)[1].casefold()) in UNREAD_LANGUAGES
    )
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def unread_notice(root_dir: str | os.PathLike, to_person: bool = False) -> str | None:
    """Say which languages are left out and what that means, or None."""

    counts = unread_languages(root_dir)
    if not counts:
        return None
    listed = ", ".join(
        f"{name} ({count} file{'s' if count != 1 else ''})"
        for name, count in counts.items()
    )
    if to_person:
        return (
            f"Not read yet: {listed}. Anything written in it looks missing here, so "
            "you may be asked whether you have it already."
        )
    return (
        f"Not read yet: {listed}. Anything written in it looks missing here. Look for "
        "it in the code before you authorize work, and classify what is already built "
        "as framework_tooling_drift."
    )


def _module_name(rel_path: str) -> str:
    """Return a module's dotted name.

    A JavaScript module keeps its extension, so that `app.js` beside `app.py` is
    another module.
    """

    stem, extension = os.path.splitext(rel_path)
    kept = rel_path if extension in JAVASCRIPT_SUFFIXES else stem
    return kept.replace(os.sep, ".").replace("/", ".")


# aio-sdlc-mapping-approval: {"candidate_reality_id":"5f9d3dc7-cd7e-5402-86cd-356a4b6846fb","identity_approval":{"approved_at":"2026-08-13T19:29:14.286017-04:00","approved_by":"Felix","candidate_reality_id":"5f9d3dc7-cd7e-5402-86cd-356a4b6846fb","evidence_digest":"506a82e619bca8370b7af081f885edaa08bea033761e11a5b30924066e73b9f5","intent_id":"0fea8fea-9a23-404b-a16b-a9c9c3990e1b","rationale":"Approved the RealityDAGGenerator source identity; responsibility and public API match the reviewed Intention node.","schema_version":1,"source_path":"src/aio_agentic_sdlc/reality_dag_generator.py","source_sha256":"c688f5fe800d8178dae6bb861f71b8ac59e6015165e346bdecb647966371e242","symbol_kind":"class","symbol_name":"RealityDAGGenerator"},"intent_id":"0fea8fea-9a23-404b-a16b-a9c9c3990e1b","maintenance_approval":{"approved_at":"2026-12-29T06:03:22.608143+00:00","approved_by":"Felix","evidence_digest":"9403fd76ed2c848a20b11bd485495cfa3cd607466cf27ee24d685c6b9b3ac2be","rationale":"The same generator now also walks JavaScript and leaves out virtual environments. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"caca15cc9389e1a97d0bf680e7a1b2a1bbd84601f69e162196108889a1078585"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/reality_dag_generator.py","source_sha256":"c1382ad8004aa1648cded6608e5a79cad1518facae7d986135699acdefb9db16","symbol_kind":"class","symbol_name":"RealityDAGGenerator","symbol_sha256":"1777a9d449907cb17ddc62ce06c821b86fd075ebf154748c5282c3140fd8df63"}
# aio-sdlc-node: 0fea8fea-9a23-404b-a16b-a9c9c3990e1b
class RealityDAGGenerator:
    """
    Generates a Reality DAG by statically analyzing source code.
    Implements a tree-sitter parser to be stack-agnostic.
    """

    def __init__(self, root_dir: str, system_name: str = "System"):
        self.root_dir = os.path.abspath(root_dir)
        self.system_name = system_name
        self.nodes: Dict[str, DAGNode] = {}
        self.edges: List[Edge] = []
        self.source_locations: Dict[str, List[SourceLocation]] = {}

        # Imports wait until every module is known (see _connect_imports).
        self.imports: List[tuple[str, List[List[str]]]] = []

        self.parser_factory = ParserFactory()

        # Add system node
        self._add_node(
            id="system_root",
            node_type=NodeType.SYSTEM,
            name=self.system_name,
            description="Root project system",
        )

    def _id_to_uuid(self, id_str: str) -> str:
        import uuid

        id_str = str(id_str)
        try:
            uuid.UUID(id_str)
            return id_str
        except ValueError:
            return str(uuid.uuid5(uuid.NAMESPACE_DNS, id_str))

    def _add_node(
        self,
        id: str,
        node_type: NodeType,
        name: str,
        domain: str = None,
        description: str = None,
        attributes: Dict[str, Any] = None,
        source_location: SourceLocation = None,
        explicit_identity: bool = False,
    ):
        uid = self._id_to_uuid(id)
        if explicit_identity and uid in self.nodes:
            existing_locations = self.source_locations.get(uid, [])
            if source_location not in existing_locations:
                existing = (
                    ", ".join(
                        f"{location.path}:{location.marker_line}"
                        for location in existing_locations
                    )
                    or f"existing {self.nodes[uid].type.value} node"
                )
                current = (
                    f"{source_location.path}:{source_location.marker_line}"
                    if source_location is not None
                    else "unknown source"
                )
                raise ValueError(
                    f"canonical source marker collides with existing identity {uid}: "
                    f"{existing} and {current}"
                )
        if uid not in self.nodes:
            self.nodes[uid] = DAGNode(
                id=uid,
                type=node_type,
                name=name,
                domain=domain,
                description=description,
                attributes=attributes,
            )
        if source_location is not None:
            locations = self.source_locations.setdefault(uid, [])
            if source_location not in locations:
                locations.append(source_location)
                locations.sort(
                    key=lambda location: (
                        location.path,
                        location.marker_line,
                        location.symbol_kind,
                    )
                )
        return uid

    def _add_edge(
        self, source: str, target: str, edge_type: EdgeType, description: str = None
    ):
        u_source = self._id_to_uuid(source)
        u_target = self._id_to_uuid(target)
        for edge in self.edges:
            if (
                edge.source == u_source
                and edge.target == u_target
                and edge.type == edge_type
            ):
                return
        self.edges.append(
            Edge(
                source=u_source,
                target=u_target,
                type=edge_type,
                description=description,
            )
        )

    def _resolve_module_id(self, file_path: str) -> str:
        return _module_name(os.path.relpath(file_path, self.root_dir))

    def _add_import(self, module_id: str, candidates: List[List[str]]):
        """Note that a module imports something.

        ``candidates`` lists, for each imported thing, the dotted names it can
        have, most likely first. Names outside the project are ignored.
        """

        self.imports.append((module_id, candidates))

    def _connect_imports(self):
        """Turn the noted imports into `depends_on` edges between modules.

        A module is found by its path even when an approved mapping gave it the
        GUID of its Intention node.
        """

        modules = {}
        for uid, locations in self.source_locations.items():
            for location in locations:
                if location.symbol_kind == "module":
                    modules[_module_name(location.path)] = uid
        seen = set()
        for module_id, imported in self.imports:
            source = self._id_to_uuid(module_id)
            for names in imported:
                target = next(
                    (
                        modules[found]
                        for name in names
                        for found in (name, f"{name}.__init__")
                        if found in modules
                    ),
                    None,
                )
                if target in (None, source) or (source, target) in seen:
                    continue
                seen.add((source, target))
                self.edges.append(
                    Edge(source=source, target=target, type=EdgeType.DEPENDS_ON)
                )

    def _source_path(self, file_path: str) -> str:
        return os.path.relpath(file_path, self.root_dir).replace(os.sep, "/")

    def generate(self) -> DAGManager:
        for root, files in _walk_source(self.root_dir):
            for file in files:
                parser = self.parser_factory.get_parser(os.path.splitext(file)[1])
                if parser:
                    parser.parse(self, os.path.join(root, file))

        self._connect_imports()

        metadata = Metadata(name=self.system_name, version="1.0.0")
        return DAGManager(
            metadata=metadata, nodes=list(self.nodes.values()), edges=self.edges
        )
