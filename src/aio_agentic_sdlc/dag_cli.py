import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import click

from aio_agentic_sdlc import __version__
from aio_agentic_sdlc.abk_export import export_abk_manifest, newly_finished
from aio_agentic_sdlc.audit_time import audit_time
from aio_agentic_sdlc.built_code import approve_unbuilt, find_built_code
from aio_agentic_sdlc.dag_manager import DAGManager
from aio_agentic_sdlc.dag_models import Edge, EdgeType, Node, NodeType
from aio_agentic_sdlc.dag_store import (
    dag_file_lock,
    guarded_dag_path,
    guarded_file_path,
    mutate_dag_file,
)
from aio_agentic_sdlc.dag_visualization import DAGVisualizationEngine, render_dag
from aio_agentic_sdlc.diffing_engine import DiffingEngine, DiffPolicy
from aio_agentic_sdlc.drift_triage import (
    DriftClassification,
    DriftTriageEngine,
    default_decisions_file,
    read_decisions,
    record_triage_decision,
    render_drift_triage,
)
from aio_agentic_sdlc.evidence import (
    EVIDENCE_LEDGER_FILE,
    LEAVE,
    NEW_REQUIREMENT,
    REVERT_NODE,
    EvidenceEvaluator,
    EvidenceLevel,
    EvidenceRecord,
    load_evidence_ledger,
    record_evidence,
)
from aio_agentic_sdlc.intent_consistency import (
    IntentConsistencyChecker,
    render_intent_consistency,
)
from aio_agentic_sdlc.intent_ir import ApprovalState, IntentIR
from aio_agentic_sdlc.intent_migration import LegacyIntentMigrator
from aio_agentic_sdlc.intent_revision import revised_intent
from aio_agentic_sdlc.intent_store import (
    answer_question_file,
    create_intent_node_file,
    decide_intent_file,
    initial_dag_metadata,
    refuse_open_questions,
    request_change_file,
    update_intent_file,
)
from aio_agentic_sdlc.mapping import (
    MappingApproval,
    MappingEngine,
    render_mapping_review,
    render_receipt_refresh_review,
)
from aio_agentic_sdlc.observed_state import load_observed_state
from aio_agentic_sdlc.outside_findings import (
    answer_finding,
    ask_about_outside_findings,
)
from aio_agentic_sdlc.person_name import person_option
from aio_agentic_sdlc.plain_wording import missing_wording, set_wording
from aio_agentic_sdlc.playbook_brief import (
    BRIEF_FILE,
    load_brief,
    propose_from_brief,
    render_brief_report,
)
from aio_agentic_sdlc.project_view import project_view
from aio_agentic_sdlc.qa_findings import (
    load_findings,
    propose_dispositions,
    record_disposition,
    render_proposals,
)
from aio_agentic_sdlc.reality_dag_generator import RealityDAGGenerator, unread_notice
from aio_agentic_sdlc.reconciliation import (
    ReconciliationEngine,
    validate_reconciliation_report_output,
    write_reconciliation_report,
)
from aio_agentic_sdlc.seen_requirement import ask_first, seen_code
from aio_agentic_sdlc.traceability import build_trace, render_trace_markdown
from aio_agentic_sdlc.usage_evidence import recorded
from aio_agentic_sdlc.workspace import (
    BACKLOG_FILE,
    INTENTION_DAG_FILE,
    REALITY_DAG_FILE,
    WORKSPACE_DIR,
)

MAX_CODE_NAMES = 5
DECISIONS_HELP = (
    "Digest-bound JSON triage decisions (default: changes/decisions.json beside "
    "the Intention DAG, if it exists)."
)


class _RecordedGroup(click.Group):
    """The command line, which records its own use in a project that opted in."""

    def main(self, args=None, **kwargs):
        args = list(sys.argv[1:] if args is None else args)
        command, names = self, []
        for word in args:
            if not isinstance(command, click.Group) or word not in command.commands:
                break
            command = command.commands[word]
            names.append(word)
        known = names and not isinstance(command, click.Group)
        with recorded("-".join(names) if known else None, _project_root(args)):
            return super().main(args, **kwargs)


def _project_root(args):
    """The project a command names, or the current folder."""

    for word, following in zip(args, [*args[1:], ""]):
        name, _, value = word.partition("=")
        if name == "--project-path":
            return value or following or "."
    return "."


@click.group(cls=_RecordedGroup)
@click.version_option(__version__, prog_name="dag-tool")
def cli():
    """CLI tool for managing DAG state files safely."""
    pass


@cli.command()
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option(
    "--reality",
    is_flag=True,
    help="The file is a Reality DAG, where code may import in a circle.",
)
def validate(file, reality):
    """Validates the structure and constraints of the DAG file."""
    try:
        manager = DAGManager.load(file)
        manager.validate(observed=reality)
        click.echo("DAG is valid.")
    except Exception as e:
        click.secho(f"Error validating DAG: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("validate-intent")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Intention DAG yaml file.",
)
@click.option(
    "--require-all/--allow-partial",
    default=True,
    help="Require every node to contain Intent IR or allow legacy nodes.",
)
def validate_intent(file, require_all):
    """Validate the Intent IR payloads and coverage of an Intention DAG."""
    try:
        manager = DAGManager.load(file)
        manager.validate_intent_ir(require_all=require_all)
        click.echo("Intent IR is valid.")
    except Exception as e:
        click.secho(f"Error validating Intent IR: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("check-consistency")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Intention DAG yaml file.",
)
@click.option(
    "--max-items",
    type=click.IntRange(min=1),
    default=100,
    show_default=True,
    help="Maximum findings returned without hiding complete totals.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Render a human brief or the complete machine report.",
)
@click.option(
    "--strict",
    is_flag=True,
    help="Exit non-zero when any error-severity finding is reported.",
)
def check_consistency(file, max_items, output_format, strict):
    """Report internal contradictions in the Intention DAG without mutating it."""
    try:
        report = IntentConsistencyChecker(DAGManager.load(file)).analyze(
            max_items=max_items
        )
    except Exception as e:
        click.secho(
            f"Error checking Intention DAG consistency: {str(e)}", err=True, fg="red"
        )
        sys.exit(1)
    if output_format.casefold() == "json":
        click.echo(json.dumps(report, indent=2))
    else:
        click.echo(render_intent_consistency(report))
    if strict and report["summary"]["by_severity"]["error"]:
        sys.exit(1)


@cli.command("intent-summary")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", help="Limit the review to one node ID.")
def intent_summary(file, node_id):
    """Render a human-readable Intent IR review without raw YAML."""
    try:
        manager = DAGManager.load(file)
        click.echo(manager.render_intent_summary(node_id=node_id))
    except Exception as e:
        click.secho(f"Error rendering Intent IR: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group("intent")
def intent():
    """Create or revise protected Intent IR payloads."""
    pass


@intent.command("create-node")
@click.option(
    "--file",
    required=True,
    type=click.Path(dir_okay=False),
    help="Path to the Intention DAG yaml file. Created when it does not exist yet.",
)
@click.option(
    "--dag-name",
    help=(
        "Name of a newly created Intention DAG. Defaults to the project "
        "directory's name. Ignored when the DAG exists."
    ),
)
@click.option("--node-id", required=True, help="Canonical node GUID.")
@click.option(
    "--type", "node_type", required=True, type=click.Choice([t.value for t in NodeType])
)
@click.option("--name", required=True, help="Node name.")
@click.option("--domain", help="Node domain.")
@click.option("--description", help="Node description.")
@click.option(
    "--payload-file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="JSON file containing the initial Intent IR v1 payload.",
)
def intent_create_node(
    file, dag_name, node_id, node_type, name, domain, description, payload_file
):
    """Atomically create one canonical node with its initial Intent IR."""
    try:
        create_with = initial_dag_metadata(file, dag_name)
        with open(payload_file, "r", encoding="utf-8") as payload:
            intent_ir = IntentIR.model_validate(json.load(payload))
        node = Node(
            id=node_id,
            type=NodeType(node_type),
            name=name,
            domain=domain,
            description=description,
            intent=intent_ir,
        )
        revision = create_intent_node_file(file, node, create_with=create_with)
        if create_with is not None:
            click.echo(f"Created Intention DAG '{create_with.name}' at {file}.")
        click.echo(f"Node '{node_id}' created with Intent IR revision {revision}.")
    except Exception as e:
        click.secho(f"Error creating intent node: {str(e)}", err=True, fg="red")
        sys.exit(1)


@intent.command("set")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Intention DAG yaml file.",
)
@click.option(
    "--node-id", required=True, help="Node ID receiving the Intent IR payload."
)
@click.option(
    "--payload-file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="JSON file containing one complete Intent IR payload.",
)
@click.option(
    "--expected-revision",
    required=True,
    type=click.IntRange(min=0),
    help="Current revision, or zero when creating the first Intent IR payload.",
)
def intent_set(file, node_id, payload_file, expected_revision):
    """Create or revise Intent IR using optimistic revision protection."""
    try:
        with open(payload_file, "r", encoding="utf-8") as payload:
            intent_ir = IntentIR.model_validate(json.load(payload))
        revision = update_intent_file(
            file,
            node_id,
            intent_ir,
            expected_revision=expected_revision,
        )
        click.echo(f"Intent IR for node '{node_id}' saved at revision {revision}.")
    except Exception as e:
        click.secho(f"Error setting Intent IR: {str(e)}", err=True, fg="red")
        sys.exit(1)


