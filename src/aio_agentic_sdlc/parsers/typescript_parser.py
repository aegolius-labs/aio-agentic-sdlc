"""Observe TypeScript and JavaScript in the same ontology as Python (ONTOLOGY-AC1/AC2).

The TypeScript parser emits only the core concepts the Python parser emits:
a `module` node per file, `component` (or `entity`) nodes for classes,
`component` nodes for functions and methods, `contains` edges from scope to
symbol, and `depends_on` edges for imports. Source locations use the same
`class` and `function` symbol kinds.

Concepts with no Python counterpart (interfaces, type aliases, enums,
declaration files) are not observed, so nothing TypeScript-specific reaches the
core schema. Identity works the same way: a `// aio-sdlc-node: <uuid>` comment
on the line directly above a definition, or above its decorators and `export`,
gives that definition the Intention node's GUID. A marker anywhere else at the
top of the file names the module.

JavaScript is read the same way, with the TSX grammar because any JavaScript file
may hold JSX. CommonJS counts too: `require` is an import, and a class or function
assigned to `module.exports` or `exports.name` is a definition. A JavaScript file
beside a TypeScript file of the same name is its compiled output and is left out.

Endpoint detection is Python-only for now: TypeScript routes are framework
specific, so TypeScript functions are always components.
"""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

import tree_sitter_typescript as tstypescript
from tree_sitter import Language, Node, Parser

from aio_agentic_sdlc.dag_models import EdgeType, NodeType
from aio_agentic_sdlc.source_locations import SourceLocation
from aio_agentic_sdlc.source_markers import (
    JAVASCRIPT_SUFFIXES,
    TYPESCRIPT_SUFFIXES,
    canonical_line_comment_marker,
    module_annotation_line,
    uses_tsx_grammar,
)

from .base import BaseFileParser

TYPESCRIPT_LANGUAGE = Language(tstypescript.language_typescript())
TSX_LANGUAGE = Language(tstypescript.language_tsx())
_CLASS_TYPES = {"class_declaration", "abstract_class_declaration"}
_FUNCTION_TYPES = {"function_declaration", "generator_function_declaration"}
_FUNCTION_VALUES = {"arrow_function", "function_expression", "generator_function"}
_CLASS_VALUES = {"class"}
_VARIABLE_TYPES = {"lexical_declaration", "variable_declaration"}
_ENTITY_BASES = {"BaseModel", "Model", "Entity"}
_DEFINITION_TYPES = {
    "export_statement",
    *_VARIABLE_TYPES,
    *_CLASS_TYPES,
    *_FUNCTION_TYPES,
}
_STRUCTURAL_CONTAINERS = {
    "statement_block",
    "if_statement",
    "else_clause",
    "try_statement",
    "catch_clause",
    "finally_clause",
}


def _text(node: Node) -> str:
    return node.text.decode("utf-8")


def _jsdoc_text(comment: str) -> str | None:
    if not comment.startswith("/**"):
        return None
    body = comment[3:-2] if comment.endswith("*/") else comment[3:]
    lines = [re.sub(r"^\s*\*?\s?", "", line).rstrip() for line in body.splitlines()]
    text = "\n".join(lines).strip()
    return text or None


def is_declaration_file(file_path: str) -> bool:
    return file_path.casefold().endswith((".d.ts", ".d.tsx", ".d.mts", ".d.cts"))


def is_generated_file(file_path: str) -> bool:
    """Whether a JavaScript file is output: minified, or compiled from TypeScript."""

    stem, extension = os.path.splitext(file_path)
    if extension not in JAVASCRIPT_SUFFIXES:
        return False
    return stem.endswith(".min") or any(
        os.path.isfile(stem + suffix) for suffix in (".ts", ".tsx", ".mts", ".cts")
    )


