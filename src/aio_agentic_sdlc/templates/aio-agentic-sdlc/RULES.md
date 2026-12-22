# AIO Agentic SDLC Rules

## Handling Feature Ideas

If you think of a feature, an improvement or a non-critical refactoring while you work, do not build it and do not drift from your current scope. Tell the person about it. If they want it, record it as an Intention node at `review_required` with `dag-tool intent create-node` or the `create_intent_node` MCP tool, and let them approve it.

Do not add it to the backlog directly. The backlog is computed from approved intent.