@intent.command("revise")
@click.option(
    "--file",
    default=INTENTION_DAG_FILE,
    show_default=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", required=True, help="The requirement to change.")
@click.option(
    "--expected-revision",
    required=True,
    type=click.IntRange(min=1),
    help="The intent's current revision, from `dag-tool intent-summary`.",
)
@click.option("--summary", required=True, help="What this revision changes.")
@click.option("--words", help="What the person said, if they asked for the change.")
@click.option("--description", help="A new description.")
@click.option("--add-check", multiple=True, help="A new check. Repeatable.")
@click.option(
    "--change-check",
    multiple=True,
    nargs=2,
    metavar="ID TEXT",
    help="A new text for one check. Repeatable.",
)
@click.option("--remove-check", multiple=True, metavar="ID", help="Repeatable.")
@click.option("--add-assumption", multiple=True, help="Repeatable.")
@click.option(
    "--remove-assumption", multiple=True, help="Its text, word for word. Repeatable."
)
def intent_revise(
    file,
    node_id,
    expected_revision,
    summary,
    words,
    description,
    add_check,
    change_check,
    remove_check,
    add_assumption,
    remove_assumption,
):
    """Change the checks, assumptions or description of a requirement.

    Give only what changes. The history, the time and the ids are filled in, and the
    rest stays as it is. The person has to approve the new version.
    """
    changes = (
        *(add_check, change_check, remove_check),
        *(add_assumption, remove_assumption),
    )
    if description is None and not any(changes):
        raise click.UsageError("say what changes, such as with --add-check.")
    try:
        node = DAGManager.load(file).get_node(node_id)
        if node.intent is None:
            raise ValueError(f"node {node_id} has no Intent IR to revise")
        revision = update_intent_file(
            file,
            node_id,
            revised_intent(
                node.intent,
                summary=summary,
                at=audit_time(None, "now"),
                generator_version=f"aio-agentic-sdlc/{__version__}",
                add_checks=add_check,
                change_checks=change_check,
                remove_checks=remove_check,
                add_assumptions=add_assumption,
                remove_assumptions=remove_assumption,
                words=words,
            ),
            expected_revision=expected_revision,
            description=description,
        )
        click.echo(
            f"Saved as revision {revision}. It isn't approved: show the person the new "
            "version, which `dag-tool intent decide --state approved` prints."
        )
    except Exception as e:
        click.secho(f"Error revising intent: {str(e)}", err=True, fg="red")
        sys.exit(1)


@intent.command("decide")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", required=True, help="Node whose intent is decided.")
@click.option(
    "--state",
    required=True,
    type=click.Choice([ApprovalState.APPROVED.value, ApprovalState.REJECTED.value]),
    help="The person's decision.",
)
@click.option(
    "--decided-by",
    callback=person_option,
    help="The person deciding. Needed to record the decision.",
)
@click.option("--decided-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--rationale",
    help="Why the person decided this. Needed for a rejection. A yes needs no reason.",
)
@click.option(
    "--expected-revision",
    required=True,
    type=click.IntRange(min=1),
    help="The intent's current revision, from `dag-tool intent-summary`.",
)
@click.option(
    "--not-built",
    is_flag=True,
    help="The person's yes also confirms that this isn't built yet, so it can be "
    "built. Only after they were told that nothing in the code looks like it "
    "(`intent find-code`). The code is read again, and if something does look like "
    "it, only the approval is recorded.",
)
@click.option(
    "--seen",
    help="The code of the text the person saw. Without it, an approval records "
    "nothing: the command prints the requirement to show them, and its code.",
)
def intent_decide(
    file,
    node_id,
    state,
    decided_by,
    decided_at,
    rationale,
    expected_revision,
    not_built,
    seen,
):
    """Record a person's approval or rejection of one node's intent.

    Appends exactly one revision and leaves the intent's content unchanged.
    The decision is the person's: record it only after they made it.

    An approval takes two calls. The first records nothing and prints the
    requirement to show the person. The second has the code from the first and the
    name of the person.
    """
    if not_built and state != ApprovalState.APPROVED.value:
        raise click.UsageError("--not-built goes with an approval.")
    try:
        would_be_recorded = True
        if state == ApprovalState.APPROVED.value:
            node = DAGManager.load(file).get_node(node_id)
            would_be_recorded = _can_be_approved(node, expected_revision)
            if would_be_recorded and seen != seen_code(node):
                click.echo(ask_first(node, seen))
                sys.exit(1)
        # A refusal for another reason comes first, so that nobody makes up a name for it.
        if would_be_recorded and not decided_by:
            raise click.UsageError(
                "recording a decision needs --decided-by, the name the person wants "
                "recorded."
            )
        if state == ApprovalState.APPROVED.value:
            rationale = rationale or "Said yes to this text."
        elif not rationale:
            raise click.UsageError(
                "a rejection needs --rationale, the person's reason."
            )
        if not_built:
            revision, found = approve_unbuilt(
                file,
                node_id,
                decided_by=decided_by,
                decided_at=audit_time(decided_at, "--decided-at"),
                rationale=rationale,
                expected_revision=expected_revision,
                generator_version=f"aio-agentic-sdlc/{__version__}",
            )
            click.echo(
                f"Intent for node '{node_id}' approved by {decided_by} at revision "
                f"{revision}."
            )
            if found.absent:
                click.echo("Recorded that it isn't built yet. It can be built now.")
            else:
                click.echo(
                    f"{_describe(found)} Ask {decided_by} whether it is already "
                    "built, and record the answer with `dag-tool triage-decide`."
                )
            return
        revision = decide_intent_file(
            file,
            node_id,
            state=ApprovalState(state),
            decided_by=decided_by,
            decided_at=audit_time(decided_at, "--decided-at"),
            rationale=rationale,
            expected_revision=expected_revision,
            generator_version=f"aio-agentic-sdlc/{__version__}",
        )
        click.echo(
            f"Intent for node '{node_id}' {state} by {decided_by} at revision "
            f"{revision}."
        )
    except click.UsageError:
        raise
    except Exception as e:
        click.secho(f"Error deciding intent: {str(e)}", err=True, fg="red")
        sys.exit(1)


def _can_be_approved(node, expected_revision):
    """Whether only the person's yes is missing. Otherwise recording it says why not."""

    if node.intent is None or node.intent.approval.state == ApprovalState.APPROVED:
        return False
    if node.intent.revision_history[-1].revision != expected_revision:
        return False
    refuse_open_questions(node)
    return True


def _describe(found):
    if found.absent:
        return "Nothing in the code looks like this requirement."
    if found.names:
        shown = ", ".join(found.names[:MAX_CODE_NAMES])
        more = len(found.names) - MAX_CODE_NAMES
        rest = f" and {more} more" if more > 0 else ""
        return f"This code may already do it: {shown}{rest}."
    return f"The code can't show whether it is built: {found.unknown}."


@intent.command("find-code")
@click.option(
    "--file",
    default=INTENTION_DAG_FILE,
    show_default=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", required=True, help="The requirement to look for.")
def intent_find_code(file, node_id):
    """Say whether any code looks like a requirement. Read-only.

    Run it before you ask a person to approve, and tell them the result. If
    nothing looks like it, one yes is enough: `intent decide --not-built`.
    """
    try:
        click.echo(_describe(find_built_code(file, node_id)))
    except Exception as e:
        click.secho(f"Error looking for code: {str(e)}", err=True, fg="red")
        sys.exit(1)


@intent.command("answer")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", required=True, help="Node whose question is answered.")
@click.option("--question", required=True, help="The open question, word for word.")
@click.option("--answer", required=True, help="The person's answer, in their words.")
@click.option(
    "--answered-by", callback=person_option, required=True, help="The person answering."
)
@click.option("--answered-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--expected-revision",
    required=True,
    type=click.IntRange(min=1),
    help="The intent's current revision, from `dag-tool intent-summary`.",
)
def intent_answer(
    file, node_id, question, answer, answered_by, answered_at, expected_revision
):
    """Record a person's answer to one open question of a requirement.

    Appends exactly one revision and approves nothing. If the answer changes what
    "done" means, revise the acceptance criteria with `intent revise` before the
    person decides.
    """
    try:
        revision = answer_question_file(
            file,
            node_id,
            question=question,
            answer=answer,
            answered_by=answered_by,
            answered_at=audit_time(answered_at, "--answered-at"),
            expected_revision=expected_revision,
            generator_version=f"aio-agentic-sdlc/{__version__}",
        )
        click.echo(f"Answer recorded for node '{node_id}' at revision {revision}.")
    except Exception as e:
        click.secho(f"Error recording the answer: {str(e)}", err=True, fg="red")
        sys.exit(1)


def _intent_migration_protected_paths(
    project_path: str | Path,
    *extra_paths: str | Path,
) -> tuple[Path, ...]:
    root = Path(project_path).resolve()
    return (
        root / INTENTION_DAG_FILE,
        root / REALITY_DAG_FILE,
        root / BACKLOG_FILE,
        *(Path(path).resolve() for path in extra_paths),
    )


def _write_intent_migration_artifact(
    payload: dict[str, Any],
    output: str | Path,
    project_path: str | Path,
    *,
    extra_protected_paths: tuple[str | Path, ...] = (),
) -> None:
    """Persist derived migration evidence without overwriting framework state."""

    write_reconciliation_report(
        payload,
        output,
        protected_paths=_intent_migration_protected_paths(
            project_path,
            *extra_protected_paths,
        ),
    )


@intent.command("inventory")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option(
    "--max-items",
    default=100,
    show_default=True,
    type=click.IntRange(min=0),
    help="Maximum legacy-node details to return while preserving complete totals.",
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False),
    help="Optional JSON report path; otherwise print the report.",
)
def intent_inventory(project_path, max_items, output):
    """Inventory legacy nodes with bounded detail and complete coverage totals."""

    try:
        report = LegacyIntentMigrator(project_path).inventory(max_items=max_items)
        if output:
            _write_intent_migration_artifact(report, output, project_path)
            click.echo(f"Legacy Intent IR inventory saved to {output}.")
        else:
            click.echo(json.dumps(report, indent=2))
    except Exception as e:
        click.secho(f"Error inventorying legacy intent: {str(e)}", err=True, fg="red")
        sys.exit(1)


@intent.command("plan-migration")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option(
    "--recorded-at",
    required=True,
    help="Timezone-aware ISO-8601 timestamp used for deterministic revision history.",
)
@click.option("--actor", required=True, help="Identity compiling the migration plan.")
@click.option(
    "--generator-version",
    required=True,
    help="Versioned compiler identity stored in each Intent IR revision.",
)
@click.option(
    "--output",
    required=True,
    type=click.Path(dir_okay=False),
    help="JSON migration-plan path.",
)
def intent_plan_migration(project_path, recorded_at, actor, generator_version, output):
    """Compile every legacy node into a deterministic review-required plan."""

    try:
        timestamp = datetime.fromisoformat(recorded_at)
        plan = LegacyIntentMigrator(project_path).plan(
            recorded_at=timestamp,
            actor=actor,
            generator_version=generator_version,
        )
        _write_intent_migration_artifact(plan, output, project_path)
        click.echo(
            f"Legacy Intent IR migration plan saved to {output} "
            f"for {plan['summary']['planned_migrations']} node(s)."
        )
    except Exception as e:
        click.secho(
            f"Error planning legacy intent migration: {str(e)}", err=True, fg="red"
        )
        sys.exit(1)


@intent.command("apply-migration")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option(
    "--plan-file",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Exact JSON migration plan produced by plan-migration.",
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False),
    help="Optional JSON result path; otherwise print the result.",
)
def intent_apply_migration(project_path, plan_file, output):
    """Atomically apply one complete, non-stale review-required migration plan."""

    try:
        if output:
            validate_reconciliation_report_output(
                output,
                protected_paths=_intent_migration_protected_paths(
                    project_path,
                    plan_file,
                ),
            )
        with open(plan_file, "r", encoding="utf-8") as handle:
            plan = json.load(handle)
        result = LegacyIntentMigrator(project_path).apply(plan)
        if output:
            try:
                _write_intent_migration_artifact(
                    result,
                    output,
                    project_path,
                    extra_protected_paths=(plan_file,),
                )
            except Exception as error:
                click.secho(
                    "Legacy Intent IR migration committed successfully, but result "
                    f"evidence could not be saved to {output}: {error}",
                    err=True,
                    fg="yellow",
                )
                click.echo(json.dumps(result, indent=2))
                return
            click.echo(f"Legacy Intent IR migration result saved to {output}.")
        else:
            click.echo(json.dumps(result, indent=2))
    except Exception as e:
        click.secho(
            f"Error applying legacy intent migration: {str(e)}", err=True, fg="red"
        )
        sys.exit(1)