def _exported_value(node: Node) -> tuple[str, Node] | None:
    """Return the name and value of `exports.name = value`.

    `module.exports = value` counts when the class or function has a name.
    """

    if node.type != "expression_statement" or not node.named_children:
        return None
    assignment = node.named_children[0]
    if assignment.type != "assignment_expression":
        return None
    value = assignment.child_by_field_name("right")
    if value.type not in _FUNCTION_VALUES | _CLASS_VALUES:
        return None
    target = _text(assignment.child_by_field_name("left"))
    match = re.fullmatch(r"(?:module\.)?exports\.([A-Za-z_$][\w$]*)", target)
    if match:
        return match[1], value
    name = value.child_by_field_name("name")
    if target == "module.exports" and name is not None:
        return _text(name), value
    return None


def _is_definition(node: Node) -> bool:
    return node.type in _DEFINITION_TYPES or _exported_value(node) is not None


# aio-sdlc-mapping-approval: {"candidate_reality_id":"b0475f18-b4db-52d6-a4b0-fb04296e17cf","identity_approval":{"approved_at":"2026-12-25T05:03:32.825046+00:00","approved_by":"Felix","candidate_reality_id":"b0475f18-b4db-52d6-a4b0-fb04296e17cf","evidence_digest":"ffc424d3f470f1653807bf1e7d9d4c0152e1e68bbda6b1212e3346e856565ad2","intent_id":"15302505-8828-525a-bebb-f72621f467a1","rationale":"TypeScriptParser emits the shared core ontology for the second language, which is what this node added. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","schema_version":1,"source_path":"src/aio_agentic_sdlc/parsers/typescript_parser.py","source_sha256":"2f300eb9aea82542a72504c4df9a043d1efd03b0c10310a9f5e25514c800c4c2","symbol_kind":"class","symbol_name":"TypeScriptParser","symbol_sha256":"b572b47c54084b3aa0948b813766d37cfc4a8e5c152bfbdc3ebfd4f4c09be8f3"},"intent_id":"15302505-8828-525a-bebb-f72621f467a1","maintenance_approval":{"approved_at":"2026-12-29T06:03:27.347746+00:00","approved_by":"Felix","evidence_digest":"ee96ba131278ab58d68d209b51b071cb22273f0ebe2b7ded59775c48b056043c","rationale":"The same parser now also reads JavaScript, CommonJS exports included. Recommended by Claude and recorded under Felix's 2026-12-22 instruction to go with Claude's recommendations on all decisions (cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf). He did not review it individually.","supersedes_receipt_sha256":"8a813ec1834d4b6905b572e935e77864beb9db610f817232c619894a54750b2b"},"schema_version":2,"source_path":"src/aio_agentic_sdlc/parsers/typescript_parser.py","source_sha256":"93c133bfd65da5fb4f716f0d0a5479d4fd554b277ef4cf8772247b62bfb76df9","symbol_kind":"class","symbol_name":"TypeScriptParser","symbol_sha256":"9ff7ae840ea7cadc17daf1d5b43f3994c92f71de82897039f85145ca50bf196d"}
# aio-sdlc-node: 15302505-8828-525a-bebb-f72621f467a1
class TypeScriptParser(BaseFileParser):
    """Parse one TypeScript or JavaScript file into Reality nodes and edges."""

    def __init__(self):
        self.parsers = {
            suffix: Parser(
                TSX_LANGUAGE if uses_tsx_grammar(suffix) else TYPESCRIPT_LANGUAGE
            )
            for suffix in TYPESCRIPT_SUFFIXES
        }

    def parse(self, generator, file_path: str):
        if is_declaration_file(file_path) or is_generated_file(file_path):
            return
        extension = os.path.splitext(file_path)[1].casefold()
        parser = self.parsers.get(extension)
        if parser is None:
            return
        try:
            raw_content = Path(file_path).read_bytes()
            content = raw_content.decode("utf-8")
        except UnicodeDecodeError:
            return

        tree = parser.parse(raw_content)
        lines = content.splitlines()
        source_sha256 = hashlib.sha256(raw_content).hexdigest()
        root = tree.root_node

        module_uuid = None
        module_line = module_annotation_line(content)
        for child in root.named_children:
            if child.type != "comment":
                continue
            marker = canonical_line_comment_marker(_text(child))
            if marker is None:
                continue
            following = child.next_named_sibling
            adjacent = (
                following is not None
                and _is_definition(following)
                and following.start_point.row == child.end_point.row + 1
            )
            if not adjacent:
                module_uuid = marker
                module_line = child.start_point.row + 1
                break

        module_id = (
            module_uuid if module_uuid else generator._resolve_module_id(file_path)
        )
        generator._add_node(
            id=module_id,
            node_type=NodeType.MODULE,
            name=os.path.basename(file_path),
            description=f"Module {module_id}",
            explicit_identity=module_uuid is not None,
            source_location=SourceLocation(
                path=generator._source_path(file_path),
                symbol_kind="module",
                symbol_name=os.path.basename(file_path),
                definition_line=1,
                marker_line=module_line,
                source_sha256=source_sha256,
            ),
        )
        generator._add_edge("system_root", module_id, EdgeType.CONTAINS)

        visitor = TypeScriptVisitor(
            generator,
            module_id,
            file_path=file_path,
            lines=lines,
            source_sha256=source_sha256,
        )
        for child in root.named_children:
            visitor.visit(child)


