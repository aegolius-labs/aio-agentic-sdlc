"""`validate_traceability` reports broken links and nothing else.

Intent without an implementation, and code no node asks for, are the diff. They
are not traceability problems.
"""

import pytest

from aio_agentic_sdlc.core import TraceabilityValidator
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node, NodeType
from aio_agentic_sdlc.mcp_server import validate_traceability
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator
from aio_agentic_sdlc.workspace import (
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    SPECS_DIR,
)

BUILT = "1d9a3b52-7f0e-4a7c-9d3e-5b0c8a7f6e11"
WANTED = "2e8a1562-7e77-4402-992f-f461e8c7161f"
UNKNOWN = "7f1c1f5e-3d0b-4a52-9d0f-0c6c1f0a9b11"


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "export.py").write_text(
        f"# aio-sdlc-node: {BUILT}\nclass Export:\n    pass\n\n\n"
        "def nobody_asked_for_this():\n    pass\n",
        encoding="utf-8",
    )
    spec = tmp_path / SPECS_DIR / "export" / "prd.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(f"---\nnode_id: {BUILT}\n---\n# Export\n", encoding="utf-8")
    DAGManager(
        Metadata(name="Shop", version="1.0"),
        [
            Node(id=BUILT, type=NodeType.COMPONENT, name="Export"),
            Node(id=WANTED, type=NodeType.COMPONENT, name="Import"),
        ],
        [],
    ).save(str(tmp_path / INTENTION_DAG_FILE))
    RealityDAGGenerator(str(tmp_path), "Shop").generate().save(
        str(tmp_path / REALITY_DAG_FILE)
    )
    return tmp_path


def test_the_diff_is_not_a_traceability_problem(project):
    assert TraceabilityValidator(project).validate() == ([], [])
    assert validate_traceability(str(project)) == "Traceability validation passed."


def test_a_link_to_an_unknown_node_is_a_problem_wherever_it_is(project):
    (project / "src" / "rogue.py").write_text(
        f"# aio-sdlc-node: {UNKNOWN}\nclass Rogue:\n    pass\n", encoding="utf-8"
    )
    agent = project / ".agents" / "agents" / "helper" / "agent.md"
    agent.parent.mkdir(parents=True)
    agent.write_text(
        f"---\nname: helper\nmetadata:\n  node_id: {UNKNOWN}\n---\n", encoding="utf-8"
    )
    (project / SPECS_DIR / "export" / "task.md").write_text(
        f"---\naio-sdlc-node: '{UNKNOWN.upper()}'\n---\n", encoding="utf-8"
    )

    problems, _ = TraceabilityValidator(project).validate()

    for place in ("src/rogue.py:1", "helper/agent.md:4", "specs/export/task.md"):
        assert any(place in p and "does not define" in p for p in problems), place
    assert validate_traceability(str(project)).startswith("Traceability problems")


def test_a_node_claimed_twice_or_malformed_is_a_problem(project):
    (project / "src" / "copy.py").write_text(
        f"# aio-sdlc-node: {BUILT}\nclass Copy:\n    pass\n", encoding="utf-8"
    )
    (project / "src" / "typo.py").write_text(
        "# aio-sdlc-node: 1d9a3b52\nclass Typo:\n    pass\n", encoding="utf-8"
    )

    problems, _ = TraceabilityValidator(project).validate()

    assert len(problems) == 2
    assert "src/typo.py:1 has a malformed node marker" in problems[0]
    assert "claimed more than once" in problems[1]


def test_a_spec_that_names_no_node_is_only_noted(project):
    (project / SPECS_DIR / "idea.md").write_text("# An idea\n", encoding="utf-8")

    problems, notes = TraceabilityValidator(project).validate()

    assert problems == []
    assert notes == [f"{SPECS_DIR}/idea.md does not name an Intention node"]