@intent.command("request-change")
@click.option(
    "--file",
    default=INTENTION_DAG_FILE,
    show_default=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Path to the Intention DAG yaml file.",
)
@click.option("--node-id", required=True, help="The requirement to change.")
@click.option("--change", required=True, help="What should change, in their words.")
@click.option(
    "--requested-by",
    callback=person_option,
    required=True,
    help="The person who wants it.",
)
@click.option("--requested-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--expected-revision",
    required=True,
    type=click.IntRange(min=1),
    help="The intent's current revision, from `dag-tool intent-summary`.",
)
def intent_request_change(
    file, node_id, change, requested_by, requested_at, expected_revision
):
    """Send a requirement back to be rewritten the way a person asked.

    Their words are kept with it, and an earlier approval no longer holds. An
    agent then revises it (`aio-sdlc revise`), and the person decides again.
    """
    try:
        revision = request_change_file(
            file,
            node_id,
            change=change,
            requested_by=requested_by,
            requested_at=audit_time(requested_at, "--requested-at"),
            expected_revision=expected_revision,
            generator_version=f"aio-agentic-sdlc/{__version__}",
        )
        click.echo(
            f"Recorded what {requested_by} wants changed at revision {revision}. "
            "The requirement is a draft again. `aio-sdlc revise` has an agent rewrite "
            "it, and then it needs a new approval."
        )
    except Exception as e:
        click.secho(f"Error recording the change: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group("mapping")
def mapping():
    """Review and explicitly approve source-bound identity mappings."""


@mapping.command("review")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option("--intent-id", required=True, help="Canonical Intention node GUID.")
@click.option(
    "--candidate-reality-id",
    help="Explicit current observed Reality GUID; omit for automatic name matching.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Render a decision brief for people or the complete machine report.",
)
def mapping_review(project_path, intent_id, candidate_reality_id, output_format):
    """Render fresh source-bound evidence for one mapping decision."""

    try:
        engine = MappingEngine(project_path, Path(project_path) / INTENTION_DAG_FILE)
        report = engine.review(
            intent_id,
            candidate_reality_id=candidate_reality_id,
        )
        if output_format == "json":
            click.echo(json.dumps(report, indent=2))
        else:
            click.echo(render_mapping_review(report))
    except Exception as e:
        click.secho(f"Error reviewing mapping: {str(e)}", err=True, fg="red")
        sys.exit(1)


@mapping.command("approve")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option("--intent-id", required=True, help="Canonical Intention node GUID.")
@click.option(
    "--candidate-reality-id",
    required=True,
    help="Reality candidate GUID from the exact mapping review.",
)
@click.option(
    "--evidence-digest",
    required=True,
    help="Evidence digest from the exact mapping review.",
)
@click.option(
    "--selection-mode",
    type=click.Choice(
        ["automatic_name_match", "explicit_observed_guid"],
        case_sensitive=True,
    ),
    default="automatic_name_match",
    show_default=True,
    help="Candidate selection mode used by the exact mapping review.",
)
@click.option(
    "--approved-by",
    callback=person_option,
    required=True,
    help="Identity of the approver.",
)
@click.option("--approved-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option("--rationale", required=True, help="Reason for approving this mapping.")
def mapping_approve(
    project_path,
    intent_id,
    candidate_reality_id,
    evidence_digest,
    selection_mode,
    approved_by,
    approved_at,
    rationale,
):
    """Approve exactly one fresh candidate and persist verified source evidence."""

    try:
        engine = MappingEngine(project_path, Path(project_path) / INTENTION_DAG_FILE)
        approval = MappingApproval.model_validate(
            {
                "approved_by": approved_by,
                "approved_at": audit_time(approved_at, "--approved-at"),
                "rationale": rationale,
            }
        )
        result = engine.approve(
            intent_id,
            candidate_reality_id,
            evidence_digest,
            approval,
            selection_mode=selection_mode,
        )
        click.echo(json.dumps(result, indent=2))
    except Exception as e:
        click.secho(f"Error approving mapping: {str(e)}", err=True, fg="red")
        sys.exit(1)


@mapping.group("receipt")
def mapping_receipt():
    """Review and refresh confirmed source mapping receipts."""


@mapping_receipt.command("review")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option("--intent-id", required=True, help="Confirmed Intention node GUID.")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Render a decision brief for people or the complete machine report.",
)
def mapping_receipt_review(project_path, intent_id, output_format):
    """Render fresh maintenance evidence for one confirmed source receipt."""

    try:
        engine = MappingEngine(project_path, Path(project_path) / INTENTION_DAG_FILE)
        report = engine.review_receipt_refresh(intent_id)
        if output_format == "json":
            click.echo(json.dumps(report, indent=2))
        else:
            click.echo(render_receipt_refresh_review(report))
    except Exception as error:
        click.secho(
            f"Error reviewing mapping receipt: {str(error)}",
            err=True,
            fg="red",
        )
        sys.exit(1)


@mapping_receipt.command("check")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json", "github"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Render for people, as the machine report, or as GitHub annotations.",
)
@click.option(
    "--warn-only",
    is_flag=True,
    help="Report stale or invalid receipts without failing.",
)
def mapping_receipt_check(project_path, output_format, warn_only):
    """Report every mapping receipt whose source changed since approval.

    Read-only. Exits 1 when any receipt is stale or invalid, unless
    --warn-only. Refreshing a receipt still needs a named approver.
    """

    try:
        engine = MappingEngine(project_path, Path(project_path) / INTENTION_DAG_FILE)
        report = engine.check_receipts()
    except Exception as error:
        click.secho(
            f"Error checking mapping receipts: {str(error)}",
            err=True,
            fg="red",
        )
        sys.exit(1)
    problems = [r for r in report["receipts"] if r["status"] != "fresh"]
    if output_format == "json":
        click.echo(json.dumps(report, indent=2))
    elif output_format == "github":
        level = "warning" if warn_only else "error"
        for receipt in problems:
            click.echo(
                f"::{level} file={receipt['source_path']},"
                f"line={receipt.get('receipt_line', 1)},"
                f"title={receipt['status'].capitalize()} mapping receipt::"
                + _receipt_problem(receipt)
            )
        click.echo(_receipt_summary(report))
    else:
        click.echo(_receipt_summary(report))
        for receipt in problems:
            click.echo(
                f"  {receipt['status'].upper()}  {receipt['source_path']}:"
                f"{receipt.get('receipt_line', 1)}  {_receipt_problem(receipt)}"
            )
    if problems and not warn_only:
        sys.exit(1)


