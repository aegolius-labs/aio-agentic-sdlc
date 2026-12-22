# Antigravity plugin

The plugin in `plugins/aio-agentic-sdlc/` serves Antigravity from the same
`skills/` body as Claude Code and Codex. Antigravity reads two files at the
plugin root:

- `plugin.json`: the plugin's name, display name and description. Antigravity
  discards undocumented top-level fields, so the manifest uses only documented
  ones and declares no version.
- `mcp_config.json`: the same MCP server launch as `.mcp.json`, with two
  adaptations. The server is named `sdlc`, because Antigravity puts the plugin
  and server names in front of each tool name and doesn't load a tool whose
  full name passes 64 characters. The timeout is `timeoutSeconds`, the only
  timeout field Antigravity reads.

`tests/test_host_manifest_parity.py` keeps both in step with the other hosts.

## Install

```powershell
agy plugin install https://github.com/aegolius-labs/aio-agentic-sdlc
```

Installing from the git URL or a local checkout's root works because
Antigravity treats a top-level `plugins/` folder as a set of plugins and
installs each subdirectory. You can also install the directory itself:

```powershell
agy plugin install <checkout>\plugins\aio-agentic-sdlc
```

Install copies the files, so it does not follow later edits. To develop
against a live checkout, link Antigravity's plugin directory to
`plugins\aio-agentic-sdlc`, not to the repository root. The repository root
has no `plugin.json`, so a link to it loads nothing. Restart Antigravity after
adding a plugin directory, because it discovers them at startup.

## Validate

```powershell
agy plugin validate plugins\aio-agentic-sdlc
```

A healthy result lists `skills 1` and `mcpServers 1`, and no warning says that
something "won't load" or "is ignored" (checked with version 1.6.1).
`agy plugin validate` exits 0 even when it finds nothing, so read those lines
rather than relying on the exit code. Three other remarks are expected: the
`.mcp.json` beside it belongs to Claude Code and Codex, and the manifest
declares neither a version nor a logo.

CI installs the plugin into an empty profile with the real CLI and starts the
MCP server it declares (`tests/test_plugin_install_smoke.py`).
