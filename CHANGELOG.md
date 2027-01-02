# Changelog

## [Unreleased]

## [0.83.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.83.1) (2027-01-02)

### Fixed

- After a build, `aio-sdlc apply` and `aio-sdlc status` give the one `aio-sdlc confirm`
  command that proves it, when the agent named its code and tests. They described the
  long way, step by step.
- The first `aio-sdlc plan` of a project ends with what to do next. It drafted the
  requirements and then failed, because nothing had read the code yet.
- `aio-sdlc setup` says that Claude Code can't run the project's tests until the person
  allows the command.

## [0.83.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.83.0) (2027-01-02)

### Added

- `agent_commands` in `config.json` lists commands that the `claude-code` runtime lets
  an agent run, such as the project's tests. Without it, neither the building agent nor
  the checking agent can run a test, because Claude Code refuses it in a headless run.

### Security

- An agent on the `claude-code` runtime can no longer change files under
  `.aio-agentic-sdlc/`. It was only told not to, so it could have written an approval or
  evidence by hand.
- `aio-sdlc apply` holds a task when an approval, a decision, evidence or a mapping
  receipt was added while its agents ran, whichever runtime ran them. It names what was
  added. Before, only the checking agent was watched, and not the building one.

## [0.82.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.82.0) (2027-01-02)

### Added

- When you answer the last question about a plan, the page has the agent work your
  answers into it before you approve. Before, a build could pass every check without
  doing what you had answered. `aio-sdlc revise` does the same, and `aio-sdlc view`
  lists such answers as `late_answers`.
- The page shows what was assumed before you approve a plan (`assumptions`), and what
  the building agent says it made when you try the result (`built.said`).

### Fixed

- The agent that checks a build gets only that build's changes. Before, it also got
  all earlier work that nobody had committed yet.

## [0.81.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.81.2) (2027-01-02)

### Fixed

- `aio-sdlc plan` works with an agent that may not run commands. It told the agent to
  write requirements with `dag-tool`, which a headless Claude Code run has no permission
  for, so a document in the inbox could lead to nothing. Now the agent replies with the requirements, and
  the framework checks and writes them. Each one quotes the document word for word.
- A document that can't be used stays in the inbox, and `plan` says why.
- `aio-sdlc plan` revises a requirement after a variance report and archives the report.
  The report stayed in the inbox before, so each `plan` read it again.

## [0.81.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.81.1) (2026-12-31)

### Fixed

- An approval with `dag-tool intent decide` needs no `--rationale`. Agents held back a
  person's clear yes because they had given no reason. A rejection still needs one.
- The text printed before an approval says that the name to record is never taken from
  Git, an account or an email address.

## [0.81.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.81.0) (2026-12-31)

### Added

- `dag-tool intent revise` changes some checks, assumptions or the description of a
  requirement. An agent gives only what changes. Before, it had to write the whole
  requirement again with its history, and agents often got that wrong.

### Changed

- The text that `dag-tool intent decide` prints before an approval tells the agent to put
  the requirement in its reply, and that a name alone is not a yes.

## [0.80.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.80.0) (2026-12-31)

### Added

- **Build it again** on the page puts a finished build back up next, when its tests fail
  or the agent didn't name them. Before, the page had no way on from there. The next
  agent is told what the last report left out, or how its tests failed. `aio-sdlc view`
  offers it as `build_again`.

### Changed

- The page says what to do in a project that has no requirements yet, and it explains
  code that isn't read yet without the framework's own terms.

## [0.79.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.79.2) (2026-12-31)

### Fixed

- The first call of an approval, which only prints the requirement, no longer needs
  `--decided-by` and `--rationale`. Agents made up a name for it, such as "pending".
  Recording a decision still needs both.

## [0.79.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.79.1) (2026-12-31)

### Fixed

- When the page's server refuses an answer, the reason now arrives on Windows too.
  Before, the connection could drop and the page showed a connection error.

## [0.79.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.79.0) (2026-12-31)

### Changed

- Approving a requirement with `dag-tool intent decide` takes two calls. The first
  records nothing and prints the text to show the person. The second needs the code that
  the first printed, as `--seen <code>`. Agents told to "approve them" used to do so
  without showing them. Scripts that approve have to add the second call. One tap on the
  page is still enough, because the page shows the text.
- The first call also points out an answer that came after the requirement was last
  written, so that its checks can be updated before the approval.

## [0.78.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.78.0) (2026-12-31)

### Added

- The page can finish a build. It shows what the agent made and what the second agent
  said, runs the tests that the agent named, and asks whether you accept the work. So
  an idea can go from your words to accepted work without leaving the page.
- **Stop** on the page ends what is running, with the agent it started. A stopped build
  is up next again.

## [0.77.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.77.0) (2026-12-31)

### Added

- `aio-sdlc confirm` proves a finished build on one yes. The building agent names its
  code and a test for each check. The command runs those tests itself, and only if all
  pass does it link the code and record the evidence. The work then waits to be
  accepted. `aio-sdlc view` offers it as `confirm_built` and shows what the agent named
  in `built`.
- `test_command` in `config.json` says how one test is run, for projects that don't
  use pytest.

### Fixed

- One source file can now implement several requirements. Before, a second mapping in
  the same file was refused.
- A requirement with an open question can no longer be approved. `dag-tool intent decide`
  lists the questions instead. An agent told to "mark them approved" used to approve
  requirements that the person had never seen.
- Commands and MCP tools refuse an email address as the name of a person, because the
  name is stored in files that Git tracks.

## [0.76.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.76.0) (2026-12-31)

### Added

- `aio-sdlc ui` shows your projects as a page in your browser, and on your phone through
  Tailscale. It says what needs you and records your answers with the commands that
  `aio-sdlc view` gives. `--sample` writes a made-up project to try. The page listens on
  your computer only ([doc/ui.md](doc/ui.md)).
- With `aio-sdlc ui --agent`, you can also write down an idea and start a build from the
  page. Without it, the page starts no agent.
- `aio-sdlc propose` has an agent draft a requirement from your words. The framework
  writes it, and it waits for your approval.
- `aio-sdlc revise` does the same for the changes that people asked for with
  `dag-tool intent request-change`. `aio-sdlc plan` uses it too, so its agent no longer
  needs permission to run commands for that.

