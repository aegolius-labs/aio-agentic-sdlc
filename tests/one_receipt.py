"""Freshness of a file that has at most one mapping receipt."""

from aio_agentic_sdlc import source_markers


def mapping_receipt_freshness(content, source_path):
    reports = source_markers.mapping_receipt_freshness(content, source_path)
    assert len(reports) <= 1
    return reports[0] if reports else None