def _receipt_summary(report):
    summary = report["summary"]
    return (
        f"Mapping receipts: {summary['fresh']} fresh, {summary['stale']} stale, "
        f"{summary['invalid']} invalid."
    )


def _receipt_problem(receipt):
    if receipt["status"] == "invalid":
        return f"The receipt cannot be validated: {receipt['error']}."
    if receipt.get("binding") == "file":
        changed = (
            f"{receipt['source_path']} changed since the mapping receipt for "
            f"{receipt['symbol_name']} was approved. This older receipt binds to "
            "the whole file; refreshing it binds it to the symbol."
        )
    elif receipt.get("error"):
        changed = f"{receipt['error'].capitalize()}."
    else:
        changed = (
            f"{receipt['symbol_name']} changed since its mapping receipt was approved."
        )
    return (
        f"{changed} Review it with `dag-tool mapping receipt review "
        f"--project-path . --intent-id {receipt['intent_id']}`, then refresh it with a named approver."
    )


@mapping_receipt.command("refresh")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Absolute path to the project directory.",
)
@click.option("--intent-id", required=True, help="Confirmed Intention node GUID.")
@click.option(
    "--evidence-digest",
    required=True,
    help="Evidence digest from the exact receipt review.",
)
@click.option(
    "--approved-by",
    callback=person_option,
    required=True,
    help="Identity of the approver.",
)
@click.option("--approved-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option("--rationale", required=True, help="Reason for refreshing this receipt.")
def mapping_receipt_refresh(
    project_path,
    intent_id,
    evidence_digest,
    approved_by,
    approved_at,
    rationale,
):
    """Refresh exactly one confirmed receipt from approved fresh evidence."""

    try:
        engine = MappingEngine(project_path, Path(project_path) / INTENTION_DAG_FILE)
        approval = MappingApproval.model_validate(
            {
                "approved_by": approved_by,
                "approved_at": audit_time(approved_at, "--approved-at"),
                "rationale": rationale,
            }
        )
        result = engine.refresh_receipt(intent_id, evidence_digest, approval)
        click.echo(json.dumps(result, indent=2))
    except Exception as error:
        click.secho(
            f"Error refreshing mapping receipt: {str(error)}",
            err=True,
            fg="red",
        )
        sys.exit(1)


@cli.command()
@click.option(
    "--intention",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Intention DAG yaml file.",
)
@click.option(
    "--reality",
    required=True,
    type=click.Path(exists=True),
    help="Path to the Reality DAG yaml file.",
)
@click.option(
    "--mode",
    type=click.Choice(["safe", "legacy-structural"]),
    default="safe",
    show_default=True,
    help="Use evidence-gated planning or explicitly request legacy structural output.",
)
@click.option(
    "--max-tasks",
    type=click.IntRange(min=1),
    default=100,
    show_default=True,
    help="Maximum tasks returned by safe planning.",
)
@click.option(
    "--max-candidates",
    type=click.IntRange(min=1),
    default=20,
    show_default=True,
    help="Maximum candidate identities retained in each safe task.",
)
@click.option(
    "--acceptance/--no-acceptance",
    default=True,
    show_default=True,
    help=(
        "Grade acceptance against the evidence.json beside the Intention DAG, so "
        "a confirmed node lacking required evidence stays in the plan (ADR 0003)."
    ),
)
def diff(intention, reality, mode, max_tasks, max_candidates, acceptance):
    """Calculates the diff between Intention DAG and Reality DAG."""
    try:
        intent_manager = DAGManager.load(intention)
        reality_manager = DAGManager.load(reality)
        policy = (
            DiffPolicy.safe(
                max_tasks=max_tasks,
                max_candidates=max_candidates,
            )
            if mode == "safe"
            else DiffPolicy.legacy_structural()
        )
        engine = DiffingEngine(
            intent_manager,
            reality_manager,
            policy=policy,
            evidence=_acceptance_evaluator(intention) if acceptance else None,
        )
        diff_result = engine.calculate_diff()

        click.echo(json.dumps(diff_result, indent=2))
    except Exception as e:
        click.secho(f"Error computing diff: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("reconcile")
@click.option(
    "--intention",
    required=True,
    type=click.Path(exists=True),
    help="Path to the canonical Intention DAG yaml file.",
)
@click.option(
    "--reality",
    required=True,
    type=click.Path(exists=True),
    help="Path to the generated Reality DAG yaml file.",
)
@click.option(
    "--max-items",
    type=click.IntRange(min=1),
    default=100,
    show_default=True,
    help="Maximum evidence records returned without hiding complete totals.",
)
@click.option(
    "--max-candidates",
    type=click.IntRange(min=1),
    default=20,
    show_default=True,
    help="Maximum candidate identities retained in each evidence record.",
)
@click.option(
    "--observed-state",
    type=click.Path(exists=True, dir_okay=False),
    help=(
        "agentic-backlog-kit `abk observe` output to attach as GitHub evidence. "
        "Mapped by canonical GUID; never changes a classification or the "
        "Intention DAG."
    ),
)
@click.option(
    "--evidence",
    "evidence_ledger",
    type=click.Path(exists=True, dir_okay=False),
    help=(
        "Evidence ledger to grade each node's acceptance criteria against "
        "(ADR 0003). Never changes a classification."
    ),
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False),
    help="Atomically write the JSON report instead of printing it.",
)
def reconcile(
    intention,
    reality,
    max_items,
    max_candidates,
    observed_state,
    evidence_ledger,
    output,
):
    """Render a bounded, read-only reconciliation evidence report."""

    try:
        intent_manager = DAGManager.load(intention)
        reality_manager = DAGManager.load(reality)
        observed = load_observed_state(observed_state) if observed_state else None
        evaluator = (
            EvidenceEvaluator(
                load_evidence_ledger(evidence_ledger),
                project_root=_workspace_root(intention),
            )
            if evidence_ledger
            else None
        )
        report = ReconciliationEngine(
            intent_manager,
            reality_manager,
            observed_state=observed,
            evidence=evaluator,
        ).analyze(
            max_items=max_items,
            max_candidates=max_candidates,
        )
        if output:
            write_reconciliation_report(
                report,
                output,
                protected_paths=(intention, reality)
                + ((observed_state,) if observed_state else ())
                + ((evidence_ledger,) if evidence_ledger else ()),
            )
            click.echo(f"Reconciliation report saved to {output}.")
        else:
            click.echo(json.dumps(report, indent=2))
    except Exception as e:
        click.secho(f"Error reconciling DAGs: {str(e)}", err=True, fg="red")
        sys.exit(1)


def _acceptance_ledger_path(intention_path):
    return Path(os.path.abspath(intention_path)).parent / "evidence.json"


def _acceptance_evaluator(intention_path):
    """Evaluate the ledger beside the Intention DAG; missing means empty."""

    return EvidenceEvaluator(
        load_evidence_ledger(_acceptance_ledger_path(intention_path)),
        project_root=_workspace_root(intention_path),
    )


def _workspace_root(intention_path):
    """The project root when the DAG sits in its framework workspace."""

    parent = Path(os.path.abspath(intention_path)).parent
    return parent.parent if parent.name == ".aio-agentic-sdlc" else None


@cli.group("wording")
def wording():
    """Plain wording that a user interface shows beside the technical text.

    It has no authority: a person approves the requirement, not its wording.
    """


@wording.command("missing")
@click.option("--project-path", default=".", show_default=True)
@click.option("--intent-id", help="Only this requirement, also when it is rejected.")
def wording_missing(project_path, intent_id):
    """Print the texts without plain wording, as a form to fill in. Read-only.

    Fill in the empty values and store them with `wording set`.
    """
    try:
        form = missing_wording(project_view(project_path), project_path, intent_id)
        click.echo(json.dumps(form, indent=2, ensure_ascii=False))
    except Exception as e:
        click.secho(f"Error reading the wording: {str(e)}", err=True, fg="red")
        sys.exit(1)


@wording.command("set")
@click.option("--project-path", default=".", show_default=True)
@click.option(
    "--file",
    required=True,
    type=click.File("r", encoding="utf-8"),
    help="The filled-in form from `wording missing`, or - for standard input.",
)
def wording_set(project_path, file):
    """Store plain wording. Texts you left empty stay as they are."""
    try:
        count = set_wording(project_view(project_path), project_path, file.read())
        click.echo(f"Stored the plain wording of {count} text(s).")
    except Exception as e:
        click.secho(f"Error storing the wording: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group("evidence")
def evidence():
    """Record acceptance evidence in the committed ledger (ADR 0003)."""


@evidence.command("record")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Path to the project containing the canonical framework workspace.",
)
@click.option("--intent-id", required=True, help="Canonical Intention node GUID.")
@click.option("--criterion-id", required=True, help="Acceptance criterion ID.")
@click.option(
    "--reference", required=True, help="The criterion's required evidence reference."
)
@click.option(
    "--level",
    required=True,
    type=click.Choice(
        [
            level.value
            for level in EvidenceLevel
            if level not in (EvidenceLevel.DECLARED, EvidenceLevel.MAPPED)
        ]
    ),
    help="Evidence level this record demonstrates.",
)
@click.option(
    "--locator",
    required=True,
    help="Where the evidence lives: a path, test node ID or URL.",
)
@click.option("--summary", required=True, help="What the evidence shows.")
@click.option(
    "--recorded-by",
    callback=person_option,
    required=True,
    help="Identity recording the evidence.",
)
@click.option("--recorded-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--approved-by",
    callback=person_option,
    help="The approver; required for approved evidence.",
)
def evidence_record(
    project_path,
    intent_id,
    criterion_id,
    reference,
    level,
    locator,
    summary,
    recorded_by,
    recorded_at,
    approved_by,
):
    """Append one record bound to an existing acceptance criterion."""

    try:
        root = Path(os.path.abspath(project_path))
        record = EvidenceRecord(
            intent_id=intent_id,
            criterion_id=criterion_id,
            reference=reference,
            level=level,
            locator=locator,
            summary=summary,
            recorded_by=recorded_by,
            recorded_at=audit_time(recorded_at, "--recorded-at"),
            approved_by=approved_by,
        )
        intention = DAGManager.load(str(root / INTENTION_DAG_FILE))
        count = record_evidence(
            root / EVIDENCE_LEDGER_FILE, intention, record, project_root=root
        )
        click.echo(f"Recorded {level} evidence for {criterion_id} ({count} records).")
    except Exception as e:
        click.secho(f"Error recording evidence: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group("qa")
def qa():
    """Choose the disposition of agentic-qa-kit findings (Seam B)."""


_PROJECT_PATH = click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Path to the project containing the canonical framework workspace.",
)
_FINDINGS = click.option(
    "--findings",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="An `aqk-findings` document exported by agentic-qa-kit.",
)


@cli.command("propose-brief")
@_PROJECT_PATH
@click.option(
    "--brief",
    type=click.Path(exists=True, dir_okay=False),
    help=f"The product brief (default: {BRIEF_FILE} in the project).",
)
@click.option(
    "--decision",
    "decisions",
    multiple=True,
    help="Propose only this decision id. Repeatable (default: every decision).",
)
@click.option("--write", is_flag=True, help="Record the proposals. Approves nothing.")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"]),
    default="human",
    show_default=True,
)
def propose_brief(project_path, brief, decisions, write, output_format):
    """Propose requirements from an agentic-product-playbook brief (Seam C).

    Shows what would change unless --write is given. Each decision becomes one
    requirement that waits for a person's approval.
    """

    try:
        root = Path(os.path.abspath(project_path))
        report = propose_from_brief(
            root,
            load_brief(brief or root / BRIEF_FILE),
            decision_ids=list(decisions),
            write=write,
            at=audit_time(None, "--recorded-at"),
        )
        if output_format == "json":
            click.echo(json.dumps(report, indent=2))
        else:
            click.echo(render_brief_report(report))
    except Exception as e:
        click.secho(f"Error proposing from the brief: {str(e)}", err=True, fg="red")
        sys.exit(1)


