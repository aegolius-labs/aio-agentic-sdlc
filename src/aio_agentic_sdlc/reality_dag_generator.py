import os
from typing import Any, Dict, List

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Metadata, NodeType
from aio_agentic_sdlc.dag_models import Node as DAGNode
from aio_agentic_sdlc.parsers.factory import ParserFactory
from aio_agentic_sdlc.source_locations import SourceLocation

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
    "node_modules",
}


TEST_DIRECTORIES = {"test", "tests"}

TEST_FILENAME_PREFIXES = ("test_", "conftest")
TEST_FILENAME_SUFFIXES = (
    "_test.py",
    ".test.ts",
    ".spec.ts",
    ".test.tsx",
    ".spec.tsx",
)


def is_ignored_directory(directory: str) -> bool:
    """Return whether one directory name is outside deterministic Reality evidence."""

    normalized = directory.casefold()
    return normalized in IGNORED_DIRECTORIES or normalized.endswith(".egg-info")


_is_ignored_directory = is_ignored_directory


def is_test_directory(directory: str) -> bool:
    """Return whether one directory name holds tests rather than the system itself."""

    return directory.casefold() in TEST_DIRECTORIES


def is_test_file(filename: str) -> bool:
    """Return whether one file name holds tests rather than the system itself."""

    normalized = filename.casefold()
    return normalized.startswith(TEST_FILENAME_PREFIXES) or normalized.endswith(
        TEST_FILENAME_SUFFIXES
    )


# aio-sdlc-mapping-approval: {"candidate_reality_id":"5f9d3dc7-cd7e-5402-86cd-356a4b6846fb","identity_approval":{"approved_at":"2026-08-13T19:29:14.286017-04:00","approved_by":"Felix","candidate_reality_id":"5f9d3dc7-cd7e-5402-86cd-356a4b6846fb","evidence_digest":"506a82e619bca8370b7af081f885edaa08bea033761e11a5b30924066e73b9f5","intent_id":"0fea8fea-9a23-404b-a16b-a9c9c3990e1b","rationale":"Approved the RealityDAGGenerator source identity; responsibility and public API match the reviewed Intention node.","schema_version":1,"source_path":"src/aio_agentic_sdlc/reality_dag_generator.py","source_sha256":"c688f5fe800d8178dae6bb861f71b8ac59e6015165e346bdecb647966371e242","symbol_kind":"class","symbol_name":"RealityDAGGenerator"},"intent_id":"0fea8fea-9a23-404b-a16b-a9c9c3990e1b","maintenance_approval":{"approved_at":"2026-12-22T08:52:49+00:00","approved_by":"Felix","evidence_digest":"72a67e2f36bb77ee1a153d92205442ce3524dc898f58db70b43ddfd9f0bd0d70","rationale":"Same symbol, still the node's implementation; it now resolves imports between modules. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"8e7c0f3ec2151bb992e6bfb26d1e98d2f05e1f6d9841ace582d83b8a7b3ab06f"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/reality_dag_generator.py","source_sha256":"46ef0b38f324585a169fdc51c0f4f4c5864521f56eb43bce7fbc88cc3ef8cbbc","symbol_kind":"class","symbol_name":"RealityDAGGenerator","symbol_sha256":"ffbffbf410a201ec13d312d8d9526d2dba292d5f4c3764d2f45ba25d19c90062"}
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
        rel_path = os.path.relpath(file_path, self.root_dir)
        module_path, _ = os.path.splitext(rel_path)
        return module_path.replace(os.sep, ".")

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
                    dotted = os.path.splitext(location.path)[0].replace("/", ".")
                    modules[dotted] = uid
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
        for root, dirs, files in os.walk(self.root_dir):
            # Tests are evidence *about* the system, not the system itself, so
            # they belong to the QA evidence layer rather than to Reality. See
            # doc/authority-model.md.
            dirs[:] = sorted(
                directory
                for directory in dirs
                if not is_ignored_directory(directory)
                and not is_test_directory(directory)
            )

            for file in sorted(files):
                if is_test_file(file):
                    continue
                _, ext = os.path.splitext(file)
                parser = self.parser_factory.get_parser(ext)
                if parser:
                    file_path = os.path.join(root, file)
                    parser.parse(self, file_path)

        self._connect_imports()

        metadata = Metadata(name=self.system_name, version="1.0.0")
        return DAGManager(
            metadata=metadata, nodes=list(self.nodes.values()), edges=self.edges
        )
