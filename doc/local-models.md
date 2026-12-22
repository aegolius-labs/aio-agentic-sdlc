# Run the agent on a local model

`aio-sdlc apply` can hand the work to a model on your own machine. The agent is
still Claude Code or Codex; [Ollama](https://ollama.com) serves the model and
points the agent at it. Nothing leaves your machine for the model, and no
account or API key is needed. The rest of the framework never calls a model.

Anthropic does not support Claude Code with other vendors' models. Ollama
documents and maintains this route.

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
and asks you at each decision:

```bash
dag-tool demo --directory local-demo --approver "Your Name" --agent-command "ollama launch claude --model qwen4 --yes -- -p --permission-mode acceptEdits --tools Read,Edit,Write,Bash --strict-mcp-config --allowedTools 'Bash(python -m unittest *)'"
```

If it stops, it says at which step. A step can fail because of what the model
wrote. For example, a 4-billion-parameter model wrote the right function here
but left a wrong test, and the demo refused to record it as evidence. That tells
you the model is too weak for the task, not that the setup is wrong.

## Use it in a project

Put the same command in `.aio-agentic-sdlc/config.json`:

```json
{
  "runtime": "command",
  "runtime_command": [
    "ollama", "launch", "claude", "--model", "qwen4", "--yes", "--",
    "-p", "--permission-mode", "acceptEdits",
    "--tools", "Read,Edit,Write,Bash", "--strict-mcp-config",
    "--allowedTools", "Bash(python -m unittest *)"
  ]
}
```

- Everything before `--` is for Ollama. `--yes` skips its questions, and
  downloads the model if you don't have it.
- `-p --permission-mode acceptEdits` is what the `claude-code` runtime uses: the
  agent can edit files in the project, and other commands that need approval are
  denied.
- `--allowedTools` lets it run the tests. Name your project's own command, for
  example `Bash(npm test *)`. This matters more for a small model, which makes
  mistakes that only a test run shows. It also means that code the model wrote
  runs on your machine.
- `--tools` and `--strict-mcp-config` leave out tools and MCP servers this work
  doesn't need. That more than halves what the model has to read before it
  starts.

To use Codex instead, make `runtime_command`
`["ollama", "launch", "codex", "--model", "qwen4", "--yes", "--", "exec",
"--sandbox", "workspace-write", "-"]`. It needs no `--allowedTools`: its sandbox
lets it run commands that write only in the project.

Then follow [Your first requirement](getting-started.md). Keep requirements
small, and say in the assumptions where the code and its tests go. A small model
follows that better than it guesses.

## Problems

| What you see | What to do |
| --- | --- |
| Nothing for minutes | Claude Code prints only when it finishes. `ollama ps` shows whether the model is running. |
| `Prompt is too long` | The context length is too small. Repeat step 2, and restart Ollama. |
| `System message must be at the beginning` | The model was imported from a GGUF file and uses the file's own template. Use the version from Ollama's library, or add matching `RENDERER` and `PARSER` lines to its Modelfile. |
| `unrecognized_model` | Harmless. Claude Code doesn't know the model's name. |
