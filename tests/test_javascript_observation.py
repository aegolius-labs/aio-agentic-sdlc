"""JavaScript is observed like TypeScript, and unread languages are named."""

import pytest

from aio_agentic_sdlc.dag_models import EdgeType
from aio_agentic_sdlc.guid_extractor import scan_project
from aio_agentic_sdlc.reality_dag_generator import (
    RealityDAGGenerator,
    unread_languages,
    unread_notice,
)

GUID = "33333333-3333-4333-8333-333333333333"


def _write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _observe(root):
    manager = RealityDAGGenerator(str(root), "Shop").generate()
    names = {node.id: node.name for node in manager.nodes.values()}
    edges = {(names[e.source], e.type, names[e.target]) for e in manager.edges}
    return list(names.values()), edges


@pytest.mark.parametrize("extension", ["js", "jsx", "mjs"])
def test_modules_classes_and_functions_are_observed(tmp_path, extension):
    _write(
        tmp_path,
        {
            f"src/cart.{extension}": (
                f'import {{ price }} from "./price.{extension}";\n'
                "export class Cart { total() { return price(); } }\n"
                "export const empty = () => new Cart();\n"
            ),
            f"src/price.{extension}": "export function price() { return 1; }\n",
        },
    )
    names, edges = _observe(tmp_path)

    assert {"Cart", "total", "empty", "price"} <= set(names)
    depends = [(a, b) for a, kind, b in edges if kind == EdgeType.DEPENDS_ON]
    assert depends == [(f"cart.{extension}", f"price.{extension}")]


def test_commonjs_exports_and_requires_are_observed(tmp_path):
    _write(
        tmp_path,
        {
            "lib/index.js": (
                'const view = require("./view");\n'
                "var older = function () { return view; };\n"
                "exports.render = function () { return older(); };\n"
                "module.exports.Page = class { show() {} };\n"
            ),
            "lib/view.js": "module.exports = function View() {};\n",
        },
    )
    names, edges = _observe(tmp_path)

    assert {"older", "render", "Page", "show", "View"} <= set(names)
    assert ("index.js", EdgeType.DEPENDS_ON, "view.js") in edges


def test_a_marker_in_javascript_is_an_identity(tmp_path):
    _write(tmp_path, {"a.js": f"// aio-sdlc-node: {GUID}\nclass Cart {{}}\n"})

    manager = RealityDAGGenerator(str(tmp_path), "Shop").generate()

    assert manager.nodes[GUID].name == "Cart"
    assert GUID in str(scan_project(str(tmp_path)))


def test_a_script_beside_a_python_module_is_another_module(tmp_path):
    _write(tmp_path, {"app.py": "def a(): pass\n", "app.js": "function a() {}\n"})

    names, _ = _observe(tmp_path)

    assert {"app.py", "app.js"} <= set(names) and names.count("a") == 2


def test_what_the_project_did_not_write_by_hand_is_left_out(tmp_path):
    code = "class Hidden {}\n"
    _write(
        tmp_path,
        {
            "app.js": "class Shown {}\n",
            "vendor.min.js": code,
            "node_modules/x/index.js": code,
            "__tests__/app.js": code,
            "app.test.mjs": code,
            "lib.ts": "export class Lib {}\n",
            "lib.js": code,
            "myenv/pyvenv.cfg": "",
            "myenv/x.py": "class Hidden: pass\n",
        },
    )
    names, _ = _observe(tmp_path)

    assert {"Shown", "Lib"} <= set(names)
    assert "Hidden" not in names


def test_unread_languages_are_counted_and_named(tmp_path):
    _write(
        tmp_path,
        {
            "a.go": "package main\n",
            "b.go": "package main\n",
            "C.java": "class C {}\n",
            "app.js": "",
            "node_modules/x/y.go": "",
        },
    )
    assert unread_languages(tmp_path) == {"Go": 2, "Java": 1}
    assert "Go (2 files), Java (1 file)" in unread_notice(tmp_path)

    (tmp_path / "read").mkdir()
    assert unread_notice(tmp_path / "read") is None
