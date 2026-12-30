# Usage evidence

The framework can record how it is used in a project, so that its maintainers
have evidence of use. It follows the organization's
[usage evidence contract](https://github.com/aegolius-labs/.github/blob/main/docs/usage-evidence.md),
which every Aegolius Labs kit shares. One opt-in covers all of them.

**It is off unless a person turns it on, project by project.** Without that, no
file is written.

```bash
aio-sdlc usage enable
```

This creates `.aegolius-usage/` and adds it to `.gitignore`. From then on, each
`aio-sdlc` and `dag-tool` command and each MCP tool call adds one line to
`.aegolius-usage/events.jsonl`:

- the name of the command, and `ok`, `refused` or `error`
- the kind of error, such as `FileNotFoundError`, and never its message
- the framework's version, the time and a random id for the run
- the host, and whether a person or an agent ran it, only where that was stated

Nothing from the project is recorded: no paths, arguments, names, text or code. The
`usage` commands themselves aren't recorded. The framework makes no network call to
record anything.

| Variable | Meaning |
| --- | --- |
| `AEGOLIUS_USAGE_HOST` | `claude-code`, `codex` or `antigravity`. Claude Code is recognized without it |
| `AEGOLIUS_USAGE_INITIATED_BY` | `person` or `agent` |
| `AEGOLIUS_USAGE_RUN_ID` | `r-` and 12 hex digits. Groups the commands of one workflow |

## The other commands

| Command | What it does |
| --- | --- |
| `aio-sdlc usage feedback --verdict helped --source person` | Notes whether the framework helped. `--source agent-judgment` marks a model's opinion, which a report never shows as a person's. `--friction` adds a short phrase, and one that looks like a path, URL, email address or secret is refused |
| `aio-sdlc usage report` | Summarizes the record. Counts under 5 are withheld. `--share` prints Markdown to post yourself, and `--root` covers several projects |
| `aio-sdlc usage publish` | Posts the summary with your `gh` sign-in, to the repository that the project's owner wrote into `publish` in `.aegolius-usage/config.json`. It refuses without that |
| `aio-sdlc usage disable` | Stops recording and keeps the record |
| `aio-sdlc usage purge` | Deletes the record |

Usage is evidence about the framework, never intent. It creates no requirement, work
item or issue on its own.
