"""Mapping a node to a whole file: a module or an agent definition.

A class or function receipt binds to one definition. A module or an agent is
the whole file, so its receipt sits at the top and any other edit to the file
makes it stale.
"""

import pytest
import yaml

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node, NodeType
from aio_agentic_sdlc.guid_extractor import scan_project
from aio_agentic_sdlc.mapping import MappingEngine, MappingError
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator
from aio_agentic_sdlc.source_markers import mapping_receipt_freshness
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE
from tests.test_source_identity_maintenance import INTENT_ID, _approval

SYSTEM = "Whole-file mapping"
AGENT = (
    "---\n"
    'name: "reviewer"\n'
    'description: "Reviews changes. # not a comment"\n'
    "tools:\n"
    "  - view_file\n"
    "---\n"
    "Review the change.\n"
)
PYTHON = (
    "#!/usr/bin/env python3\n"
    "# -*- coding: utf-8 -*-\n"
    '"""Checks tokens."""\n'
    "\n"
    "\n"
    "def verify(token):\n"
    "    return bool(token)\n"
)
TYPESCRIPT = 'import { a } from "./a";\n\nexport function verify() {\n  return a;\n}\n'

CASES = {
    "agent": (".agents/agents/reviewer/agent.md", AGENT, "reviewer", 1),
    "python": ("src/tokens.py", PYTHON, "tokens.py", 2),
    "typescript": ("src/tokens.ts", TYPESCRIPT, "tokens.ts", 0),
}


def _project(tmp_path, path, content, kind):
    source = tmp_path / path
    source.parent.mkdir(parents=True)
    source.write_bytes(content.encode("utf-8"))
    intention = tmp_path / INTENTION_DAG_FILE
    intention.parent.mkdir(parents=True)
    DAGManager(
        Metadata(name=SYSTEM, version="1.0"),
        [Node(id=INTENT_ID, type=kind, name="Wanted Thing", description="Wanted.")],
        [],
    ).save(str(intention))
    return MappingEngine(tmp_path, intention), source


def _reality(tmp_path):
    return RealityDAGGenerator(str(tmp_path), SYSTEM).generate()


def _approve(tmp_path, engine, name):
    observed = next(n.id for n in _reality(tmp_path).nodes.values() if n.name == name)
    review = engine.review(INTENT_ID, candidate_reality_id=observed)
    assert review["approval"]["supported"], review["approval"]["blockers"]
    engine.approve(
        INTENT_ID,
        observed,
        review["evidence_digest"],
        _approval(),
        selection_mode="explicit_observed_guid",
    )
    return review


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("case", CASES)
def test_a_whole_file_is_mapped_checked_and_refreshed(tmp_path, case, newline):
    path, content, name, first_line = CASES[case]
    content = content.replace("\n", newline)
    kind = NodeType.AGENT if case == "agent" else NodeType.MODULE
    engine, source = _project(tmp_path, path, content, kind)

    _approve(tmp_path, engine, name)

    lines = source.read_bytes().decode("utf-8").splitlines(keepends=True)
    assert "aio-sdlc-mapping-approval:" in lines[first_line]
    assert lines[first_line + 1].strip().endswith(f"aio-sdlc-node: {INTENT_ID}")
    del lines[first_line : first_line + 2]
    assert "".join(lines) == content
    assert _reality(tmp_path).nodes[INTENT_ID].name == name
    assert [m["guid"] for m in scan_project(tmp_path)["markers"]] == [INTENT_ID]
    assert mapping_receipt_freshness(source.read_bytes(), path)["status"] == "fresh"

    source.write_bytes(source.read_bytes() + b"\n")
    assert engine.check_receipts()["summary"]["stale"] == 1
    review = engine.review_receipt_refresh(INTENT_ID)
    engine.refresh_receipt(INTENT_ID, review["evidence_digest"], _approval())
    assert engine.check_receipts()["summary"] == {"fresh": 1, "stale": 0, "invalid": 0}


def test_an_agent_stays_readable_and_reviewable_after_mapping(tmp_path):
    path, content, name, _ = CASES["agent"]
    engine, source = _project(tmp_path, path, content, NodeType.AGENT)

    review = _approve(tmp_path, engine, name)

    implementation = review["decision_brief"]["implementation"]
    assert implementation["docstring"] == "Reviews changes. # not a comment"
    assert [t["name"] for t in implementation["public_api"]["items"]] == ["view_file"]
    frontmatter = source.read_text(encoding="utf-8").split("---", 2)[1]
    assert yaml.safe_load(frontmatter) == yaml.safe_load(content.split("---", 2)[1])


def test_renaming_a_mapped_agent_needs_a_new_review(tmp_path):
    path, content, name, _ = CASES["agent"]
    engine, source = _project(tmp_path, path, content, NodeType.AGENT)
    _approve(tmp_path, engine, name)

    source.write_bytes(
        source.read_bytes().replace(b'name: "reviewer"', b'name: "writer"')
    )

    report = mapping_receipt_freshness(source.read_bytes(), path)
    assert report["status"] == "stale"
    assert "no longer defines agent 'reviewer'" in report["error"]


def test_a_module_marker_never_claims_the_definition_below_it(tmp_path):
    content = "def verify(token):\n    return bool(token)\n"
    engine, source = _project(tmp_path, "src/tokens.py", content, NodeType.MODULE)

    with pytest.raises(MappingError):
        _approve(tmp_path, engine, "tokens.py")

    assert source.read_text(encoding="utf-8") == content


def test_an_agent_that_already_declares_a_node_is_not_claimed_twice(tmp_path):
    other = "7f1c1f5e-3d0b-4a52-9d0f-0c6c1f0a9b11"
    path, content, name, _ = CASES["agent"]
    content = content.replace("tools:", f"metadata:\n  node_id: {other}\ntools:")
    engine, _ = _project(tmp_path, path, content, NodeType.AGENT)

    review = engine.review(INTENT_ID, candidate_reality_id=other)

    assert not review["approval"]["supported"]
    assert "already has a canonical source marker" in review["approval"]["blockers"][0]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("case", CASES)
def test_other_line_endings_are_not_a_change(tmp_path, case, newline):
    path, content, name, _ = CASES[case]
    kind = NodeType.AGENT if case == "agent" else NodeType.MODULE
    content = content.replace("\n", newline)
    engine, source = _project(tmp_path, path, content, kind)
    _approve(tmp_path, engine, name)

    text = source.read_bytes().replace(b"\r\n", b"\n")
    for checkout in (text, text.replace(b"\n", b"\r\n")):
        report = mapping_receipt_freshness(checkout, path)
        assert (report["status"], report["file_changed"]) == ("fresh", False)