@qa.command("propose")
@_PROJECT_PATH
@_FINDINGS
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"]),
    default="human",
    show_default=True,
    help="Render a human brief or the complete machine report.",
)
def qa_propose(project_path, findings, output_format):
    """Propose revert-node or bug-handoff for each finding. Read-only."""

    try:
        root = Path(os.path.abspath(project_path))
        report = propose_dispositions(
            load_findings(findings),
            DAGManager.load(str(root / INTENTION_DAG_FILE)),
            ledger=load_evidence_ledger(root / EVIDENCE_LEDGER_FILE),
        )
        if output_format == "json":
            click.echo(json.dumps(report, indent=2))
        else:
            click.echo(render_proposals(report))
    except Exception as e:
        click.secho(f"Error proposing QA dispositions: {str(e)}", err=True, fg="red")
        sys.exit(1)


@qa.command("ask")
@_PROJECT_PATH
@_FINDINGS
def qa_ask(project_path, findings):
    """Put findings that no approved requirement covers in the inbox.

    Each waits there with its reproduction until a person answers through
    `dag-tool qa record`. Nothing is drafted or handed to a board before that.
    """

    try:
        root = Path(os.path.abspath(project_path))
        waiting = ask_about_outside_findings(root, load_findings(findings))
        if not waiting:
            click.echo("No finding needs an answer.")
        for document in waiting:
            click.echo(f"Waiting for a person: {document}")
    except Exception as e:
        click.secho(f"Error asking about QA findings: {str(e)}", err=True, fg="red")
        sys.exit(1)


