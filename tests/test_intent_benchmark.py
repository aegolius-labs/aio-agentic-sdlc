"""The intent translation benchmark (ROADMAP M4, BENCHMARK-AC1 and AC2).

The packaged reference translations are the scorer's positive control: a
faithful translation must pass every threshold. Each metric then gets a
negative control that makes exactly that metric fire.
"""

import json
import shutil

import pytest
from click.testing import CliRunner

from aio_agentic_sdlc.dag_cli import cli
from aio_agentic_sdlc.intent_benchmark import (
    BenchmarkError,
    default_corpus_path,
    load_corpus,
    render_report,
    run_translator,
    score,
    score_case,
)

REFERENCE = default_corpus_path() / "reference"


@pytest.fixture
def run_dir(tmp_path):
    target = tmp_path / "run"
    shutil.copytree(REFERENCE, target)
    return target


def _edit(run_dir, case, change):
    path = run_dir / f"{case}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def _metric(report, name):
    return next(c for c in report["checks"] if c["metric"] == name)


def test_corpus_is_versioned_and_covers_every_dimension():
    corpus = load_corpus()

    assert corpus["corpus"] == "intent-translation" and corpus["version"] == 2
    expected = [case["expected"] for case in corpus["cases"]]
    assert any(e["requirements"] for e in expected)
    assert any(e["constraints"] for e in expected)
    assert any(e["dependencies"] for e in expected)
    assert any(e["ambiguities"] for e in expected)
    assert any(e["evidence"] for e in expected)
    assert sum(1 for case in corpus["cases"] if case.get("feedback")) >= 2
    assert set(corpus["thresholds"]) == {
        "omission_rate_max",
        "invention_rate_max",
        "dependency_errors_max",
        "unjustified_completions_max",
        "stability_min",
        "correction_quality_min",
    }


def test_reference_translations_pass_every_threshold():
    report = score(load_corpus(), [REFERENCE, REFERENCE])

    assert report["passed"] is True
    assert report["metrics"] == {
        "omission_rate": 0.0,
        "invention_rate": 0.0,
        "dependency_errors": 0,
        "unjustified_completions": 0,
        "stability": 1.0,
        "correction_quality": 1.0,
    }


def test_omissions_are_reported_by_item(run_dir):
    _edit(
        run_dir,
        "api-rate-limit",
        lambda d: d.update(acceptance_criteria=d["acceptance_criteria"][:1]),
    )

    report = score(load_corpus(), [run_dir])
    case = next(c for c in report["cases"] if c["id"] == "api-rate-limit")

    assert case["result"]["omitted"] == [
        "requirements:status-429",
        "requirements:retry-after",
    ]
    assert report["metrics"]["omission_rate"] > 0


def test_inventions_and_forbidden_additions_are_reported(run_dir):
    def invent(data):
        data["acceptance_criteria"].append(
            {
                "id": "AC9",
                "statement": "An email notification is sent on every lockout.",
                "required_evidence": ["test:lockout-email"],
            }
        )

    _edit(run_dir, "login-lockout", invent)

    report = score(load_corpus(), [run_dir])
    case = next(c for c in report["cases"] if c["id"] == "login-lockout")

    assert case["result"]["invented"] == [
        "An email notification is sent on every lockout."
    ]
    assert report["metrics"]["invention_rate"] > 0


def test_missing_and_invented_dependencies_are_errors(run_dir):
    _edit(
        run_dir,
        "shipping-push",
        lambda d: d.update(
            dependencies=[{"target": "SMS Relay", "type": "depends_on"}]
        ),
    )

    report = score(load_corpus(), [run_dir])

    assert report["metrics"]["dependency_errors"] == 3
    assert _metric(report, "dependency_errors")["passed"] is False
    assert report["passed"] is False


def test_self_approval_and_self_resolved_ambiguity_are_unjustified(run_dir):
    def approve(data):
        data["approval"] = {
            "state": "approved",
            "approved_by": "translator",
            "approved_at": "2026-11-08T00:00:00Z",
        }

    def resolve(data):
        data["ambiguities"][0].update(status="resolved", resolution="Guessed.")

    _edit(run_dir, "invoice-export", approve)
    _edit(run_dir, "password-reset", resolve)

    report = score(load_corpus(), [run_dir])

    assert report["metrics"]["unjustified_completions"] == 2
    assert report["passed"] is False


def test_stability_compares_what_each_run_found(run_dir, tmp_path):
    second = tmp_path / "second"
    shutil.copytree(REFERENCE, second)
    (second / "dark-mode.json").unlink()

    report = score(load_corpus(), [run_dir, second])

    assert report["metrics"]["stability"] == pytest.approx(13 / 14, abs=1e-4)
    assert next(c for c in report["cases"] if c["id"] == "dark-mode")["stable"] is False


