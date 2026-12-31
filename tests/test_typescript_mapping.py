"""Mapping receipts in TypeScript source (Cross-language Ontology Portability).

`dag-tool mapping` reviews, approves, checks and refreshes a TypeScript
symbol's identity the same way as a Python one, with `//` comments and a
symbol digest over the definition, decorators and `export` included.
"""

from pathlib import Path

from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Metadata, Node, NodeType
from aio_agentic_sdlc.mapping import MappingEngine
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator
from aio_agentic_sdlc.source_markers import (
    iter_canonical_node_markers,
    symbol_source_sha256,
)
from aio_agentic_sdlc.workspace import INTENTION_DAG_FILE
from tests.one_receipt import mapping_receipt_freshness
from tests.test_receipt_check import _check
from tests.test_source_identity_maintenance import INTENT_ID, _approval

SOURCE = (
    b'import { Base } from "./base";\n'
    b"\n"
    b"/** Verifies tokens. */\n"
    b"export class TokenVerifier extends Base {\n"
    b"  verify(token: string): boolean {\n"
    b"    return token.length > 0;\n"
    b"  }\n"
    b"}\n"
    b"\n"
    b"export function helper(): number {\n"
    b"  return 2;\n"
    b"}\n"
)
SYSTEM = "TypeScript mapping"


def _project(tmp_path: Path):
    source_path = tmp_path / "src" / "verifier.ts"
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes(SOURCE)
    intention_path = tmp_path / INTENTION_DAG_FILE
    intention_path.parent.mkdir(parents=True)
    DAGManager(
        Metadata(name=SYSTEM, version="1.0"),
        [
            Node(
                id=INTENT_ID,
                type=NodeType.COMPONENT,
                name="Token Verifier",
                description="Verifies tokens.",
            )
        ],
        [],
    ).save(str(intention_path))
    return MappingEngine(tmp_path, intention_path), source_path


def _approved(tmp_path):
    engine, source_path = _project(tmp_path)
    reality = RealityDAGGenerator(str(tmp_path), SYSTEM).generate()
    observed_id = next(
        n.id for n in reality.nodes.values() if n.name == "TokenVerifier"
    )
    review = engine.review(INTENT_ID, candidate_reality_id=observed_id)
    assert review["approval"]["supported"], review["approval"]["blockers"]
    result = engine.approve(
        INTENT_ID,
        observed_id,
        review["evidence_digest"],
        _approval(),
        selection_mode="explicit_observed_guid",
    )
    return engine, source_path, review, result


def _freshness(source_path):
    return mapping_receipt_freshness(source_path.read_bytes(), "src/verifier.ts")


def test_review_describes_the_typescript_definition(tmp_path):
    engine, _ = _project(tmp_path)
    reality = RealityDAGGenerator(str(tmp_path), SYSTEM).generate()
    observed_id = next(
        n.id for n in reality.nodes.values() if n.name == "TokenVerifier"
    )

    review = engine.review(INTENT_ID, candidate_reality_id=observed_id)

    implementation = review["decision_brief"]["implementation"]
    assert implementation["signature"] == "class TokenVerifier extends Base"
    assert implementation["docstring"] == "Verifies tokens."
    assert [m["name"] for m in implementation["public_api"]["items"]] == ["verify"]
    assert any(
        "TypeScript definition" in line
        for line in review["decision_brief"]["assessment"]["established"]
    )


def test_approval_writes_a_line_comment_receipt_bound_to_the_symbol(tmp_path):
    _, source_path, _, result = _approved(tmp_path)

    content = source_path.read_bytes()
    lines = content.splitlines()
    receipt_index = next(
        i for i, line in enumerate(lines) if b"aio-sdlc-mapping-approval:" in line
    )
    assert lines[receipt_index].startswith(b"// aio-sdlc-mapping-approval: {")
    assert lines[receipt_index + 1] == f"// aio-sdlc-node: {INTENT_ID}".encode()
    assert lines[receipt_index + 2].startswith(b"export class TokenVerifier")
    assert result["postcondition"]["classification"] == "confirmed"
    assert result["receipt"]["symbol_sha256"] == symbol_source_sha256(
        SOURCE,
        symbol_kind="class",
        symbol_name="TokenVerifier",
        start_line=4,
        source_path="src/verifier.ts",
    )
    assert list(
        iter_canonical_node_markers(content.decode("utf-8"), "src/verifier.ts")
    ) == [INTENT_ID]
    fresh = _freshness(source_path)
    assert fresh["status"] == "fresh"
    assert fresh["binding"] == "symbol"
    assert _check(tmp_path).exit_code == 0


def test_receipt_goes_stale_only_when_the_symbol_changes(tmp_path):
    _, source_path, _, _ = _approved(tmp_path)

    source_path.write_bytes(
        source_path.read_bytes().replace(b"return 2;", b"return 22;")
    )
    assert _freshness(source_path)["status"] == "fresh"

    source_path.write_bytes(
        source_path.read_bytes().replace(b"token.length > 0", b"token.length > 1")
    )
    stale = _freshness(source_path)
    assert stale["status"] == "stale"
    result = _check(tmp_path)
    assert result.exit_code == 1
    assert "TokenVerifier changed since its mapping receipt" in result.output


def test_a_stale_typescript_receipt_is_refreshed_in_place(tmp_path):
    engine, source_path, _, _ = _approved(tmp_path)
    source_path.write_bytes(
        source_path.read_bytes().replace(b"token.length > 0", b"token.length > 1")
    )

    review = engine.review_receipt_refresh(INTENT_ID)
    result = engine.refresh_receipt(
        INTENT_ID,
        review["evidence_digest"],
        _approval("Approved the edited verifier."),
    )

    refreshed = source_path.read_bytes()
    assert refreshed.count(b"// aio-sdlc-mapping-approval:") == 1
    assert b"# aio-sdlc" not in refreshed
    assert result["receipt"]["schema_version"] == 2
    assert _freshness(source_path)["status"] == "fresh"


def test_a_receipt_inside_a_string_is_not_a_receipt():
    content = (
        b'const text = "// aio-sdlc-mapping-approval: {}";\n'
        b"export function helper(): number {\n"
        b"  return 2;\n"
        b"}\n"
    )
    assert mapping_receipt_freshness(content, "src/strings.ts") is None