@qa.command("record")
@_PROJECT_PATH
@_FINDINGS
@click.option("--session-id", required=True, help="The finding's QA session ID.")
@click.option("--finding-id", required=True, help="The QA finding ID.")
@click.option(
    "--disposition",
    required=True,
    type=click.Choice([REVERT_NODE, NEW_REQUIREMENT, LEAVE]),
    help="The chosen disposition.",
)
@click.option(
    "--criterion-id",
    help="For revert-node: the node's acceptance criterion the finding reopens.",
)
@click.option(
    "--reason",
    required=True,
    help="Why this was chosen. For new-requirement and leave: the person's words.",
)
@click.option(
    "--recorded-by",
    callback=person_option,
    required=True,
    help="Identity recording it.",
)
@click.option("--recorded-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--approved-by",
    callback=person_option,
    help="The person deciding. Every disposition needs one.",
)
@click.option("--name", help="For new-requirement: its name (default: the title).")
@click.option(
    "--type",
    "node_type",
    type=click.Choice([t.value for t in NodeType]),
    default=NodeType.COMPONENT.value,
    show_default=True,
    help="For new-requirement: its node type.",
)
def qa_record(
    project_path,
    findings,
    session_id,
    finding_id,
    disposition,
    criterion_id,
    reason,
    recorded_by,
    recorded_at,
    approved_by,
    name,
    node_type,
):
    """Record one finding's disposition and reason in the evidence ledger.

    revert-node reopens one acceptance criterion of an approved node, so the
    node returns to the diff as verification work. It never edits the Intention
    DAG. new-requirement drafts a requirement that waits for approval, and leave
    settles the finding. Both are a person's answer.
    """

    try:
        root = Path(os.path.abspath(project_path))
        document = load_findings(findings)
        when = audit_time(recorded_at, "--recorded-at")
        if disposition != REVERT_NODE:
            if criterion_id:
                raise ValueError(f"{disposition} reopens no criterion")
            record = answer_finding(
                root,
                document,
                session_id=session_id,
                finding_id=finding_id,
                disposition=disposition,
                reason=reason,
                recorded_by=recorded_by,
                recorded_at=when,
                approved_by=approved_by,
                name=name,
                node_type=node_type,
            )
        else:
            record = record_disposition(
                root / EVIDENCE_LEDGER_FILE,
                document,
                DAGManager.load(str(root / INTENTION_DAG_FILE)),
                session_id=session_id,
                finding_id=finding_id,
                disposition=disposition,
                reason=reason,
                recorded_by=recorded_by,
                recorded_at=when,
                criterion_id=criterion_id,
                approved_by=approved_by,
                project_root=root,
            )
        click.echo(f"Recorded {record.disposition} for {record.source}.")
        if record.disposition == "revert-node":
            click.echo(
                f"Criterion {record.criterion_id} of {record.intent_id} is reopened: "
                "the node stays in the diff until evidence recorded after this "
                "finding meets it."
            )
        elif record.disposition == NEW_REQUIREMENT:
            click.echo(
                f"Drafted requirement {record.intent_id}. It waits for approval: "
                f"review it with `dag-tool intent-summary --file {INTENTION_DAG_FILE} "
                f"--node-id {record.intent_id}`, then record the person's decision "
                "with `dag-tool intent decide`."
            )
        else:
            click.echo("It stays as it is and is not raised again.")
    except Exception as e:
        click.secho(f"Error recording the QA disposition: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("visualize")
@click.option(
    "--project-path",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Path to the project containing the canonical framework workspace.",
)
@click.option(
    "--view",
    required=True,
    type=click.Choice(["intention", "reality", "comparison"], case_sensitive=False),
    help="DAG view to render.",
)
@click.option("--focus-node", "focus_node_id", help="Canonical node GUID to focus.")
@click.option(
    "--depth",
    type=click.IntRange(min=0),
    default=1,
    show_default=True,
    help="Incoming and outgoing neighborhood depth.",
)
@click.option(
    "--max-items",
    type=click.IntRange(min=1),
    default=100,
    show_default=True,
    help="Maximum records returned without hiding complete totals.",
)
@click.option(
    "--max-edges",
    type=click.IntRange(min=1),
    default=200,
    show_default=True,
    help="Maximum intended and observed relationships returned per collection.",
)
@click.option(
    "--max-candidates",
    type=click.IntRange(min=1),
    default=20,
    show_default=True,
    help="Maximum identity candidates and nested source locations per record.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "mermaid", "json"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Output rendering format.",
)
def visualize(
    project_path,
    view,
    focus_node_id,
    depth,
    max_items,
    max_edges,
    max_candidates,
    output_format,
):
    """Render canonical DAGs without mutating project or framework state."""

    try:
        engine = DAGVisualizationEngine.from_project(project_path)
        report = engine.build_report(
            view=view,
            focus_node_id=focus_node_id,
            depth=depth,
            max_items=max_items,
            max_edges=max_edges,
            max_candidates=max_candidates,
        )
        click.echo(render_dag(report, output_format))
    except Exception as e:
        click.secho(f"Error visualizing DAGs: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("triage")
@click.option(
    "--intention",
    required=True,
    type=click.Path(exists=True),
    help="Path to the canonical Intention DAG yaml file.",
)
@click.option(
    "--reality",
    required=True,
    type=click.Path(exists=True),
    help="Path to the generated Reality DAG yaml file.",
)
@click.option(
    "--decisions",
    type=click.Path(exists=True, dir_okay=False),
    help=DECISIONS_HELP,
)
@click.option(
    "--max-items",
    type=click.IntRange(min=1),
    default=100,
    show_default=True,
    help="Maximum triage records returned without hiding complete totals.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"], case_sensitive=False),
    default="human",
    show_default=True,
    help="Render a human brief or the complete machine report.",
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False),
    help="Atomically write the JSON report instead of printing it.",
)
@click.option(
    "--acceptance/--no-acceptance",
    default=True,
    show_default=True,
    help=(
        "Grade acceptance against the evidence.json beside the Intention DAG, so "
        "a confirmed node lacking required evidence stays in the plan (ADR 0003)."
    ),
)
def triage(intention, reality, decisions, max_items, output_format, output, acceptance):
    """Classify safe reconciliation work before backlog execution."""

    try:
        intent_manager = DAGManager.load(intention)
        reality_manager = DAGManager.load(reality)
        decision_set, decisions = _decisions(decisions, Path(intention).parent)
        report = DriftTriageEngine(
            intent_manager,
            reality_manager,
            evidence=_acceptance_evaluator(intention) if acceptance else None,
        ).analyze(
            decisions=decision_set,
            max_items=max_items,
        )
        if output:
            protected_paths = [intention, reality]
            if decisions:
                protected_paths.append(decisions)
            if acceptance:
                protected_paths.append(str(_acceptance_ledger_path(intention)))
            write_reconciliation_report(
                report,
                output,
                protected_paths=tuple(protected_paths),
            )
            click.echo(f"Drift triage report saved to {output}.")
        elif output_format.casefold() == "json":
            click.echo(json.dumps(report, indent=2))
        else:
            click.echo(render_drift_triage(report))
    except Exception as e:
        click.secho(
            f"Error triaging reconciliation drift: {str(e)}", err=True, fg="red"
        )
        sys.exit(1)


@cli.command("triage-decide")
@click.option(
    "--intention",
    required=True,
    type=click.Path(exists=True),
    help="Path to the canonical Intention DAG yaml file.",
)
@click.option(
    "--reality",
    required=True,
    type=click.Path(exists=True),
    help="Path to the generated Reality DAG yaml file.",
)
@click.option(
    "--decisions",
    type=click.Path(dir_okay=False),
    help=(
        "Decision file to create or add to (default: changes/decisions.json "
        "beside the Intention DAG, which every other command reads). New files bind each decision to "
        "its own subject; a version 1 file is added to only while its plan "
        "digest is current."
    ),
)
@click.option(
    "--subject-key",
    required=True,
    help="The triage item's subject key, for example intent:<GUID>.",
)
@click.option(
    "--classification",
    required=True,
    type=click.Choice([c.value for c in DriftClassification]),
)
@click.option("--rationale", required=True, help="Why the person decided this.")
@click.option(
    "--evidence",
    "evidence_refs",
    required=True,
    multiple=True,
    help="What the decision rests on: a path, test or URL. Repeatable.",
)
@click.option(
    "--decided-by", callback=person_option, required=True, help="The person deciding."
)
@click.option("--decided-at", help="Timezone-aware ISO-8601 time (default: now).")
@click.option(
    "--acceptance/--no-acceptance",
    default=True,
    show_default=True,
    help="Bind to the digest that includes the evidence ledger, as triage does.",
)
def triage_decide(
    intention,
    reality,
    decisions,
    subject_key,
    classification,
    rationale,
    evidence_refs,
    decided_by,
    decided_at,
    acceptance,
):
    """Record one person's triage decision, bound to its subject's current facts.

    A new file is written at version 2: each decision binds to the digest of
    its own subject, so it stays valid until that subject changes. An existing
    version 1 file binds to the whole plan digest and is added to only while
    that digest is current. A stale version 1 file is refused, never silently
    re-bound: its decisions were made against a different state and must be
    re-derived.
    """
    try:
        decisions = decisions or default_decisions_file(Path(intention).parent)
        engine = DriftTriageEngine(
            DAGManager.load(intention),
            DAGManager.load(reality),
            evidence=_acceptance_evaluator(intention) if acceptance else None,
        )
        item = record_triage_decision(
            engine,
            decisions,
            subject_key=subject_key,
            classification=DriftClassification(classification),
            rationale=rationale,
            evidence=list(evidence_refs),
            decided_by=decided_by,
            decided_at=audit_time(decided_at, "--decided-at"),
        )
        authorized = "yes" if item["implementation_authorized"] else "no"
        click.echo(
            f"Recorded {classification} for {subject_key} by {decided_by} in "
            f"{decisions}. Implementation authorized: {authorized}."
        )
    except Exception as e:
        click.secho(f"Error recording triage decision: {str(e)}", err=True, fg="red")
        sys.exit(1)