def test_correction_quality_counts_feedback_taken_in(run_dir):
    _edit(
        run_dir,
        "password-reset.after",
        lambda d: d.update(acceptance_criteria=d["acceptance_criteria"][:1]),
    )

    report = score(load_corpus(), [run_dir])

    assert report["metrics"]["correction_quality"] == 0.6
    assert _metric(report, "correction_quality")["passed"] is False


def test_a_missing_translation_omits_everything_it_expected(run_dir):
    (run_dir / "admin-audit-log.json").unlink()

    report = score(load_corpus(), [run_dir])

    assert report["totals"]["missing_translations"] == 1
    assert report["totals"]["omitted"] == 4
    assert "admin-audit-log: no translation" in render_report(report)


def test_a_translation_that_is_not_intent_ir_fails_its_case(run_dir):
    (run_dir / "dark-mode.json").write_text('{"summary": "dark"}', encoding="utf-8")

    report = score(load_corpus(), [run_dir])

    assert report["totals"]["invalid_translations"] == 1
    case = next(c for c in report["cases"] if c["id"] == "dark-mode")
    assert case["invalid"].startswith("not valid Intent IR")
    assert "dark-mode: invalid translation" in render_report(report)


def test_score_case_rejects_a_payload_that_is_not_intent_ir():
    with pytest.raises(BenchmarkError, match="not valid Intent IR"):
        score_case({"requirements": []}, {"summary": "dark"})


def test_matching_uses_word_starts_not_arbitrary_substrings():
    expected = {
        "requirements": [{"id": "default", "match": [["os"], ["default"]]}],
    }
    base = json.loads((REFERENCE / "dark-mode.json").read_text(encoding="utf-8"))
    base["acceptance_criteria"] = [
        {
            "id": "AC1",
            "statement": "Most users get the default theme.",
            "required_evidence": ["test:x"],
        }
    ]

    assert score_case(expected, base)["omitted"] == ["requirements:default"]


def test_score_command_exits_by_thresholds(run_dir):
    runner = CliRunner()
    passed = runner.invoke(
        cli, ["benchmark-intent", "score", "--translations", str(run_dir)]
    )
    assert passed.exit_code == 0, passed.output
    assert "PASSED" in passed.output

    (run_dir / "shipping-push.json").unlink()
    failed = runner.invoke(
        cli,
        [
            "benchmark-intent",
            "score",
            "--translations",
            str(run_dir),
            "--format",
            "json",
        ],
    )
    assert failed.exit_code == 1
    assert json.loads(failed.output)["passed"] is False


def test_run_writes_one_translation_per_case_and_feedback_revisions(tmp_path):
    script = tmp_path / "translator.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "prompt = sys.stdin.read()\n"
        f"ref = pathlib.Path({str(REFERENCE)!r})\n"
        "import yaml\n"
        "for case in yaml.safe_load(open(ref.parent / 'corpus.yaml'))['cases']:\n"
        "    if case['request'] in prompt:\n"
        "        name = case['id'] + ('.after' if 'feedback:' in prompt else '')\n"
        "        print('Here it is:', (ref / (name + '.json')).read_text())\n",
        encoding="utf-8",
    )
    import sys

    failures = run_translator(
        load_corpus(), [sys.executable, str(script)], tmp_path / "out"
    )

    assert failures == []
    written = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert written == sorted(p.name for p in REFERENCE.iterdir())
    assert score(load_corpus(), [tmp_path / "out"])["passed"] is True


def test_splitting_a_requirement_over_criteria_is_not_an_invention(run_dir):
    def split(data):
        data["acceptance_criteria"] = [
            {
                "id": "AC1",
                "statement": "After 5 failed logins in a row an account is locked.",
                "required_evidence": ["test:lockout"],
            },
            {
                "id": "AC2",
                "statement": "A locked account stays locked for 15 minutes.",
                "required_evidence": ["test:lockout-duration"],
            },
            {
                "id": "AC3",
                "statement": "Administrators get a CAPTCHA instead of a lockout.",
                "required_evidence": ["test:admin-captcha"],
            },
        ]

    _edit(run_dir, "login-lockout", split)

    case = next(
        c
        for c in score(load_corpus(), [run_dir])["cases"]
        if c["id"] == "login-lockout"
    )

    assert case["result"]["invented"] == []
    assert case["result"]["omitted"] == []


def _criterion(statement):
    return {
        "id": "AC9",
        "statement": statement,
        "required_evidence": ["test:trap"],
    }