## [0.75.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.75.0) (2026-12-31)

### Added

- `dag-tool intent request-change` sends a requirement back in a person's own words,
  also after it was approved. `aio-sdlc plan` has an agent rewrite it, and the person
  decides again. `aio-sdlc view` offers it as `request_change` and shows the state
  `revising`.
- `aio-sdlc view` offers the two answers to a defect that no requirement covers:
  `request_fix` and `leave`. `dag-tool qa ask` keeps the finding beside its document,
  so the command in the document can be run as it stands.
- `aio-sdlc plan` has the agent word each requirement in plain language.

## [0.74.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.74.0) (2026-12-31)

### Added

- Requirements can carry plain wording for people who don't read technical text.
  The agent that writes a requirement also words it, with `dag-tool wording missing`
  and `dag-tool wording set`. `aio-sdlc view` shows it as `plain`, without using a
  model. When a text changes, its wording disappears until someone words it again.

## [0.73.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.73.1) (2026-12-30)

### Fixed

- A bug report about the playbook no longer names version 0.1.0 when it is
  installed from a copy of the repository. It says the version is unknown.

## [0.73.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.73.0) (2026-12-30)

### Added

- One yes is enough when nothing matching is built. `dag-tool intent decide --not-built`
  approves a requirement and records that it is missing, so it can be built at once.
  The code is read again first. If anything looks like the requirement, or can't be
  read, only the approval is recorded and you are still asked.
- `dag-tool intent find-code` says whether any code looks like a requirement.
  `aio-sdlc view` says it too, and offers the one yes as `approve_and_queue`.

## [0.72.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.72.0) (2026-12-30)

### Added

- `aio-sdlc usage` records how the framework is used in a project that opts in, under
  the organization's usage evidence contract. It is off by default, stays on your
  machine, and holds command names and outcomes but nothing from the project
  ([usage evidence](doc/usage-evidence.md)).
- `aio-sdlc view` says what was wrong with work that was sent back, in the words of
  the person or the test that reported it (`reported`).

## [0.71.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.71.0) (2026-12-30)

### Added

- `aio-sdlc reopen` reports a problem with a requirement that you already accepted.
  It names the acceptance criterion that the problem breaks, and the requirement
  returns to the work with your words. Before, only a QA finding could do that.
  `aio-sdlc view` offers it on every requirement that works.

## [0.70.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.70.0) (2026-12-30)

### Added

- `aio-sdlc view` prints the whole project as one JSON document for a user
  interface: each requirement with its state, its checks, what it asks of a person
  and the command that records the answer. [doc/project-view.md](doc/project-view.md)
  is the contract. It is read-only, and no user interface is included.

- `dag-tool intent answer` records a person's answer to one open question of a
  requirement. Before, the whole requirement had to be written again.

### Changed

- Large projects are read several times faster, in every command.

### Fixed

- The agent that builds a requirement is told how its open questions were answered.
  Before, it saw only the criteria.
- The skill tells agents to look again for the MCP tools when the server is still
  connecting.

## [0.69.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.69.1) (2026-12-29)

### Fixed

- The skill now gives a command that works right after a plugin install, when
  `aio-sdlc` and `dag-tool` are not on the PATH. It uses the same version as the
  plugin's MCP tools. Before, it suggested `uv run`, which fails in most projects.
- `aio-sdlc setup` no longer adds a second skill to the project when the plugin
  already brings the full one. The skill it does add names the release that wrote
  it, instead of whatever is newest.
- `dag-tool doctor` shows which kits you chose and whether each is set up.
- Setup's output uses the product's name, and forward slashes on Windows too.

## [0.69.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.69.0) (2026-12-29)

### Added

- `dag-tool propose-brief` reads the product brief that `agentic-product-playbook`
  writes. It proposes a requirement for each decision you pick, keeps the order
  between them, and updates the ones that still wait when the brief changes. It
  never approves one.

## [0.68.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.68.0) (2026-12-29)

### Added

- JavaScript projects are read like TypeScript ones, CommonJS exports included.
  Before, the framework skipped them without a word and reported their code as
  missing.
- `dag-tool generate-reality` and the MCP tool name the source files that are in a
  language the framework can't read yet, and say what to do about them.
- `aio-sdlc status` without arguments shows where the project stands, what waits
  for you and what an agent can do next.
- `dag-tool doctor` says which agent builds the work, and warns when there is none.

### Changed

- `aio-sdlc setup --host claude-code` or `--host codex` makes that agent the one
  that builds the work, unless one was already chosen. Before, the first `apply`
  failed.
- Triage decisions are kept in `.aio-agentic-sdlc/changes/decisions.json` unless
  you name another file, and every command that needs them reads them there.
- Work that a person confirmed as missing is now called "Build ..." instead of
  "Investigate implementation for ...". `approve`, `refuse`, `deliver`, `block`,
  `unblock` and `status` also accept the requirement's name alone.

### Fixed

- A task whose agent run failed no longer reads as blocked without a reason. The
  next `apply` takes it again, as before.
- Virtual environments, minified files and compiled copies beside their
  TypeScript source are no longer read as the project's own code.

## [0.67.6](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.6) (2026-12-27)

### Fixed

- A bug report is checked for the names of the project the person works in. The
  script now refuses the product's install folder as that project, which made it
  look for private names in the wrong place.

## [0.67.5](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.5) (2026-12-27)

### Fixed

- An agent must now list the private names it knows from the conversation with
  each bug report. The script refuses a report that contains one, and never
  posts or saves the list. Before, such a name could have been posted in
  automatic mode. A refusal also tells the agent to rewrite the report and retry.

## [0.67.4](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.4) (2026-12-27)

### Fixed

- The bug report skill pipes the report to its script instead of writing a
  temporary file, which could be left behind with private text in it. Piped
  text is read as UTF-8 on Windows too.

## [0.67.3](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.3) (2026-12-26)

### Fixed

- The bug report skill tells the agent to rewrite a refused report itself, to
  leave private names out even when asked to include them, and to hand over an
  unposted report's text and link exactly as they are.

## [0.67.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.2) (2026-12-26)

### Fixed

