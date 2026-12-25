"""`apply` says what to do next, also when there is nothing to build."""

import pytest

from .accepted_project import build_waiting_project, run


def test_apply_without_a_requirement_says_how_to_start(tmp_path):
    run(tmp_path, "init", "--yes")

    said = run(tmp_path, "apply", expect=1)

    assert "no requirement yet" in said
    assert "dag-tool intent create-node" in said


@pytest.fixture(scope="module")
def waiting(tmp_path_factory):
    return build_waiting_project(tmp_path_factory.mktemp("next-steps"))


def test_apply_says_when_everything_is_done(waiting):
    listed = run(waiting, "approve")
    name = next(line for line in listed.splitlines() if not line.startswith(" "))
    run(
        waiting, "approve", name, "--approved-by", "Test Reviewer",
        "--rationale", "It works.",
    )  # fmt: skip

    assert "nothing is left to build" in run(waiting, "apply")