class TypeScriptVisitor:
    def __init__(self, generator, module_id, *, file_path, lines, source_sha256):
        self.generator = generator
        self.module_id = module_id
        self.scope_stack = [module_id]
        self.file_path = file_path
        self.lines = lines
        self.source_sha256 = source_sha256

    @property
    def current_scope(self) -> str:
        return self.scope_stack[-1]

    # Identity and documentation -------------------------------------------

    def _identity(self, outer: Node) -> tuple[str | None, int]:
        """Return the marker above a definition and the line it claims."""

        row = outer.start_point.row
        marker = None
        if row > 0:
            marker = canonical_line_comment_marker(self.lines[row - 1])
        return marker, (row if marker is not None else row + 1)

    def _description(self, outer: Node, fallback: str) -> str:
        sibling = outer.prev_named_sibling
        while sibling is not None and sibling.type == "comment":
            text = _text(sibling)
            if canonical_line_comment_marker(text) is None:
                return _jsdoc_text(text) or fallback
            sibling = sibling.prev_named_sibling
        return fallback

    def _location(self, outer, node, kind, name) -> SourceLocation:
        _, marker_line = self._identity(outer)
        return SourceLocation(
            path=self.generator._source_path(self.file_path),
            symbol_kind=kind,
            symbol_name=name,
            definition_line=node.start_point.row + 1,
            marker_line=marker_line,
            source_sha256=self.source_sha256,
        )

    def _add_symbol(self, outer, node, *, kind, name, node_type, fallback):
        marker, _ = self._identity(outer)
        symbol_id = marker or f"{self.current_scope}.{name}"
        self.generator._add_node(
            id=symbol_id,
            node_type=node_type,
            name=name,
            description=self._description(outer, fallback),
            explicit_identity=marker is not None,
            source_location=self._location(outer, node, kind, name),
        )
        self.generator._add_edge(self.current_scope, symbol_id, EdgeType.CONTAINS)
        return symbol_id

    # Traversal --------------------------------------------------------------

    def visit(self, node: Node, outer: Node | None = None):
        outer = outer or node
        if node.type == "export_statement":
            declaration = node.child_by_field_name("declaration")
            if declaration is not None:
                self.visit(declaration, outer)
            if node.child_by_field_name("source") is not None:
                self._import(node)
        elif node.type in _CLASS_TYPES:
            self._class(node, outer)
        elif node.type in _FUNCTION_TYPES:
            self._function(node, outer)
        elif node.type in _VARIABLE_TYPES:
            self._required(node)
            self._function_constants(node, outer)
        elif node.type == "expression_statement":
            self._assigned_export(node)
        elif node.type == "import_statement":
            self._import(node)
        elif node.type in _STRUCTURAL_CONTAINERS:
            for child in node.named_children:
                self.visit(child)

    def _assigned_export(self, node: Node):
        exported = _exported_value(node)
        if exported is None:
            return
        name, value = exported
        if value.type in _CLASS_VALUES:
            self._class(value, node, name)
        else:
            self._named_function(name, node, node)

    def _class(self, node: Node, outer: Node, name: str | None = None):
        name_node = node.child_by_field_name("name")
        if name is None and name_node is None:
            return
        name = name or _text(name_node)
        node_type = (
            NodeType.ENTITY if self._extends_entity(node) else NodeType.COMPONENT
        )
        class_id = self._add_symbol(
            outer,
            node,
            kind="class",
            name=name,
            node_type=node_type,
            fallback=f"Class {name}",
        )
        body = node.child_by_field_name("body")
        if body is None:
            return
        self.scope_stack.append(class_id)
        decorators: list[Node] = []
        for child in body.named_children:
            if child.type == "decorator":
                decorators.append(child)
                continue
            if child.type == "method_definition":
                self._method(child, decorators[0] if decorators else child)
            decorators = []
        self.scope_stack.pop()

    def _extends_entity(self, node: Node) -> bool:
        for child in node.named_children:
            if child.type != "class_heritage":
                continue
            for clause in child.named_children:
                if clause.type != "extends_clause":
                    continue
                value = clause.child_by_field_name("value")
                if value is not None and _text(value) in _ENTITY_BASES:
                    return True
        return False

    def _method(self, node: Node, outer: Node):
        name_node = node.child_by_field_name("name")
        if name_node is None or name_node.type == "private_property_identifier":
            return
        name = _text(name_node)
        if name.startswith("_"):
            return
        if any(
            child.type == "accessibility_modifier" and _text(child) != "public"
            for child in node.children
        ):
            return
        self._add_symbol(
            outer,
            node,
            kind="function",
            name=name,
            node_type=NodeType.COMPONENT,
            fallback=f"Function {name}",
        )

    def _function(self, node: Node, outer: Node):
        name_node = node.child_by_field_name("name")
        if name_node is not None:
            self._named_function(_text(name_node), node, outer)

    def _named_function(self, name: str, node: Node, outer: Node):
        if name.startswith("_"):
            return
        self._add_symbol(
            outer,
            node,
            kind="function",
            name=name,
            node_type=NodeType.COMPONENT,
            fallback=f"Function {name}",
        )

    def _function_constants(self, node: Node, outer: Node):
        declarators = [
            c for c in node.named_children if c.type == "variable_declarator"
        ]
        if len(declarators) != 1:
            return
        declarator = declarators[0]
        name_node = declarator.child_by_field_name("name")
        value = declarator.child_by_field_name("value")
        if name_node is None or name_node.type != "identifier":
            return
        if value is None or value.type not in _FUNCTION_VALUES:
            return
        self._named_function(_text(name_node), node, outer)

    # Imports ----------------------------------------------------------------

    def _import(self, node: Node):
        source = node.child_by_field_name("source")
        if source is not None:
            self._import_from(source)

    def _required(self, node: Node):
        """Read `const x = require("./x")`, also with a property taken from it."""

        for declarator in node.named_children:
            value = declarator.child_by_field_name("value")
            while value is not None and value.type == "member_expression":
                value = value.child_by_field_name("object")
            if value is None or value.type != "call_expression":
                continue
            function = value.child_by_field_name("function")
            arguments = value.child_by_field_name("arguments")
            if _text(function) != "require" or arguments is None:
                continue
            if arguments.named_children and arguments.named_children[0].type == (
                "string"
            ):
                self._import_from(arguments.named_children[0])

    def _import_from(self, source: Node):
        fragment = next(
            (c for c in source.named_children if c.type == "string_fragment"), None
        )
        if fragment is None:
            return
        target = self._resolve_import(_text(fragment))
        self.generator._add_import(self.module_id, [[target]])

    def _resolve_import(self, specifier: str) -> str:
        """Resolve a relative import to the module id its file would have."""

        if not specifier.startswith((".", "/")):
            return specifier
        base = os.path.normpath(
            os.path.join(os.path.dirname(self.file_path), specifier)
        )
        stem, extension = os.path.splitext(base)
        candidates = []
        if extension in TYPESCRIPT_SUFFIXES:
            candidates += [stem + ext for ext in TYPESCRIPT_SUFFIXES]
        candidates += [base + ext for ext in TYPESCRIPT_SUFFIXES]
        candidates += [os.path.join(base, "index" + ext) for ext in TYPESCRIPT_SUFFIXES]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return self.generator._resolve_module_id(candidate)
        return specifier