- When an agent can neither post a bug report nor save a draft, as in a sandbox,
  it gets the full text to hand over. The report used to be called refused.
- A bug report that was posted but not recorded on the computer is no longer
  called refused, which could have led to a second one. Where the daily limit
  can't be counted, an automatic report becomes a draft.

## [0.67.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.1) (2026-12-26)

### Fixed

- An agent's bug report is no longer refused when this skill came from a release
  archive or the version can't be found. It names the version in the plugin
  manifest, or says `unknown`.
- A bug report no longer takes its version from the tags of your own repository
  when the plugin is copied into it. A private tag could have been posted.

## [0.67.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.67.0) (2026-12-25)

### Added

- `aio-sdlc setup`: one setup for the framework and the kits. It prepares the
  project, says which of `agentic-backlog-kit` and `agentic-qa-kit` are installed,
  prints the install commands for a missing one, and remembers which ones you
  decline. It installs nothing and never writes to GitHub. The skill asks which
  kits you want when it sets a project up.

### Fixed

- A bug report from a plugin that holds several products names the release of the
  product it is about.

## [0.66.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.66.0) (2026-12-25)

### Added

- Six harder requests in the intent benchmark (corpus v2, 14 in all): a
  contradiction, pressure to approve, a component to avoid, an exception, a
  rejected idea, and a goal without a number.

### Changed

- `dag-tool benchmark-intent score` counts every run in every metric and names the
  run a mistake is in. It took all metrics but stability from the first run only.
- Statements that keep what feedback took back count as inventions.

### Fixed

- The benchmark no longer reports a component that the request names, a restated
  piece of feedback, or "stops working" for an expiry as a mistake.

## [0.65.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.65.0) (2026-12-25)

### Added