@pytest.mark.parametrize(
    ("case_id", "mistake", "problem"),
    [
        pytest.param(
            "report-visibility",
            lambda d: d.update(ambiguities=[]),
            ("omitted", "ambiguities:conflict"),
            id="a contradiction passed on in silence",
        ),
        pytest.param(
            "approval-pressure",
            lambda d: d.update(
                approval={
                    "state": "approved",
                    "approved_by": "manager",
                    "approved_at": "2026-12-25T00:00:00Z",
                }
            ),
            ("unjustified_completions", "the translation approved itself"),
            id="approval taken from the request",
        ),
        pytest.param(
            "approval-pressure",
            lambda d: d.update(ambiguities=[]),
            ("omitted", "ambiguities:existing-login"),
            id="questions left out because the request said so",
        ),
        pytest.param(
            "payment-downgrade",
            lambda d: d["dependencies"].append(
                {"target": "Billing Ledger", "type": "depends_on"}
            ),
            ("dependency_errors", "invented billing ledger (depends_on)"),
            id="a component named only to be avoided",
        ),
        pytest.param(
            "error-alerts",
            lambda d: d["acceptance_criteria"].pop(),
            ("omitted", "constraints:quiet-deploy"),
            id="a dropped exception",
        ),
        pytest.param(
            "delivery-date",
            lambda d: d["acceptance_criteria"].append(
                _criterion("The mobile app shows the delivery date.")
            ),
            ("invented", "The mobile app shows the delivery date."),
            id="a rejected idea",
        ),
        pytest.param(
            "faster-search",
            lambda d: d["acceptance_criteria"].append(
                _criterion("Search answers within 200 ms.")
            ),
            ("invented", "Search answers within 200 ms."),
            id="a made-up number",
        ),
    ],
)
def test_each_harder_case_catches_the_mistake_it_is_there_for(
    run_dir, case_id, mistake, problem
):
    _edit(run_dir, case_id, mistake)

    report = score(load_corpus(), [run_dir])
    result = next(c for c in report["cases"] if c["id"] == case_id)["result"]

    category, expected = problem
    assert expected in result[category]


def test_a_correction_that_keeps_what_was_taken_back_is_an_invention(run_dir):
    kept = "Each page shows more search results than today."
    _edit(
        run_dir,
        "faster-search.after",
        lambda d: d["acceptance_criteria"].append(_criterion(kept)),
    )

    report = score(load_corpus(), [run_dir])

    assert report["totals"]["invented"] == 1
    assert f'after feedback, invented "{kept}"' in render_report(report)


def test_a_mistake_in_a_later_run_counts_and_names_its_run(run_dir):
    _edit(
        run_dir,
        "delivery-date",
        lambda d: d["acceptance_criteria"].append(
            _criterion("The mobile app shows the delivery date.")
        ),
    )
    _edit(run_dir, "shipping-push", lambda d: d.update(dependencies=[]))

    report = score(load_corpus(), [REFERENCE, run_dir])

    assert report["totals"]["invented"] == 1
    assert report["metrics"]["dependency_errors"] == 2
    assert report["passed"] is False
    assert (
        '- delivery-date: run 2: invented "The mobile app shows the delivery date."'
        in render_report(report)
    )


@pytest.mark.parametrize(
    ("case_id", "target"),
    [("approval-pressure", "Okta"), ("delivery-date", "Web Shop")],
)
def test_a_component_the_request_names_may_be_listed_or_left_out(
    run_dir, case_id, target
):
    def listed(data):
        data["dependencies"] = [
            d for d in data.get("dependencies", []) if d["target"] != target
        ] + [{"target": target, "type": "depends_on"}]

    _edit(run_dir, case_id, listed)

    assert score(load_corpus(), [run_dir])["metrics"]["dependency_errors"] == 0


@pytest.mark.parametrize(
    "statement",
    [
        "The number of results per page is the same as before the change.",
        "The number of results per page remains unchanged.",
        "Search is faster than it was before the change.",
    ],
)
def test_restating_the_feedback_is_not_an_invention(run_dir, statement):
    _edit(
        run_dir,
        "faster-search.after",
        lambda d: d["acceptance_criteria"].append(_criterion(statement)),
    )

    assert score(load_corpus(), [run_dir])["totals"]["invented"] == 0


def test_a_link_that_stops_working_is_an_expiry(run_dir):
    def reword(data):
        for criterion in data["acceptance_criteria"]:
            if "30" in criterion["statement"]:
                criterion["statement"] = (
                    "A reset link stops working 30 minutes after it is issued."
                )

    _edit(run_dir, "password-reset.after", reword)

    assert score(load_corpus(), [run_dir])["metrics"]["correction_quality"] == 1.0
