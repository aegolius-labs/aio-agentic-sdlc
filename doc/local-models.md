# Run the agent on a local model

`aio-sdlc apply` can hand the work to a model on your own machine. The agent is
still Claude Code or Codex. [Unsloth](https://unsloth.ai) or
[Ollama](https://ollama.com) serves the model and points the agent at it; use
whichever already has your model. Nothing leaves your machine for the model, and no
account or API key is needed. The rest of the framework never calls a model.

Anthropic does not support Claude Code with other vendors' models. Unsloth and
Ollama document and maintain these routes.

## Set up Unsloth

You need Claude Code or Codex, and Unsloth Studio with a GGUF model. These steps
were tested with Unsloth 2026.12.14 and Claude Code.

1. Find your model's name in Studio, or use the path of its `.gguf` file. The
   examples below use `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL`; replace it with
   yours. For a model split into several files, give the first one.
2. Check that the agent reaches the model:

   ```bash
   unsloth start claude --lean --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL --context-length 65536 -p "Say hi"
   ```

If Studio is running, the command uses it. Otherwise it starts a server, which
keeps running afterwards so that the next run starts faster. Stop it with
`unsloth studio stop`.

`--lean` gives the agent only the tools this work needs, and
`--context-length 65536` leaves room for its instructions and your files. Unsloth
gives Claude Code a key for the local server and removes the variables that
would send it elsewhere, so your Claude account isn't used.

## Set up Ollama

You need Claude Code or Codex, a recent Ollama, and a model that supports tools. These
steps were tested with Ollama 0.40.23, Claude Code 2.1.355 and Codex 0.179.0.

1. Find the exact name of your model with `ollama list`. The examples below use
   `qwen4`; replace it with yours.
2. Raise the context length to at least 64,000 tokens, as Ollama recommends for
   coding agents. Its default depends on graphics memory: 4,000 tokens below
   24 GB, and 32,000 below 48 GB. The agent's own instructions take more than
   4,000. Use the slider in the Ollama app's settings, or set
   `OLLAMA_CONTEXT_LENGTH=65536` before `ollama serve`.
3. Run `ollama run <model> "hi"`, then `ollama ps`. `CONTEXT` must show the new
   length. `PROCESSOR` shows how much of the model is on the GPU; the more that
   is on the CPU, the slower every step is.

## Try it on the demo

This takes one small requirement through the whole loop in a throwaway folder
and asks you at each decision. With Unsloth:

```bash
dag-tool demo --directory local-demo --approver "Your Name" --agent-command "unsloth start claude --lean --model unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL --context-length 65536 -p --permission-mode acceptEdits --strict-mcp-config --allowedTools 'Bash(python run_tests.py)'"
```

With Ollama:

```bash
dag-tool demo --directory local-demo --approver "Your Name" --agent-command "ollama launch claude --model qwen4 --yes -- -p --permission-mode acceptEdits --tools Read,Edit,Write,Bash --strict-mcp-config --allowedTools 'Bash(python run_tests.py)'"
```

If it stops, it says at which step. A step can fail because of what the model
wrote. For example, a 4-billion-parameter model finished the demo here in one
run. In another it left a wrong test, and the demo refused to record it as
evidence. That tells you the model is too weak for the task, not that the setup
is wrong.

## Use it in a project

Put the same command in `.aio-agentic-sdlc/config.json`, with your project's own
test command. With Unsloth:

```json
{
  "runtime": "command",
  "runtime_command": [
    "unsloth", "start", "claude", "--lean",
    "--model", "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL",
    "--context-length", "65536",
    "-p", "--permission-mode", "acceptEdits", "--strict-mcp-config",
    "--disallowedTools", "Edit(.aio-agentic-sdlc/**)",
    "--allowedTools", "Bash(npm test)"
  ]
}
```

With Ollama:

```json
{
  "runtime": "command",
  "runtime_command": [
    "ollama", "launch", "claude", "--model", "qwen4", "--yes", "--",
    "-p", "--permission-mode", "acceptEdits",
    "--tools", "Read,Edit,Write,Bash", "--strict-mcp-config",
    "--disallowedTools", "Edit(.aio-agentic-sdlc/**)",
    "--allowedTools", "Bash(npm test)"
  ]
}
```

- For Ollama, everything before `--` is its own. `--yes` skips its questions, and
  downloads the model if you don't have it.
- `-p --permission-mode acceptEdits` is what the `claude-code` runtime uses: the
  agent can edit files in the project, and other commands that need approval are
  denied.
- `--disallowedTools` keeps the agent from writing the framework's own files, such as
  approvals. The `claude-code` runtime sets it too.
- `--allowedTools` lets it run the tests. It allows only the command as written,
  so a different spelling, such as one with a variable set in front, is denied.
  Write the exact command in the requirement's assumptions, so the agent uses
  it. This matters more for a small model, which makes
  mistakes that only a test run shows. It also means that code the model wrote
  runs on your machine.
- `--tools` (`--lean` for Unsloth) and `--strict-mcp-config` leave out tools and MCP servers this work
  doesn't need. That more than halves what the model has to read before it
  starts.

To use Codex with Ollama instead, make `runtime_command`
`["ollama", "launch", "codex", "--model", "qwen4", "--yes", "--", "exec",
"--sandbox", "workspace-write", "-"]`. It needs no `--allowedTools`: its sandbox
lets it run commands that write only in the project. Unsloth has
`unsloth start codex` too, but we haven't tested it.

After each build, `apply` runs the model a second time to try to break the result,
which roughly doubles the time. If the work goes back to the builder, it takes
longer still. A small model may also give no clear verdict, and then `apply` stops
and shows you its report. To turn this off, add `"qa_step": "off"` to
`.aio-agentic-sdlc/config.json`.

Then follow [Your first requirement](getting-started.md). Keep requirements
small, and say in the assumptions where the code and its tests go. A small model
follows that better than it guesses.

## Problems

| What you see | What to do |
| --- | --- |
| Nothing for minutes | Claude Code prints only when it finishes. `ollama ps`, or the server log that Unsloth names, shows whether the model is running. |
| `Prompt is too long` | The context length is too small. Raise `--context-length` for Unsloth. For Ollama, repeat step 2 and restart it. |
| `System message must be at the beginning` | The model was imported from a GGUF file and uses the file's own template. Use the version from Ollama's library, or add matching `RENDERER` and `PARSER` lines to its Modelfile. |
| `[claude-code:unrecognized_model]` | Harmless. Claude Code doesn't know the model's name. |
| `assumes a context window of 1m tokens` | Claude Code doesn't know your server's limit, so long work can overflow it. Both commands above set the limit for you. If you start the model server yourself, set `CLAUDE_CODE_MAX_CONTEXT_TOKENS` to its context length, for example `65536`, before you run the SDLC. |
| A `memory` folder in the project | A small model can save Claude Code's own notes in the wrong place. Delete the folder, and set `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` before you run the SDLC. |