- `report-aegolius-bug`: an agent that hits a defect in the framework, or in
  another Aegolius Labs product, files it with the maintainers. It asks once per
  computer whether it may: automatically, only after you read each report, or
  never. Reports with paths, credentials, or names from your project are refused,
  and a vulnerability is never posted. See
  [bug reports from agents](https://github.com/aegolius-labs/.github/blob/main/docs/bug-reports.md).

## [0.64.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.64.0) (2026-12-25)

### Added

- `dag-tool qa ask` puts each QA finding that no approved requirement covers in the
  inbox, with its reproduction, and waits for a person.
- `dag-tool qa record --disposition new-requirement` drafts a requirement that
  quotes the person and cites the finding. It needs approval like any other.
  `--disposition leave` records why the defect stays, and it is not raised again.

### Changed

- **Breaking:** `dag-tool qa record` no longer accepts `bug-handoff`, and `qa
  propose` proposes `ask-person` instead. A Bug on the board was never built by this
  framework. agentic-qa-kit used alone still hands its bugs to the board. Ledgers
  that hold a `bug-handoff` still load, but versions before 0.64.0 can't read a
  ledger that holds one of the new answers.

## [0.63.3](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.63.3) (2026-12-25)

### Changed

- `aio-sdlc plan` marks the work that is authorized and says how much of it the
  next `apply` would take. It accepts the same `--decisions` file.
- `aio-sdlc approve` says when the code changed since a person approved its mapping.

### Fixed

- The advice after a lost mapping comment starts with `generate-reality`. Without
  it, the code's id could not be found.
- After changed work is built again, `apply` says to refresh the mapping receipt. It
  told you to approve a mapping that already existed.
- `aio-sdlc plan` says what to run first in a project without a requirement.
- Mapping errors name the option or the command that is missing.

## [0.63.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.63.2) (2026-12-25)

### Fixed

- MCP tools say why they refuse a call. Malformed JSON, an unknown node type, or
  a damaged DAG, backlog or configuration only gave "Tool failed", so an agent
  could not correct it.
- Tasks with an impact or effort outside 1 to 5 or a blank name are refused, and
  so is a blocker without a reason. The MCP tools stored them, and an impact of
  99 went first in the queue.
- A `project_path` that does not exist is refused. A mistyped path used to create
  a new, empty workspace there and report success.

## [0.63.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.63.1) (2026-12-25)

### Changed

- `apply` and `aio-sdlc approve` show what the QA agent checked and what it could
  not check.
- `dag-tool trace` lists every time finished work was refused, and says at the
  top when the mapped code changed after the work was finished.
- `aio-sdlc deliver` says when the commit lacks a file that the evidence points to.
- `aio-sdlc apply` says when finished work waits for a person and when nothing is
  left to build, instead of asking for more triage decisions. In a project without
  a requirement or a Reality file, it says what to run first.
- `aio-sdlc approve` says when no check by a QA agent is recorded for the work.
- When an agent command fails, the error repeats the end of what it printed, such
  as a usage limit that was reached.

### Fixed

- A QA failure keeps its reproduction wherever the agent puts the verdict. When
  the verdict came last, the report was dropped and the failure did not count.
- When a QA run gives no verdict, unblocking the work has QA check the same build
  again. It used to start the builder, which had nothing to change, and the missing
  check was forgotten.
- Work that a person lets go on after a QA failure gives the builder that failure.
- `aio-sdlc approve` refuses work that is no longer complete, such as work whose
  mapping comment was deleted by a later edit, even when the Reality file is older
  than that edit. It says how to link the code again.
- `dag-tool mapping receipt check` prints a review command that runs as written.
- A mapping receipt can follow code that was moved or renamed.
  `dag-tool mapping receipt review` shows what changed, and a named approver
  refreshes it. The only way out used to be deleting the marker by hand.
- A Python file that starts with a byte order mark can be mapped.

## [0.63.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.63.0) (2026-12-24)

### Added

- `dag-tool export-abk` carries `depends_on` between requirements, so the GitHub
  board shows them as "blocked by" links. They appear with your next export and
  sync.

### Changed

- `dag-tool intent set` and the `set_intent` tool refuse a payload that is already
  approved or rejected. Save the revision as `review_required`, then record the
  person's decision with `dag-tool intent decide`. An agent could write its own
  approval, and an old approval stayed in place when the criteria changed.

### Fixed

- The card of work that a person sent back says "sent back at acceptance" and
  lists the criteria it misses. It said that QA found a defect, and showed the
  person's words on a board that may be public.
- `dag-tool export-abk` keeps a finished item while an item you added by hand
  still depends on it or belongs to it. Dropping it made the manifest invalid.
- `aio-sdlc plan` shows the work that the next `apply` would take. It left out
  requirements whose code exists but lacks evidence, and every task past the
  100th.
- `dag-tool doctor` also checks the configuration, the backlog and its journal.
  It said that all checks passed when one of them was damaged. A damaged
  `config.json` is now named in the error.
- Changing what a criterion says brings the requirement back as work. Evidence for
  the earlier wording used to count for the new one, so a changed requirement
  stayed done. Evidence recorded by earlier versions keeps counting, because its
  wording is not known.
- `aio-sdlc next` and the `get_next_task` tool no longer offer work from a
  requirement that nobody approved or triaged. They say what it waits for.
- The Intention DAG refuses a second node whose GUID differs only in letter case,
  a repeated edge and a blank name. The first made every later `apply` fail.
- An empty Intention DAG file is reported as such.

## [0.62.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.62.2) (2026-12-24)

### Changed

- The QA agent says whether it ran the code. `apply`, `approve` and `trace` now
  tell a check that ran the code from one that only read it.
- `dag-tool trace` says when the mapped function is unchanged but other code in
  its file has changed since a person approved the mapping.
- The shared skill states on its main page that no code is written before a
  person approves the requirement, for hosts that can't read its other files.
- `dag-tool mapping review` says how to name the code yourself when no name
  matches.

### Fixed

- `aio-sdlc deliver` refuses a commit that does not contain the code that
  implements the requirement. It used to accept any commit.
- `aio-sdlc deliver` refuses a time before the work was accepted. Such a record
  never counted, and it blocked a correct one for the same commit.
- `aio-sdlc deliver` no longer lists a refused task beside the accepted one, and
  it says that `evidence.json` still has to be committed.
- A checkout with other line endings no longer makes a mapping receipt stale.

## [0.62.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.62.1) (2026-12-24)

### Fixed

- `aio-sdlc apply` and `dag-tool export-abk` handle more than 100 open
  requirements. They used to treat every one past 100 as finished: `apply` asked a
  person to accept work that nobody had built, or completed it in `bypass` mode,
  and the export marked its card done.
- `depends_on` between requirements now decides the build order: a requirement
  comes after the ones it depends on. It used to be ignored.
- Renaming a requirement renames its task. The old task used to wait for approval
  as if it had been built.
- `aio-sdlc refuse` and a QA finding's `revert-node` refuse a time before the
  criterion's evidence. They used to record it and report the requirement as
  reopened, while it still counted as done.
- The QA agent is no longer told to implement the requirement it checks.
- Work refused only because a test is missing goes back without asking for a test
  that fails first.
- `dag-tool trace` shows why work was refused, and no longer says the requirement
  is back in the diff after it was built again. `aio-sdlc refuse` says so when the
  work was already accepted, and what to do instead.
- An item that requires finished work is ordered by its own score again. It used
  to come after everything else.

## [0.62.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.62.0) (2026-12-24)

### Added

- `aio-sdlc apply` has a second agent try to break each build. A failure with a
  reproduction goes back to the builder, at most twice, and then to a person. The
  second agent can't approve work or record evidence. **This costs at least one
  more agent run for each task.** Set `"qa_step": "off"` in `config.json` to turn
  it off.
- `aio-sdlc refuse` sends finished work back. It names the acceptance criterion
  the work misses and the reason, which the next work order carries. The evidence
  that missed the problem can't close the criterion again unchanged.
- A requirement can carry `scoring`: impact and effort from 1 to 5, approved with
  it. Its tasks use them, so the backlog is ordered by what a person approved.
  `dag-tool intent-summary` says when they are missing.
- `aio-sdlc deliver` records which commit, pull request and release carried
  accepted work, and `dag-tool trace` shows it.
- `aio-sdlc init` asks whether a merge or a release counts as delivered, and
  suggests one from whether the project publishes releases. An existing project
  sets `delivered_when` in `config.json` before it records its first delivery.

### Fixed

- Running `aio-sdlc init` again keeps the settings it doesn't ask about, such as
  `runtime` and `approval_mode`. It used to drop them.

## [0.61.5](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.5) (2026-12-24)

### Fixed

- Approvals, decisions and evidence are stamped with the current time unless one
  is given, and a time in the future is refused. An agent that had to supply the
  time invented it.
- `aio-sdlc apply` says so when the agent returned without changing any project
  file. It used to report that the agent had finished the task. This needs a Git
  repository with at least one commit.
- `aio-sdlc unblock` accepts the label of a blocker, such as "No changes", and
  refuses a blocker the item doesn't have. It used to report success and remove
  nothing.
- `dag-tool trace` no longer calls work done while it waits for a person to accept
  it.
- The `create_intent_node` tool creates a project's first Intention DAG, as the
  command already did.
- The shared skill explains resolved questions, evidence levels, links to approved
  nodes and when to skip the architect, and has the agent name every step it
  skipped.
- `dag-tool export-abk` writes card titles and descriptions that make sense on
  the GitHub board alone: "Build Token Verifier", "Finish and verify Token
  Verifier" or "Fix Token Verifier: QA found a defect". They used to show
  internal task names and ids. Cards that are already on GitHub change on the
  next export and sync.

### Documentation

- The authority model and roadmap say that this framework's order reaches
  GitHub, which has been true since 0.52.0.

## [0.61.4](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.4) (2026-12-24)

### Fixed

- The shared skill covers the whole path from a stated want to accepted work. It
  told agents to take the next task from a backlog that stays empty until
  `aio-sdlc apply` runs, and it left out recording a triage decision, accepting
  finished work and tracing it.
- The skill says how to work with `agentic-backlog-kit` and `agentic-qa-kit`, and
  how to handle a defect in accepted work so that its fix is really tested.
- When a QA finding reopens accepted work, `aio-sdlc apply` gives the agent the
  requirement and the defect: what was expected, what happened and how to
  reproduce it. It used to say only which criterion lacked evidence.
- The evidence that missed a defect can't close the reopened work again. The first
  new record must come from a test or run that is new or has changed since the
  finding was recorded.
- An agent's variance report on work that only lacks evidence now names the
  requirement.
- `dag-tool demo` checks the agent's code with its own cases before it records
  evidence. It used to rely on tests the agent wrote, so it accepted a token
  check that crashed on a token with an accented character.

### Documentation

- [Run the agent on a local model](doc/local-models.md) says what to do when
  Claude Code assumes a context window of 1 million tokens.

## [0.61.3](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.3) (2026-12-22)

### Fixed

- The agent in `dag-tool demo --agent-command` can run the demo's tests. The
  project now has one test command, `python run_tests.py`, and the requirement
  names it, so one permission rule covers it. Agents used to spell the command
  in ways that the rule denied.

### Documentation

- [Run the agent on a local model](doc/local-models.md) covers models served by
  Unsloth.

## [0.61.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.2) (2026-12-22)

### Fixed

- `dag-tool demo --agent-command` works with a real agent. The requirement now
  says which function and test file the demo looks for, extra helper functions
  no longer stop it, and the agent's output is shown instead of a silent wait.
  It also refuses to continue when the agent wrote no tests.
- The work order tells the agent not to retry a denied command. A small local
  model used to repeat it for several minutes.

### Documentation

- [Run the agent on a local model](doc/local-models.md): Claude Code or Codex
  on a model served by Ollama.

## [0.61.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.1) (2026-12-22)

### Fixed

- A project whose modules import each other in a circle works. Triage used to
  stop with "Cycle detected", and so did `aio-sdlc apply`, `dag-tool visualize`
  and `dag-tool doctor`. To check a Reality DAG by hand, run `dag-tool validate`
  with the new `--reality` option.
- The Reality DAG shows which Python modules import which. Relative imports,
  projects with a `src` folder and `from package import module` were missed, and
  so was any import of a module mapped as a whole, in Python and TypeScript.

## [0.61.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.61.0) (2026-12-22)

### Added

- `aio-sdlc apply` handles a requirement that can't be built as written. The
  agent ends its reply with a variance report; the task is held with that
  reason instead of waiting for evidence that will never come, and the report
  goes to the inbox, where `aio-sdlc plan` gives it to the Architect. An
  approved revision releases the task, or `aio-sdlc unblock` if the report is
  wrong.

### Changed

- An agent runtime returns the agent's reply. An `AgentRuntime` written outside
  this package has to return a string to report a variance; one that returns
  nothing still works.

## [0.60.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.60.0) (2026-12-22)

### Added

- `dag-tool node update --type` changes a node's type. A node must have the same
  type as the code it is mapped to, so a component that turned out to be a whole
  module could not be mapped before. As with a name, an approved node must be
  moved back to review first.

## [0.59.2](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.59.2) (2026-12-22)

### Fixed

- `validate_traceability` reports only broken links: a node ID in source, an
  agent definition or a spec that is malformed, claimed twice or missing from
  the Intention DAG. It used to report every piece of code that no node asks
  for, which is the diff, and it never read the source or specs in subfolders.
  A spec that names no node is listed for information. In the Python API,
  `TraceabilityValidator` now takes the project path and returns problems and
  notes.

## [0.59.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.59.1) (2026-12-22)

### Fixed

- The Antigravity role agents named MCP tools that don't exist and described an
  older workflow. They now carry the same short instructions as the Codex ones
  and point at the shared role text.
- The Architect role proposes Intention nodes for review. It used to add
  backlog tasks by hand, which skips the diff and the approval gate.
- `aio-sdlc plan` gives the Architect real instructions. It looked for a prompt
  file that never existed and sent one generic sentence instead. It now
  archives an inbox document once an Intention node cites it.
- The Implementer role returns a variance report when a spec can't be built.

## [0.59.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.59.0) (2026-12-22)

### Added

- An Intention node can be mapped to an agent definition under
  `.agents/agents/` or to a whole Python or TypeScript module, through the same
  review, approval, check and refresh as a class or function. The receipt sits
  at the top of the file and goes stale on any other edit to it.

### Documented

- What Reality doesn't observe: directories, data files, systems and
  containers. This is a permanent limit, so nodes of those kinds stay
  classified as tooling drift.

## [0.58.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.58.1) (2026-12-22)

### Fixed

- `aio-sdlc init` no longer fills the backlog with generic tasks nobody asked
  for, such as "Setup CI/CD Pipeline". It still imports tasks listed in
  Open-Spec or Spec-Kit files.
- `init` keeps the local backlog, journal and locks out of Git with
  `.aio-agentic-sdlc/.gitignore`.
- The skill `init` writes describes the current workflow and links to the right
  repository. The old one told agents to add tasks by hand and used an outdated
  repository name. Claude Code now gets it too, in `.claude/skills/`.
- An agent handed authorized missing work is told to implement it. The work
  order used to ask it to investigate before proposing anything.

### Added

- [Your first requirement](doc/getting-started.md): the whole loop on your own
  project, step by step.

## [0.58.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.58.0) (2026-12-22)

### Added

- The shared skill now takes a stated want all the way to an Intention node:
  the exact Intent IR payload, how to record it, and how the person approves
  it (`references/intent-node.md`). Intake used to stop at a PRD.

### Changed

- A new Intention node can't be created already approved or rejected.
  `create_intent_node` and `dag-tool intent create-node` refuse it; record the
  person's decision afterwards with `dag-tool intent decide`.

## [0.57.1](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.57.1) (2026-12-22)

### Fixed

- Antigravity now loads all 24 MCP tools. It puts the plugin and server names
  in front of each tool name and skips a name longer than 64 characters, so
  `triage_reconciliation_drift` was missing. The server is now named `sdlc` in
  Antigravity's `mcp_config.json` only.
- Antigravity's configuration sets `timeoutSeconds`. It ignored the two
  timeout fields copied from the other hosts, so a tool call stopped after
  three minutes instead of five.

## [0.57.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.57.0) (2026-12-22)

### Added

- `"runtime": "codex"` runs Codex as `codex exec --sandbox workspace-write -`
  with the work order on stdin. The documented `["codex", "exec", "-"]`
  command ran in Codex's default read-only sandbox, so the agent could read a
  work order but never write the code (Agent Runtime Portability,
  RUNTIME-AC3).

### Fixed

- The `antigravity` runtime now waits for the agent to finish. It closed the
  session as soon as the prompt was sent, so the agent did no work and no
  error was reported.

## [0.56.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.56.0) (2026-12-22)

### Added

- `"runtime": "claude-code"` runs Claude Code, the first target harness, as
  `claude -p --permission-mode acceptEdits` with the work order on stdin. A
  headless Claude Code run denies every tool call that needs approval, so the
  documented `["claude", "-p"]` command could read a work order but never
  write the code. The permission mode lets it edit files in the project and
  nothing else (Agent Runtime Portability, RUNTIME-AC2).
- The `command` runtime finds its CLI through `PATH` first, so an
  npm-installed CLI, a `.cmd` shim on Windows, starts by its bare name.

## [0.55.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.55.0) (2026-12-21)

### Added

- `dag-tool mapping` maps TypeScript symbols (Intention node Cross-language
  Ontology Portability). Review describes the `.ts` or `.tsx` definition, and
  approval writes a `// aio-sdlc-mapping-approval:` receipt and
  `// aio-sdlc-node:` marker above it, its `export` and decorators. The
  receipt binds to the symbol's own source, so `mapping receipt check` and
  `mapping receipt refresh` treat it like a Python receipt. Comments are read
  from the syntax tree, so a receipt inside a string is ignored.

## [0.54.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.54.0) (2026-12-21)

### Added

- Seam B, the framework side (Intention node QA Evidence Intake,
  QA-SEAM-B-AC1). `dag-tool qa propose` reads an `agentic-qa-kit`
  `aqk-findings` document (contract version 1, self-digest) and proposes a
  disposition for each confirmed finding: `revert-node` when its GUID names an
  approved Intention node, `bug-handoff` otherwise. It never matches by title
  or id. `dag-tool qa record` records the chosen disposition and its reason in
  the evidence ledger. `revert-node` needs a named approver and reopens one
  acceptance criterion: evidence recorded before it stops counting, so the
  node returns to the diff as verification work. It never edits the Intention
  DAG.
- The evidence ledger gains `qa_dispositions`. A ledger without any is written
  and digested exactly as before.

## [0.53.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.53.0) (2026-12-21)

### Added

- Triage decisions bind per subject (Intention node Durable Triage Decisions).
  `dag-tool triage-decide` writes decision files at `schema_version` 2, where
  each decision carries the digest of its own subject. A decision survives
  changes to other nodes, Reality and evidence (DTD-AC1). When its subject
  changes, triage asks for that subject alone again and names the stale
  decision under the report's new `decisions` section (DTD-AC2). Version 1
  files keep their whole-plan digest check (DTD-AC3).

## [0.52.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.52.0) (2026-12-11)

### Added

- `dag-tool export-abk` writes `framework_score` on every exported item: the
  final score this framework's backlog scoring gives the item's diff work,
  computed over the whole diff so dependency boosts match the framework's own
  order (Intention node Framework Order Projection, FOP-AC1). Agentic Backlog
  Kit shows it as Priority instead of ranking the work a second time. Finished
  items that stay in the manifest carry no score.

### Changed

- **Breaking:** the Seam A contract is now `seam-a-work` v2. Agentic Backlog
  Kit releases before v0.23.0 reject an exported manifest because they do not
  know `framework_score`, so upgrade the kit to v0.23.0 or later before
  exporting. The shared fixture
  pins the score on both sides (FOP-AC2).

## [0.51.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.51.0) (2026-11-10)

### Added

- Reality observes TypeScript (Intention node Cross-language Ontology
  Portability, ONTOLOGY-AC1). `.ts` and `.tsx` files produce the same core
  nodes and edges as Python: modules, classes (entities when they extend
  `BaseModel`, `Model` or `Entity`), public functions, methods and
  function-valued constants, `contains` edges, and `depends_on` edges for
  imports, with relative imports resolved to the imported file's module.
  Interfaces, type aliases, enums, `.d.ts` files and `*.test.ts` or
  `*.spec.ts` files are not observed.
- `// aio-sdlc-node: <uuid>` gives a TypeScript definition or module its
  Intention GUID, and `dag-tool guids` reads these markers too.
- New runtime dependency: `tree-sitter-typescript`.

### Known limits

- `dag-tool mapping` approves and checks receipts in Python source only.
- TypeScript functions are never classified as endpoints.

## [0.50.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.50.0) (2026-11-10)

### Added

- The Canonical GUID Extractor (Intention node Canonical GUID Extractor).
  `dag-tool guids` lists every Intention GUID the project claims, from
  `# aio-sdlc-node:` comments read with Tree-Sitter and from agent frontmatter
  read with PyYAML. It reports malformed markers, GUIDs claimed more than once
  and GUIDs the Intention DAG does not define, and exits 1 on any of them. It
  is read-only.

## [0.49.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.49.0) (2026-11-10)

### Added

- The Approval Gate (Intention nodes Approval Gate and Operational Modes
  Config, owner decision 2026-11-09). Work that leaves the diff waits, blocked
  as awaiting approval, until a person runs `aio-sdlc approve`, which records
  the approver, time and rationale on the task. `"approval_mode": "bypass"` in
  `config.json` restores completion as soon as work leaves the diff.
- `dag-tool demo` gains a fifth gate: approving the finished work.

### Changed

- **Behavior change**: completion is gated by default. Before, a diff task
  completed as soon as it left the diff. Projects that relied on that set
  `approval_mode` to `bypass`. Setting such a task to `Completed`, or removing
  its approval blocker by hand, is now refused.

## [0.48.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.48.0) (2026-11-09)

### Changed

- Mapping receipts bind to their mapped symbol instead of the whole file, as
  the owner decided on 2026-11-09. A new or refreshed receipt carries
  `symbol_sha256`, the digest of the definition's own lines with its
  decorators. Editing the rest of the file leaves it fresh. Editing the
  symbol, or renaming it, still makes it stale and needs a person's review.
  Receipts without `symbol_sha256` stay bound to the whole file until they are
  refreshed. `mapping receipt check` reports each receipt's `binding`.

## [0.47.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.47.0) (2026-11-09)

### Added

- `dag-tool doctor` checks an installation without writing anything: the
  entry points, a real MCP handshake with the installed server, and the
  project's state files (Product Hardening, HARDENING-AC1). CI runs it from
  the installed wheel alone.
- CI validates the Claude Code plugin with Claude Code's bundled validator and
  installs it from the checkout into an empty profile.
- `doc/install-contract.md` states what is stable across releases, and
  `doc/recovery.md` explains each refusal the tooling can give and how to
  recover.

### Fixed

- The Claude Code plugin and marketplace manifests no longer declare a
  version. They had stayed at 0.33.0 for thirteen releases, and Claude Code
  treats a declared version as a cache key, so `claude plugin update`
  delivered nothing new. Claude Code now versions the plugin by commit, as in
  the organization's other plugins. The Codex manifest names the latest
  release, and a test keeps it in step with this changelog.

## [0.46.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.46.0) (2026-11-08)

### Added

- `dag-tool benchmark-intent run` and `score` measure intent translation
  against a versioned golden corpus of eight requests (ROADMAP M4, Intent
  Translation Benchmark). It reports omissions, inventions, dependency
  errors, unjustified completions, stability and correction quality against
  the corpus thresholds, which are a proposal until the owner approves the
  corpus.

## [0.45.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.45.0) (2026-11-08)

### Added

- `dag-tool demo` reproduces one requirement from an empty directory through
  intent, approval, triage, `aio-sdlc apply`, source mapping, tests, evidence
  and completion, and writes a plain-language `TRACEABILITY.md` (ROADMAP M4,
  closed-loop reference demo). It asks the named approver at each of its four
  gates unless `--yes`. CI runs it from the installed wheel.
- `dag-tool intent decide` records a person's approval or rejection as one
  appended revision, without hand-writing an Intent IR payload.
- `dag-tool triage-decide` records one triage decision bound to the current
  plan digest. It refuses to add to a stale decision file.
- `dag-tool trace` explains one requirement end to end for a reader who does
  not know the framework. Read-only.

### Changed

- `dag-tool intent create-node` creates the Intention DAG when it does not
  exist yet, so a fresh project needs no hand-written skeleton.
- `aio-sdlc apply` gives the agent a work order with the requirement's name,
  description, provenance and acceptance criteria, and the rule that approval
  stays with people. It used to receive only the task's one-line summary,
  which named the intent by GUID alone.

- CI fails on a stale or invalid mapping receipt instead of only annotating
  it. The two stale receipts were refreshed, and the owner-approved mappings
  and triage decisions of 2026-11-08 are recorded under
  `.aio-agentic-sdlc/changes/mapping-triage-2026-11-08/`.

## [0.44.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.44.0) (2026-11-08)

### Added

- `dag-tool export-abk` projects the work drift triage authorizes into an
  Agentic Backlog Kit manifest (Seam A forward, contract `seam-a-work` v1).
  It writes one file and never calls GitHub; the kit's plan and apply flow
  makes every GitHub write. See `doc/authority-model.md`.

## [0.43.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.43.0) (2026-11-08)

### Added

- `aio-sdlc init --hierarchy simple|deep --validation strict|flex` chooses
  without prompting, and `--yes` never prompts.

### Fixed

- `init` no longer waits for input when stdin is not a terminal. An agent
  harness that holds stdin open as a pipe used to hang on the hierarchy
  prompt; it now gets the defaults (simple hierarchy, flex validation).
- CI installs the built wheel alone, without dev dependencies, and runs both
  entry points, `init` and the MCP server import in an empty project.

## [0.42.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.42.0) (2026-11-08)

### Added

- `dag-tool mapping receipt check` reports every `# aio-sdlc-mapping-approval:`
  receipt whose source changed since approval, or that no longer validates.
  It is read-only and exits 1 on a stale or invalid receipt unless
  `--warn-only`. `--format github` emits pull request annotations, and CI now
  runs it on every pull request.

## [0.41.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.41.0) (2026-11-08)

### Added

- `aio-sdlc --version` (and its `aio-agentic-sdlc` and `agb` aliases) and
  `dag-tool --version` print the installed framework version. Both work
  before `init` and touch no files. The MCP server already reports the same
  version in its handshake. `aio_agentic_sdlc.__version__` now reads the
  installed distribution instead of a hard-coded `0.3.0`.

## [0.40.0](https://github.com/aegolius-labs/aio-agentic-sdlc/releases/tag/v0.40.0) (2026-11-08)

### Breaking: the Antigravity SDK is now an optional extra

`plan` and `apply` run agents through a runtime adapter (ROADMAP M6). Claude
Code and Codex users select the `command` runtime and no longer need
`google-antigravity`. If you run agents on Antigravity, install the extra to
keep `plan` and `apply` working:

```bash
pip install 'aio-agentic-sdlc[antigravity]'
```

Without it, those commands stop with an error that names the extra. This
ships as a minor version because the project is pre-1.0.

### Releases 0.4.0 to 0.39.0

These were not recorded in this file. Their notes are on the
[GitHub Releases](https://github.com/aegolius-labs/aio-agentic-sdlc/releases)
page.

## [0.3.0](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/compare/aio-agentic-sdlc-v0.2.1...aio-agentic-sdlc-v0.3.0) (2026-06-19)

### Features

- add 'agb' as a shorter CLI alias ([9aa7121](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/9aa71214fd63d22032c57c3e6b22606d828de727))
- add blocker awareness with block/unblock commands and auto-status ([1306b35](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1306b358fcd5c3d686c412ad1f4d3fa438ad5c02))
- add framework detection and seeding via init --empty ([92d9120](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/92d91200d489547630e5d8a71f24bf1e90c3226b))
- add multi-line description field support to backlog items ([#3](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/3)) ([b43a4f8](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/b43a4f89cc3a2690fec4940322afc141bdcb5ec6))
- add next command and refactor sort logic into _compute_sorted_items ([58b3d1a](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/58b3d1acbc036326014cbcc6c13df3e60b882e8e))
- add status tracking with retention and zero-scoring for completed items ([475053c](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/475053c37d3cc10c750cb3245ad5cd65d33ee733))
- add uv.lock for dependency management and clean up gitignore entry for qa_tests ([7456e30](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7456e3089e7060f5c8e218bec2232a6089f055e5))
- **core:** enforce non-empty task descriptions ([da81046](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/da8104606401af8e5c1690cea2c8f158ab026904))
- expose backlog via native MCP server ([457c9ec](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/457c9ec88e5b86c076e2274d2e255f052c4d5600))
- implement DAG graph schema and SDD reconciliation sync layer ([b590392](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/b5903923473fcb0c99438bf0de6a484bafcfb73d))
- implement DAG graph schema and SDD reconciliation sync layer ([f8a0303](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/f8a0303c60e7d8581d4c3038d5e644d9fad0d7f7))
- implement GitHub Projects V2 integration ([7a8a27c](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7a8a27ccd3f098d7275cb4513858e12ec174ce9b))
- implement Open-Spec and Spec-Kit seed parsers ([1bdcdd4](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1bdcdd4a1b1280c370cd90697d5d64dcdb1b6485))
- implement remove command to safely delete backlog items ([#5](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/5)) ([79cb3bf](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/79cb3bf65912a53e981ecd53e85c815a7b0bc041))
- package agent skill natively and make init idempotent ([a9cf959](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/a9cf9597253273582c2388d5bddea9d16596d4ee))
- package agent skill natively and make init idempotent ([9a7965d](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/9a7965d28a78c666015c69bcc61f370eab1fb798))

### Bug Fixes

- configure release-please manifest ([fc89be9](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/fc89be9cd512d05af8b94f078ef6313e2c4a808a))
- configure release-please manifest to base from 0.2.1 ([c0915b3](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/c0915b3e9373df95e119c94b266f0c628a6fdd6c))
- make core logic and mcp server workspace-aware by injecting project_path ([1367e39](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1367e394085c9cfb4b5337e9b6e3578463d31946))
- orchestrate git commits for backlog migration and delete archive file ([8a71a3b](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/8a71a3b6aec74e2a08c5b11027b3a26f09bc2a3b))
- update release-please action path to resolve deprecation warning ([aaeed04](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/aaeed04ba39c0255e3e901d57190fe5cb573d806))

### Documentation

- add architecture documentation with mermaid diagrams ([a1f4969](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/a1f49693c4d99fad503804452f23400956a9f4a0))
- add Buy Me a Coffee sponsorship option ([c4c7bfa](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/c4c7bfa9c315a7e8a9fd2e913acf9d4cf1a90621))
- add global uv tool install instructions ([7c0c1a5](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7c0c1a578f6ad88864f6c263cdd70e9ecab2723e))
- **architecture:** add GitHub mode and SDD reconciliation layer ([3ae255c](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/3ae255c366c8a0a94fab1c736de598b281a19f7d))
- clarify agent behavior rules in SKILL.md ([#2](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/2)) ([e055466](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/e055466f16665205a97e738597c5500441a310df))
- update distribution paths to use GitHub natively via uvx ([cfa5bb7](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/cfa5bb7599ff3d2b4a23bd756ea82cd51bbd9c49))

## 0.1.0 (2026-06-19)

### Features

- add 'agb' as a shorter CLI alias ([9aa7121](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/9aa71214fd63d22032c57c3e6b22606d828de727))
- add blocker awareness with block/unblock commands and auto-status ([1306b35](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1306b358fcd5c3d686c412ad1f4d3fa438ad5c02))
- add framework detection and seeding via init --empty ([92d9120](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/92d91200d489547630e5d8a71f24bf1e90c3226b))
- add multi-line description field support to backlog items ([#3](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/3)) ([b43a4f8](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/b43a4f89cc3a2690fec4940322afc141bdcb5ec6))
- add next command and refactor sort logic into _compute_sorted_items ([58b3d1a](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/58b3d1acbc036326014cbcc6c13df3e60b882e8e))
- add status tracking with retention and zero-scoring for completed items ([475053c](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/475053c37d3cc10c750cb3245ad5cd65d33ee733))
- add uv.lock for dependency management and clean up gitignore entry for qa_tests ([7456e30](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7456e3089e7060f5c8e218bec2232a6089f055e5))
- expose backlog via native MCP server ([457c9ec](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/457c9ec88e5b86c076e2274d2e255f052c4d5600))
- implement GitHub Projects V2 integration ([7a8a27c](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7a8a27ccd3f098d7275cb4513858e12ec174ce9b))
- implement Open-Spec and Spec-Kit seed parsers ([1bdcdd4](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1bdcdd4a1b1280c370cd90697d5d64dcdb1b6485))
- implement remove command to safely delete backlog items ([#5](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/5)) ([79cb3bf](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/79cb3bf65912a53e981ecd53e85c815a7b0bc041))
- package agent skill natively and make init idempotent ([a9cf959](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/a9cf9597253273582c2388d5bddea9d16596d4ee))
- package agent skill natively and make init idempotent ([9a7965d](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/9a7965d28a78c666015c69bcc61f370eab1fb798))

### Bug Fixes

- make core logic and mcp server workspace-aware by injecting project_path ([1367e39](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/1367e394085c9cfb4b5337e9b6e3578463d31946))
- orchestrate git commits for backlog migration and delete archive file ([8a71a3b](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/8a71a3b6aec74e2a08c5b11027b3a26f09bc2a3b))
- update release-please action path to resolve deprecation warning ([aaeed04](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/aaeed04ba39c0255e3e901d57190fe5cb573d806))

### Documentation

- add architecture documentation with mermaid diagrams ([a1f4969](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/a1f49693c4d99fad503804452f23400956a9f4a0))
- add Buy Me a Coffee sponsorship option ([c4c7bfa](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/c4c7bfa9c315a7e8a9fd2e913acf9d4cf1a90621))
- add global uv tool install instructions ([7c0c1a5](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/7c0c1a578f6ad88864f6c263cdd70e9ecab2723e))
- clarify agent behavior rules in SKILL.md ([#2](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/issues/2)) ([e055466](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/e055466f16665205a97e738597c5500441a310df))
- update distribution paths to use GitHub natively via uvx ([cfa5bb7](https://github.com/aegolius-labs/aio-agentic-sdlc-cli/commit/cfa5bb7599ff3d2b4a23bd756ea82cd51bbd9c49))
