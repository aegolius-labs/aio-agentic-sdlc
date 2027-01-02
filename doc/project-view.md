# The project view

`aio-sdlc view` prints one JSON document about the project in the current folder. It
is what a user interface reads, so that it never has to read the DAGs, the evidence
ledger or the backlog itself. The command writes nothing and uses no model.

The document is a view over the layers in [authority-model.md](authority-model.md).
It is not a source of truth. Every change still goes through a command, and every
approval is still a person's.

The example is
[`tests/fixtures/project-view/view.json`](../tests/fixtures/project-view/view.json).
It holds one requirement in each state except `not_compared`.

## Top level

| Field | Meaning |
| --- | --- |
| `contract`, `contract_version` | `sdlc-project-view`, 1 |
| `generator` | The framework version that wrote it |
| `project` | `name`, and `set_up`: false when the folder doesn't use the framework |
| `summary` | `needs_you`, `working`, `building`, and `states`: how many requirements are in each state |
| `requirements` | See below |
| `other_work` | Work that belongs to no single requirement, such as a missing link between two |
| `findings` | Defects that testing found outside every requirement. A person decides on each, with its `actions`. A finding asked about before 0.75.0 has none until `dag-tool qa ask` runs again |
| `notices` | Things that limit what the view can say, such as code that isn't read |
| `digest` | Changes only when something above changes. Redraw when it does |
| `code_read_at` | When the file about the code was last written. The view never reads the code again. A fresh Git checkout also sets this time |
| `generated_at` | When this document was made |

`needs_you` counts requirements, other work and findings that wait for a person.

## A requirement

| Field | Meaning |
| --- | --- |
| `id` | Its GUID, which never changes |
| `name`, `description`, `type` | From the requirement |
| `revision` | The revision a later change must name |
| `state`, `needs_you` | See below |
| `ask` | The question for the person, or null when the state doesn't wait for one |
| `note` | Why it is in this state, or null |
| `said` | What the person said, in their own words, where that was recorded |
| `questions` | Open questions, as text. No answer options are recorded |
| `answered` | `question` and `answer` for each question that is settled |
| `late_answers` | Answers that came after the text was written, while it waits for a yes. Its checks may not say yet what was answered. `aio-sdlc revise` has an agent work them in |
| `assumptions` | What was filled in without asking. Show it before a person approves |
| `checks` | `id`, `statement`, `satisfied`: whether the evidence it requires is there, and `plain`: the statement in plain wording, or null |
| `plain` | `title`, `summary`, `note` and `questions` in plain wording. See below |
| `reported` | Problems that sent finished work back and aren't fixed yet: `check`, `problem` in the reporter's words, `from` (`person` or `testing`), `by` (a person's typed name, or null) and `at` |
| `built` | What the agent says it built, once it has finished: `code`, `tests` (`check` and `test`), `missing` (what it didn't name), `said` (its own words about what it made, or null) and `qa` (what the second agent reported, or null). Null when there is nothing to show. These are the agent's claims, not evidence |
| `approval` | `state`, `by` and `at`. `by` is a typed name, not a verified identity |
| `changed_at` | When its text, approval, evidence, acceptance or delivery last changed |
| `depends_on` | GUIDs of the requirements it depends on |
| `actions` | What a person can do now |

## Plain wording

Requirements are written for agents. `plain` holds the same texts for a person who
doesn't read technical wording: `title` for `name`, `summary` for `description`, `note`,
and `questions` in the order of `questions`. Each value is null when nobody has worded
that text, and then a user interface shows the original.

The agent that writes a requirement also writes the wording, with `dag-tool wording
missing` and `dag-tool wording set`. It is stored in
`.aio-agentic-sdlc/plain-wording.json`, under the exact text it rewords. When that text
changes, the wording is null until someone words it again.

The wording is a paraphrase without authority. An approval covers the requirement, so
keep the original within reach wherever a person approves or accepts.

## States

A requirement is in exactly one state. The first one that fits wins:

| State | It means | Waits for a person |
| --- | --- | --- |
| `rejected` | The person turned it down | |
| `question` | It isn't approved, and a question is open | yes |
| `to_approve` | It isn't approved yet | yes |
| `revising` | The person asked for a change, and an agent has yet to rewrite it. `note` has their words | |
| `to_accept` | The work is finished. The person accepts it or sends it back | yes |
| `on_hold` | Something blocks it. `note` says what | yes |
| `building` | An agent works on it now. No stage or percentage is known | |
| `not_compared` | The code was never compared with the requirements | |
| `to_decide` | It isn't known whether the code already does it | yes |
| `queued` | An agent can work on it next | |
| `set_aside` | A person decided not to have it built, or the framework can't observe it | |
| `working` | It is in the code, and every check has its evidence | |

A run that was killed can leave a requirement at `building`.

## Actions

An action has an `id`, a `command` as a list of arguments, and `needs`. Each name in
`needs` appears in the command as `{name}` and is a value the person supplies.
Replace it, then start the command without a shell. That way nothing has to be quoted.

| `id` | What it does |
| --- | --- |
| `approve_and_queue` | Approves a requirement and records that it isn't built yet, with one yes. It is there only when nothing in the code looks like the requirement, and `note` says so: show that before the person answers. The command reads the code again. If something looks like it by then, only the approval is recorded and the state becomes `to_decide` |
| `approve`, `reject` | Decides on a requirement. The command of an approval holds a code for the text in the view, and is refused once that text has changed. `approve` leaves open whether it is already built |
| `answer` | Answers one open question. There is one action for each, in the order of `questions`. It approves nothing |
| `request_change` | Sends the requirement back to be rewritten. `change` is what the person wants, in their own words. An earlier approval no longer holds, so tell them that they will be asked again |
| `revise_requested` | Has an agent rewrite every requirement in `revising`. It takes as long as the agent does. Then the person decides again |
| `revise` | Records a revised requirement. `payload_file` is the complete Intent IR |
| `review_mapping` | Shows the code that may already do it. It gives `candidate` and `digest` |
| `approve_mapping` | Records that this code does it |
| `decide_missing` | Records that the code doesn't do it, so that it is built |
| `build` | Runs the next authorized task, which may be another requirement's. It takes as long as the agent does |
| `compare` | Reads the code again, so that it can be compared |
| `confirm_built` | Runs the tests in `built` and, if every one passes, records them as evidence and the code as what implements the requirement, in the person's name. The requirement then becomes `to_accept`. If a test fails, nothing is recorded, the command fails and its output names the test. It is there only when `missing` is empty. It takes as long as the tests do |
| `accept`, `send_back` | Decides on finished work. `check` is the id of a check that fails |
| `report_problem` | Reopens a requirement that works. `check` is the id of the check that the problem breaks |
| `unblock` | Lifts one hold |
| `build_again` | Puts a build that a person does not take back up next. The agent is told what its last report did not name |
| `request_fix`, `leave` | Answers a finding. `request_fix` drafts a requirement from the person's words, which they still approve. `leave` records why the defect stays |

Only a person's own answer may fill `person` and `reason`.

## Changes to the contract

A new field, state or action keeps the version. Removing or renaming one, or changing
what it means, raises it. A user interface ignores a field it doesn't know, and shows an
unknown state as `on_hold`.

## Not in version 1

- Several projects: run it once in each.
- Writing: use the commands in `actions`.