def parse_typescript(content: bytes, *, tsx: bool = False):
    """Parse TypeScript (or TSX) bytes with the grammar Reality uses."""

    return Parser(TSX_LANGUAGE if tsx else TYPESCRIPT_LANGUAGE).parse(content)


class _SpanRecorder(TypeScriptVisitor):
    """Walk exactly the definitions Reality observes and record their spans."""

    def __init__(self):
        super().__init__(None, "module", file_path="", lines=[], source_sha256="")
        self.spans: list[tuple[str, str, int, int]] = []
        self.nodes: list[tuple[Node, Node]] = []

    def _add_symbol(self, outer, node, *, kind, name, node_type, fallback):
        self.nodes.append((outer, node))
        self.spans.append(
            (
                kind,
                name,
                outer.start_point.row + 1,
                max(outer.end_point.row, node.end_point.row) + 1,
            )
        )
        return f"{self.current_scope}.{name}"

    def _import_from(self, source):
        return None


def definition_spans(content: bytes, *, tsx: bool = False):
    """Return ``(kind, name, first_line, last_line)`` for each observed definition.

    The first line is where the definition starts, its decorators or
    ``export`` included, which is where a mapping marker is placed above it.
    """

    recorder = _SpanRecorder()
    for child in parse_typescript(content, tsx=tsx).root_node.named_children:
        recorder.visit(child)
    return recorder.spans


