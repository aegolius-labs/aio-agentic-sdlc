"""Reality reports which modules import which, circles included."""

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.dag_manager import DAGManager, DAGValidationError
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Metadata, Node, NodeType
from aio_agentic_sdlc.dag_visualization import DAGVisualizationEngine
from aio_agentic_sdlc.drift_triage import DriftTriageEngine
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator

MAPPED = "1d9a3b52-7f0e-4a7c-9d3e-5b0c8a7f6e11"


def _generate(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    generator = RealityDAGGenerator(str(root), "Shop")
    reality = generator.generate()
    paths = {
        uid: location.path
        for uid, locations in generator.source_locations.items()
        for location in locations
        if location.symbol_kind == "module"
    }
    return reality, {
        (paths[edge.source], paths[edge.target])
        for edge in reality.edges
        if edge.type == EdgeType.DEPENDS_ON
    }


@pytest.mark.parametrize(
    ("statement", "target"),
    [
        ("import shop.prices", "src/shop/prices.py"),
        ("import shop.prices as p", "src/shop/prices.py"),
        ("from shop.prices import total", "src/shop/prices.py"),
        ("from shop import prices", "src/shop/prices.py"),
        ("from shop import VERSION", "src/shop/__init__.py"),
        ("from . import prices", "src/shop/prices.py"),
        ("from .prices import total", "src/shop/prices.py"),
        ("from .prices import *", "src/shop/prices.py"),
        ("from .tax import rate", "src/shop/tax/__init__.py"),
        ("from .tax import vat", "src/shop/tax/vat.py"),
    ],
)
def test_python_imports_resolve_in_a_src_layout(tmp_path, statement, target):
    _, imports = _generate(
        tmp_path,
        {
            "src/shop/__init__.py": "VERSION = 1\n",
            "src/shop/prices.py": "def total():\n    pass\n",
            "src/shop/tax/__init__.py": "rate = 1\n",
            "src/shop/tax/vat.py": "",
            "src/shop/orders.py": f"{statement}\n",
        },
    )

    assert imports == {("src/shop/orders.py", target)}


def test_imports_from_a_parent_package_a_script_and_outside_the_project(tmp_path):
    _, imports = _generate(
        tmp_path,
        {
            "src/shop/__init__.py": "",
            "src/shop/json.py": "",
            "src/shop/prices.py": "import json\nimport requests\n",
            "src/shop/tax/__init__.py": "",
            "src/shop/tax/vat.py": "from ..prices import total\nfrom .... import x\n",
            "tools/report.py": "import helper\nfrom shop import prices\n",
            "tools/helper.py": "",
        },
    )

    assert imports == {
        ("src/shop/tax/vat.py", "src/shop/prices.py"),
        ("tools/report.py", "tools/helper.py"),
        ("tools/report.py", "src/shop/prices.py"),
    }


def test_a_mapped_module_keeps_its_dependencies(tmp_path):
    reality, imports = _generate(
        tmp_path,
        {
            "shop/prices.py": f'# aio-sdlc-node: {MAPPED}\n"""Prices."""\n',
            "shop/orders.py": "from shop.prices import total\n",
            "web/prices.ts": f"// aio-sdlc-node: {MAPPED[:-1]}2\n\nimport './a';\n",
            "web/a.ts": "import { x } from './prices';\n",
        },
    )

    assert ("shop/orders.py", "shop/prices.py") in imports
    assert ("web/a.ts", "web/prices.ts") in imports
    assert reality.get_node(MAPPED).type == NodeType.MODULE


CIRCLES = {
    "Python": {"a.py": "import b\n", "b.py": "import a\n"},
    "TypeScript": {"a.ts": "import './b';\n", "b.ts": "import './a';\n"},
}


@pytest.mark.parametrize("language", CIRCLES)
def test_code_that_imports_in_a_circle_can_still_be_triaged(tmp_path, language):
    reality, imports = _generate(tmp_path, CIRCLES[language])
    intention = DAGManager(Metadata(name="Shop", version="1.0"), [], [])

    assert len(imports) == 2
    assert DriftTriageEngine(intention, reality).analyze()["summary"]
    DAGVisualizationEngine(intention, reality)

    path = tmp_path / "reality.yaml"
    reality.save(str(path))
    refused = CliRunner().invoke(cli, ["validate", "--file", str(path)])
    accepted = CliRunner().invoke(cli, ["validate", "--file", str(path), "--reality"])
    assert refused.exit_code == 1
    assert accepted.exit_code == 0, accepted.output


def test_containment_must_still_be_acyclic_in_reality():
    ids = [MAPPED, f"{MAPPED[:-1]}2"]
    nodes = [Node(id=i, type=NodeType.MODULE, name=i[-1]) for i in ids]
    edges = [
        Edge(source=a, target=b, type=EdgeType.CONTAINS)
        for a, b in (ids, reversed(ids))
    ]
    reality = DAGManager(Metadata(name="Shop", version="1.0"), nodes, edges)

    with pytest.raises(DAGValidationError, match="Cycle"):
        reality.validate(observed=True)