def _decisions(named, workspace):
    """Read the named decisions or the workspace's own, and say when it is those."""

    decision_set, path = read_decisions(named, workspace)
    if path is not None and not named:
        click.echo(f"Using the triage decisions in {path.as_posix()}.", err=True)
    return decision_set, None if path is None else str(path)


@cli.command("trace")
@click.option(
    "--project-path",
    default=".",
    show_default=True,
    type=click.Path(exists=True, file_okay=False),
    help="Project containing the framework workspace.",
)
@click.option("--intent-id", required=True, help="Canonical Intention node GUID.")
@click.option(
    "--decisions",
    type=click.Path(exists=True, dir_okay=False),
    help=DECISIONS_HELP,
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["markdown", "json"], case_sensitive=False),
    default="markdown",
    show_default=True,
)
@click.option(
    "--output",
    type=click.Path(dir_okay=False),
    help="Write the report to this file instead of printing it.",
)
def trace(project_path, intent_id, decisions, output_format, output):
    """Explain one requirement end to end in plain language. Read-only.

    From the stated want through approval, authorized work, the implementing
    symbol and the evidence for each acceptance criterion, to whether it is
    done.
    """
    try:
        decision_set, _ = _decisions(decisions, Path(project_path) / WORKSPACE_DIR)
        result = build_trace(project_path, intent_id, decisions=decision_set)
        text = (
            json.dumps(result, indent=2) + "\n"
            if output_format == "json"
            else render_trace_markdown(result)
        )
        if output:
            target = guarded_file_path(output, create_parent=True)
            target.write_text(text, encoding="utf-8")
            click.echo(f"Traceability report saved to {output}.")
        else:
            click.echo(text, nl=False)
    except Exception as e:
        click.secho(f"Error building the trace: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("demo")
@click.option(
    "--directory",
    required=True,
    type=click.Path(file_okay=False),
    help="An empty or new directory for the throwaway demo project.",
)
@click.option(
    "--approver",
    required=True,
    help="Your name. It is recorded on every approval you give at a gate.",
)
@click.option(
    "--yes",
    is_flag=True,
    help="Approve every gate without asking. Only for unattended runs such as CI.",
)
@click.option(
    "--agent-command",
    help=(
        "Run a real agent CLI instead of the scripted one, for example "
        '"claude -p --permission-mode acceptEdits". The work order arrives '
        "on its stdin, and the CLI must be able to edit files without asking."
    ),
)
def demo(directory, approver, yes, agent_command):
    """Take one requirement through the whole loop in a throwaway project.

    Intent, approval, authorized work, implementation by an agent, source
    mapping, tests, evidence and completion, using only public commands. It
    stops at each approval gate and asks you, unless --yes.
    """
    import shlex

    from aio_agentic_sdlc.closed_loop_demo import ClosedLoopDemo, DemoError

    if not yes and not sys.stdin.isatty():
        click.secho(
            "The demo asks for approval at each gate. Run it in a terminal, or "
            "pass --yes for an unattended run.",
            err=True,
            fg="red",
        )
        sys.exit(2)

    def confirm(question):
        if yes:
            click.echo(f"  {question} yes (--yes)")
            return True
        return click.confirm(f"  {question}", default=False)

    try:
        ClosedLoopDemo(
            directory,
            approver=approver,
            confirm=confirm,
            agent_command=shlex.split(agent_command) if agent_command else None,
            echo=click.echo,
        ).run()
    except DemoError as e:
        click.secho(f"The loop did not close: {e}", err=True, fg="red")
        sys.exit(1)


@cli.group("benchmark-intent")
def benchmark_intent():
    """Measure intent translation against the golden corpus (ROADMAP M4)."""


@benchmark_intent.command("score")
@click.option(
    "--translations",
    "runs",
    required=True,
    multiple=True,
    type=click.Path(exists=True, file_okay=False),
    help=(
        "A directory of translations, one <case>.json per case and "
        "<case>.after.json after feedback. Repeat for repeated runs; stability "
        "needs at least two."
    ),
)
@click.option(
    "--corpus",
    type=click.Path(exists=True),
    help="Corpus directory or corpus.yaml. Defaults to the packaged corpus.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["human", "json"], case_sensitive=False),
    default="human",
    show_default=True,
)
def benchmark_intent_score(runs, corpus, output_format):
    """Score translations; exit 1 when a threshold fails. Read-only."""
    from aio_agentic_sdlc.intent_benchmark import (
        BenchmarkError,
        load_corpus,
        render_report,
        score,
    )

    try:
        report = score(load_corpus(corpus), runs)
    except BenchmarkError as e:
        click.secho(f"Error scoring the benchmark: {e}", err=True, fg="red")
        sys.exit(2)
    if output_format == "json":
        click.echo(json.dumps(report, indent=2))
    else:
        click.echo(render_report(report), nl=False)
    if not report["passed"]:
        sys.exit(1)


@benchmark_intent.command("run")
@click.option(
    "--agent-command",
    required=True,
    help='The translator CLI, for example "claude -p". The prompt is on stdin.',
)
@click.option(
    "--output",
    required=True,
    type=click.Path(file_okay=False),
    help="Directory for this run's translations.",
)
@click.option(
    "--corpus",
    type=click.Path(exists=True),
    help="Corpus directory or corpus.yaml. Defaults to the packaged corpus.",
)
@click.option(
    "--timeout",
    type=click.IntRange(min=1),
    default=300,
    show_default=True,
    help="Seconds allowed for each translation.",
)
def benchmark_intent_run(agent_command, output, corpus, timeout):
    """Translate every case with an agent CLI, then score it with `score`."""
    import shlex

    from aio_agentic_sdlc.intent_benchmark import (
        BenchmarkError,
        load_corpus,
        run_translator,
    )

    try:
        failures = run_translator(
            load_corpus(corpus), shlex.split(agent_command), output, timeout=timeout
        )
    except BenchmarkError as e:
        click.secho(f"Error running the translator: {e}", err=True, fg="red")
        sys.exit(2)
    for failure in failures:
        click.secho(f"  {failure}", err=True, fg="yellow")
    click.echo(
        f"Wrote translations to {output}. Score them with: "
        f"dag-tool benchmark-intent score --translations {output}"
    )


@cli.command("export-abk")
@click.option(
    "--intention",
    required=True,
    type=click.Path(exists=True),
    help="Path to the canonical Intention DAG yaml file.",
)
@click.option(
    "--reality",
    required=True,
    type=click.Path(exists=True),
    help="Path to the generated Reality DAG yaml file.",
)
@click.option(
    "--base-manifest",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Agentic Backlog Kit manifest supplying github, workflow and scoring.",
)
@click.option(
    "--output",
    required=True,
    type=click.Path(dir_okay=False),
    help="Where to write the manifest; may be the base manifest itself.",
)
@click.option(
    "--observed-state",
    type=click.Path(exists=True, dir_okay=False),
    help="`abk observe` document; exported items whose issue is closed are dropped.",
)
@click.option(
    "--decisions",
    type=click.Path(exists=True, dir_okay=False),
    help=DECISIONS_HELP,
)
def export_abk(intention, reality, base_manifest, output, observed_state, decisions):
    """Project authorized work into an Agentic Backlog Kit manifest (Seam A).

    Writes one manifest file and never calls GitHub: apply it with the kit's
    own plan, confirm and apply flow.
    """

    try:
        decision_set, decisions = _decisions(decisions, Path(intention).parent)
        observed = load_observed_state(observed_state) if observed_state else None
        base = json.loads(guarded_file_path(base_manifest).read_text(encoding="utf-8"))
        manifest = export_abk_manifest(
            DAGManager.load(intention),
            DAGManager.load(reality),
            base,
            evidence=_acceptance_evaluator(intention),
            decisions=decision_set,
            observed_state=observed,
        )
        write_reconciliation_report(
            manifest,
            output,
            protected_paths=(
                intention,
                reality,
                str(_acceptance_ledger_path(intention)),
                *([decisions] if decisions else []),
                *([observed_state] if observed_state else []),
            ),
        )
        exported = [item for item in manifest["items"] if item.get("guid")]
        click.echo(
            f"Exported {len(exported)} GUID item(s) to {output}. Review and apply "
            "it with the backlog kit's plan and apply flow."
        )
        finished = newly_finished(base, manifest)
        if finished:
            transitions = " ".join(
                f"--transition {item_id}={next(i['status'] for i in manifest['items'] if i['id'] == item_id)}"
                for item_id in finished
            )
            click.echo(
                f"{len(finished)} item(s) left the diff. The kit keeps an existing "
                "card's Status, so move them with its reviewed transition: "
                f"sync-plan {transitions}"
            )
    except Exception as e:
        click.secho(f"Error exporting the ABK manifest: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.command("generate-reality")
@click.option(
    "--dir",
    required=True,
    type=click.Path(exists=True),
    help="Root directory to analyze.",
)
@click.option("--system", default="System", help="Name of the root system node.")
@click.option(
    "--output",
    required=True,
    type=click.Path(),
    help="Path to save the generated Reality DAG yaml file.",
)
def generate_reality(dir, system, output):
    """Generates a Reality DAG by statically analyzing source code in the given directory."""
    try:
        with dag_file_lock(output) as guarded_output:
            generator = RealityDAGGenerator(root_dir=dir, system_name=system)
            reality_dag = generator.generate()
            reality_dag.save(str(guarded_dag_path(guarded_output)))
        click.echo(f"Reality DAG generated and saved to {output}.")
        if notice := unread_notice(dir):
            click.secho(notice, err=True, fg="yellow")
    except Exception as e:
        click.secho(f"Error generating reality DAG: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group()
def node():
    """Node manipulation commands."""
    pass


@node.command("add")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--id", required=True, help="Node ID")
@click.option(
    "--type",
    required=True,
    type=click.Choice([t.value for t in NodeType]),
    help="Node Type",
)
@click.option("--name", required=True, help="Node Name")
@click.option("--domain", help="Node Domain")
@click.option("--description", help="Node Description")
def node_add(file, id, type, name, domain, description):
    """Add a new node."""
    try:
        node_obj = Node(
            id=id,
            type=NodeType(type),
            name=name,
            domain=domain,
            description=description,
        )
        mutate_dag_file(file, lambda manager: manager.add_node(node_obj))
        click.echo(f"Node '{id}' added successfully.")
    except Exception as e:
        click.secho(f"Error adding node: {str(e)}", err=True, fg="red")
        sys.exit(1)


@node.command("update")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--id", required=True, help="Node ID")
@click.option(
    "--type",
    "node_type",
    type=click.Choice([t.value for t in NodeType]),
    help="Node Type",
)
@click.option("--name", help="Node Name")
@click.option("--domain", help="Node Domain")
@click.option("--description", help="Node Description")
def node_update(file, id, node_type, name, domain, description):
    """Update an existing node."""
    try:
        mutate_dag_file(
            file,
            lambda manager: manager.update_node(
                id,
                type=node_type,
                name=name,
                domain=domain,
                description=description,
            ),
        )
        click.echo(f"Node '{id}' updated successfully.")
    except Exception as e:
        click.secho(f"Error updating node: {str(e)}", err=True, fg="red")
        sys.exit(1)


@node.command("remove")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--id", required=True, help="Node ID")
def node_remove(file, id):
    """Remove a node."""
    try:
        mutate_dag_file(file, lambda manager: manager.remove_node(id))
        click.echo(f"Node '{id}' removed successfully.")
    except Exception as e:
        click.secho(f"Error removing node: {str(e)}", err=True, fg="red")
        sys.exit(1)


@node.command("list")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--domain", help="Filter by Domain")
@click.option(
    "--type", type=click.Choice([t.value for t in NodeType]), help="Filter by Type"
)
@click.option(
    "--output",
    type=click.Choice(["json", "text"]),
    default="text",
    help="Output format",
)
def node_list(file, domain, type, output):
    """List nodes."""
    try:
        manager = DAGManager.load(file)
        node_type = NodeType(type) if type else None
        nodes = manager.find_nodes(domain=domain, type=node_type)

        if output == "json":
            click.echo(
                json.dumps(
                    [n.model_dump(mode="json", exclude_none=True) for n in nodes],
                    indent=2,
                )
            )
        else:
            for n in nodes:
                click.echo(f"{n.id} ({n.type.value}) - {n.name}")
    except Exception as e:
        click.secho(f"Error listing nodes: {str(e)}", err=True, fg="red")
        sys.exit(1)


@cli.group()
def edge():
    """Edge manipulation commands."""
    pass


@edge.command("add")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--source", required=True, help="Source Node ID")
@click.option("--target", required=True, help="Target Node ID")
@click.option(
    "--type",
    required=True,
    type=click.Choice([t.value for t in EdgeType]),
    help="Edge Type",
)
@click.option("--description", help="Edge Description")
def edge_add(file, source, target, type, description):
    """Add an edge."""
    try:
        edge_obj = Edge(
            source=source, target=target, type=EdgeType(type), description=description
        )
        mutate_dag_file(file, lambda manager: manager.add_edge(edge_obj))
        click.echo(f"Edge {source} -> {target} ({type}) added successfully.")
    except Exception as e:
        click.secho(f"Error adding edge: {str(e)}", err=True, fg="red")
        sys.exit(1)


@edge.command("remove")
@click.option(
    "--file",
    required=True,
    type=click.Path(exists=True),
    help="Path to the DAG yaml file.",
)
@click.option("--source", required=True, help="Source Node ID")
@click.option("--target", required=True, help="Target Node ID")
@click.option(
    "--type",
    required=True,
    type=click.Choice([t.value for t in EdgeType]),
    help="Edge Type",
)
def edge_remove(file, source, target, type):
    """Remove an edge."""
    try:
        mutate_dag_file(
            file,
            lambda manager: manager.remove_edge(source, target, EdgeType(type)),
        )
        click.echo(f"Edge {source} -> {target} ({type}) removed successfully.")
    except Exception as e:
        click.secho(f"Error removing edge: {str(e)}", err=True, fg="red")
        sys.exit(1)


if __name__ == "__main__":
    cli()


@cli.command("guids")
@click.option(
    "--project-path", default=".", show_default=True, help="Project root to scan."
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
)
def guids(project_path, output_format):
    """List the Intention GUIDs the project's files claim; exit 1 on a problem.

    Reads Python comment markers with Tree-Sitter and agent frontmatter with
    PyYAML. Reports malformed markers, GUIDs claimed twice, and GUIDs the
    Intention DAG does not define. Read-only.
    """
    from aio_agentic_sdlc.guid_extractor import (
        GuidExtractionError,
        render_scan,
        scan_project,
    )

    try:
        report = scan_project(project_path)
    except GuidExtractionError as error:
        raise click.ClickException(str(error)) from error
    if output_format == "json":
        click.echo(json.dumps(report, indent=2))
    else:
        click.echo(render_scan(report))
    sys.exit(0 if report["passed"] else 1)


@cli.command("doctor")
@click.option(
    "--project",
    "project_path",
    default=".",
    type=click.Path(file_okay=False),
    help="Project to check. Defaults to the current directory.",
)
@click.option(
    "--no-mcp",
    is_flag=True,
    help="Skip the MCP handshake (it starts the server once).",
)
@click.option("--timeout", default=60.0, show_default=True, help="Seconds for MCP.")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
)
def doctor(project_path, no_mcp, timeout, output_format):
    """Check the installation and project state; exit 1 on a failure. Read-only."""
    from aio_agentic_sdlc.install_check import render_doctor, run_doctor

    report = run_doctor(project_path, mcp=not no_mcp, timeout=timeout)
    if output_format == "json":
        click.echo(json.dumps(report, indent=2))
    else:
        click.echo(render_doctor(report))
    sys.exit(0 if report["passed"] else 1)