def _signature(node: Node) -> str:
    """The definition's header: its source up to the body, on one line."""

    body = node.child_by_field_name("body")
    if node.type in _VARIABLE_TYPES or node.type == "expression_statement":
        if node.type == "expression_statement":
            _, value = _exported_value(node)
        else:
            value = node.named_children[0].child_by_field_name("value")
        body = value.child_by_field_name("body") if value is not None else None
    end = body.start_byte if body is not None else node.end_byte
    header = node.text[: end - node.start_byte].decode("utf-8")
    header = " ".join(header.split())
    for suffix in ("=>", "{", "="):
        header = header.removesuffix(suffix).rstrip()
    return header


def definition_summary(
    content: bytes, *, tsx: bool, kind: str, name: str, first_line: int
) -> dict | None:
    """Describe the one observed definition that starts at ``first_line``.

    Returns its signature, JSDoc text and, for a class, its public methods, or
    ``None`` when no single definition matches.
    """

    recorder = _SpanRecorder()
    for child in parse_typescript(content, tsx=tsx).root_node.named_children:
        recorder.visit(child)
    matches = [
        recorder.nodes[index]
        for index, span in enumerate(recorder.spans)
        if span[0] == kind and span[1] == name and span[2] == first_line
    ]
    if len(matches) != 1:
        return None
    outer, node = matches[0]
    sibling = outer.prev_named_sibling
    docstring = None
    while sibling is not None and sibling.type == "comment":
        text = _text(sibling)
        if canonical_line_comment_marker(text) is None:
            docstring = _jsdoc_text(text)
            break
        sibling = sibling.prev_named_sibling
    members = []
    if kind == "class":
        for (member_outer, member), span in zip(recorder.nodes, recorder.spans):
            if (
                member.type == "method_definition"
                and member.parent is not None
                and (member.parent.parent == node)
            ):
                members.append(
                    {"name": span[1], "signature": _signature(member), "line": span[2]}
                )
    return {"signature": _signature(node), "docstring": docstring, "members": members}
