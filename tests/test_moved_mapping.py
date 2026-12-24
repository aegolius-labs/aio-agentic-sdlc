"""A mapped symbol can be moved or renamed, and its receipt can follow it."""

import codecs

import pytest

from aio_agentic_sdlc.mapping import render_receipt_refresh_review
from tests.test_receipt_check import _check
from tests.test_source_identity_maintenance import (
    INTENT_ID,
    _approval,
    _project,
    _reality_id,
)

SOURCE = b"class RuntimeBoundary:\n    pass\n"


def _approved(tmp_path, source=SOURCE):
    engine, path, _ = _project(tmp_path, source)
    observed = _reality_id(tmp_path, "RuntimeBoundary")
    review = engine.review(INTENT_ID, candidate_reality_id=observed)
    engine.approve(
        INTENT_ID,
        observed,
        review["evidence_digest"],
        _approval(),
        selection_mode="explicit_observed_guid",
    )
    return engine, path


def _move(path):
    path.rename(path.with_name("moved.py"))
    return "src/runtime.py", "src/moved.py"


def _rename(path):
    path.write_bytes(path.read_bytes().replace(b"class RuntimeBoundary", b"class Edge"))
    return "RuntimeBoundary", "Edge"


@pytest.mark.parametrize(
    "change, field", [(_move, "source_path"), (_rename, "symbol_name")]
)
def test_a_person_can_approve_moved_or_renamed_code(tmp_path, change, field):
    engine, path = _approved(tmp_path)
    before, after = change(path)

    checked = _check(tmp_path)
    assert checked.exit_code == 1
    assert "1 stale, 0 invalid" in checked.output
    assert "mapping receipt review" in checked.output

    review = engine.review_receipt_refresh(INTENT_ID)
    assert review["moved"] == {field: {"from": before, "to": after}}
    assert f"was {before}, now {after}" in render_receipt_refresh_review(review)

    receipt = engine.refresh_receipt(
        INTENT_ID, review["evidence_digest"], _approval()
    )["receipt"]
    assert receipt[field] == after
    assert receipt["identity_approval"][field] == before
    assert engine.check_receipts()["summary"] == {"fresh": 1, "stale": 0, "invalid": 0}
    assert engine.review_receipt_refresh(INTENT_ID)["moved"] == {}


@pytest.mark.parametrize("before", [b"", b"import os\n\n\n"])
def test_a_file_with_a_byte_order_mark_is_mapped_and_refreshed(tmp_path, before):
    source = codecs.BOM_UTF8 + before + SOURCE
    engine, path = _approved(tmp_path, source)

    written = path.read_bytes()
    assert written.startswith(codecs.BOM_UTF8)
    assert written.count(codecs.BOM_UTF8) == 1
    compile(written, "runtime.py", "exec")
    (receipt,) = engine.check_receipts()["receipts"]
    assert (receipt["status"], receipt["file_changed"]) == ("fresh", False)

    path.write_bytes(written.replace(b"    pass", b"    limit = 1"))
    review = engine.review_receipt_refresh(INTENT_ID)
    engine.refresh_receipt(INTENT_ID, review["evidence_digest"], _approval())
    assert engine.check_receipts()["summary"]["fresh"] == 1
    assert path.read_bytes().count(codecs.BOM_UTF8) == 1
