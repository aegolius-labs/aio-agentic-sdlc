# aio-sdlc-mapping-approval: {"approved_at":"2026-12-22T05:48:02+00:00","approved_by":"Felix","candidate_reality_id":"77759c7c-420b-572a-a765-65c3d3479dd5","evidence_digest":"cae9195285f098f8eeb56f920bed565978d7cf0ed52a7b474dc83900f9c557c3","intent_id":"7418a0a0-0d7e-45ba-94a3-b388cfa0ec5f","rationale":"visitors.py walks the parsed Python tree and creates the Reality nodes. Agent frontmatter is turned into nodes by the Markdown Parser instead. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/parsers/visitors.py","source_sha256":"3bbeabcc8517cdb4d8e923293536b1dec705b71a32a0dff90776d667db26e066","symbol_kind":"module","symbol_name":"visitors.py","symbol_sha256":"3bbeabcc8517cdb4d8e923293536b1dec705b71a32a0dff90776d667db26e066"}
# aio-sdlc-node: 7418a0a0-0d7e-45ba-94a3-b388cfa0ec5f
from typing import List

from tree_sitter import Node

from aio_agentic_sdlc.dag_models import EdgeType, NodeType
from aio_agentic_sdlc.source_locations import SourceLocation
from aio_agentic_sdlc.source_markers import canonical_node_marker

HTTP_METHOD_DECORATORS = {"get", "post", "put", "delete", "patch"}
"""HTTP verbs that only route a request in the attribute form, such as ``@app.get``."""

UNQUALIFIED_ROUTE_DECORATORS = {"route", "endpoint"}
"""Route decorators unambiguous enough to classify in the bare form."""

STRUCTURAL_CONTAINER_TYPES = {
    "module",
    "block",
    "if_statement",
    "elif_clause",
    "else_clause",
    "try_statement",
    "except_clause",
    "finally_clause",
    "with_statement",
    "for_statement",
    "while_statement",
    "match_statement",
    "case_clause",
}


def _docstring_text(string_node: Node) -> str:
    """Return a docstring literal's body without its prefix or delimiters.

    Only the string_start and string_end tokens are removed, so a prefix such
    as ``r`` goes with the opening quotes, and a quote that belongs to the
    content, as in ``'''Say "hi".'''``, is kept.
    """

    start = next((c for c in string_node.children if c.type == "string_start"), None)
    end = next((c for c in string_node.children if c.type == "string_end"), None)
    source = string_node.text
    if start is not None and end is not None:
        offset = string_node.start_byte
        source = source[start.end_byte - offset : end.start_byte - offset]
    text = source.decode("utf8")
    # Normalize line endings so a CRLF checkout yields the same Reality as LF.
    return text.replace("\r\n", "\n").replace("\r", "\n")


class TreeSitterVisitor:
    def __init__(
        self,
        generator,
        module_id: str,
        *,
        file_path: str,
        content: str,
        source_sha256: str,
    ):
        self.generator = generator
        self.module_id = module_id
        self.current_scope = module_id
        self.scope_stack = [module_id]
        self.file_path = file_path
        self.lines = content.splitlines()
        self.source_sha256 = source_sha256

    def _definition_identity(self, node: Node, decorators: List[Node]):
        marker_row = min(
            [
                node.start_point.row,
                *(decorator.start_point.row for decorator in decorators),
            ]
        )
        marker = None
        if marker_row > 0:
            marker = canonical_node_marker(self.lines[marker_row - 1])
        marker_line = marker_row if marker is not None else marker_row + 1
        return marker, marker_line

    def _source_location(
        self,
        *,
        node: Node,
        decorators: List[Node],
        symbol_kind: str,
        symbol_name: str,
    ) -> SourceLocation:
        _, marker_line = self._definition_identity(node, decorators)
        return SourceLocation(
            path=self.generator._source_path(self.file_path),
            symbol_kind=symbol_kind,
            symbol_name=symbol_name,
            definition_line=node.start_point.row + 1,
            marker_line=marker_line,
            source_sha256=self.source_sha256,
        )

    def visit(self, node: Node):
        if node.type == "class_definition":
            self.visit_class_definition(node, [])
        elif node.type in ("function_definition", "async_function_definition"):
            self.visit_function_definition(node, [])
        elif node.type == "decorated_definition":
            self.visit_decorated_definition(node)
        elif node.type == "import_statement":
            self.visit_import_statement(node)
        elif node.type == "import_from_statement":
            self.visit_import_from_statement(node)
        elif node.type in STRUCTURAL_CONTAINER_TYPES:
            for child in node.children:
                if child.is_named:
                    self.visit(child)

    def visit_decorated_definition(self, node: Node):
        decorators = []
        for child in node.children:
            if child.type == "decorator":
                decorators.append(child)

        for child in node.children:
            if child.type == "class_definition":
                self.visit_class_definition(child, decorators)
            elif child.type in ("function_definition", "async_function_definition"):
                self.visit_function_definition(child, decorators)

    def visit_class_definition(self, node: Node, decorators: List[Node]):
        name_node = node.child_by_field_name("name")
        if not name_node:
            return
        name = name_node.text.decode("utf8")
        marker, _ = self._definition_identity(node, decorators)
        class_id = marker or f"{self.current_scope}.{name}"

        is_entity = False
        superclasses_node = node.child_by_field_name("superclasses")
        if superclasses_node:
            for child in superclasses_node.children:
                if child.type == "identifier":
                    base_name = child.text.decode("utf8")
                    if base_name in ["BaseModel", "Model", "Entity"]:
                        is_entity = True

        node_type = NodeType.ENTITY if is_entity else NodeType.COMPONENT

        docstring = f"Class {name}"
        body = node.child_by_field_name("body")
        if body and len(body.children) > 0:
            first_stmt = body.children[0]
            if first_stmt.type == "expression_statement":
                first_expr = first_stmt.children[0]
                if first_expr.type == "string":
                    docstring = _docstring_text(first_expr)

        self.generator._add_node(
            id=class_id,
            node_type=node_type,
            name=name,
            description=docstring,
            explicit_identity=marker is not None,
            source_location=self._source_location(
                node=node,
                decorators=decorators,
                symbol_kind="class",
                symbol_name=name,
            ),
        )
        self.generator._add_edge(self.current_scope, class_id, EdgeType.CONTAINS)

        self.scope_stack.append(class_id)
        self.current_scope = class_id

        if body:
            for child in body.children:
                if child.is_named:
                    self.visit(child)

        self.scope_stack.pop()
        self.current_scope = self.scope_stack[-1]

    def _extract_decorator_refs(self, decorators: List[Node]) -> List[tuple[bool, str]]:
        """Return each decorator as ``(is_attribute_qualified, final_name)``.

        The qualifier carries the meaning: ``@app.patch("/x")`` routes an HTTP
        request while ``@patch("target")`` from ``unittest.mock`` replaces an
        object. Both reduce to the name ``patch``, so the bare form must stay
        distinguishable from the attribute form.
        """

        refs: List[tuple[bool, str]] = []
        for dec in decorators:
            for child in dec.children:
                if child.type == "identifier":
                    refs.append((False, child.text.decode("utf8")))
                elif child.type == "attribute":
                    attr_name = child.child_by_field_name("attribute")
                    if attr_name:
                        refs.append((True, attr_name.text.decode("utf8")))
                elif child.type == "call":
                    func = child.child_by_field_name("function")
                    if func:
                        if func.type == "identifier":
                            refs.append((False, func.text.decode("utf8")))
                        elif func.type == "attribute":
                            attr_name = func.child_by_field_name("attribute")
                            if attr_name:
                                refs.append((True, attr_name.text.decode("utf8")))
        return refs

    def _extract_decorator_names(self, decorators: List[Node]) -> List[str]:
        return [name for _, name in self._extract_decorator_refs(decorators)]

    def visit_function_definition(self, node: Node, decorators: List[Node]):
        name_node = node.child_by_field_name("name")
        if not name_node:
            return

        name = name_node.text.decode("utf8")
        if name.startswith("_") and name != "__init__":
            return

        marker, _ = self._definition_identity(node, decorators)
        func_id = marker or f"{self.current_scope}.{name}"

        is_endpoint = False
        for qualified, decorator in self._extract_decorator_refs(decorators):
            if decorator in UNQUALIFIED_ROUTE_DECORATORS:
                is_endpoint = True
            elif qualified and decorator in HTTP_METHOD_DECORATORS:
                # Only the attribute form routes a request. A bare call such as
                # unittest.mock's @patch("target") shares the name but not the
                # meaning, and previously classified every mock-decorated test
                # function as an endpoint.
                is_endpoint = True

        node_type = NodeType.ENDPOINT if is_endpoint else NodeType.COMPONENT

        docstring = f"Function {name}"
        body = node.child_by_field_name("body")
        if body and len(body.children) > 0:
            first_stmt = body.children[0]
            if first_stmt.type == "expression_statement":
                first_expr = first_stmt.children[0]
                if first_expr.type == "string":
                    docstring = _docstring_text(first_expr)

        self.generator._add_node(
            id=func_id,
            node_type=node_type,
            name=name,
            description=docstring,
            explicit_identity=marker is not None,
            source_location=self._source_location(
                node=node,
                decorators=decorators,
                symbol_kind="function",
                symbol_name=name,
            ),
        )
        self.generator._add_edge(self.current_scope, func_id, EdgeType.CONTAINS)

    def visit_import_statement(self, node: Node):
        for child in node.children:
            if child.type == "dotted_name":
                imported_module = child.text.decode("utf8")
                self.generator._add_edge(
                    self.module_id, imported_module, EdgeType.DEPENDS_ON
                )
            elif child.type == "aliased_import":
                for subchild in child.children:
                    if subchild.type == "dotted_name":
                        imported_module = subchild.text.decode("utf8")
                        self.generator._add_edge(
                            self.module_id, imported_module, EdgeType.DEPENDS_ON
                        )
                        break

    def visit_import_from_statement(self, node: Node):
        module_name_node = node.child_by_field_name("module_name")
        if module_name_node:
            imported_module = module_name_node.text.decode("utf8")
            self.generator._add_edge(
                self.module_id, imported_module, EdgeType.DEPENDS_ON
            )
        else:
            for child in node.children:
                if child.type == "dotted_name":
                    imported_module = child.text.decode("utf8")
                    self.generator._add_edge(
                        self.module_id, imported_module, EdgeType.DEPENDS_ON
                    )
                    break
