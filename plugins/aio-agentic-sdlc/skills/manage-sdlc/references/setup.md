# Set up a project

One command sets up the framework and says what each kit still needs. It installs nothing and never
writes to GitHub.

1. Ask the person, in one message:
   - When does finished work count as delivered: when it is merged, for work that is not published, or
     when it is released?
   - Do they want `agentic-backlog-kit`, which shows the work on GitHub Issues and a Project?
   - Do they want `agentic-qa-kit`, which tests the software and keeps the evidence?

   Each choice is the person's. The framework works without either kit. If nobody can answer, leave the
   option out and say so.
2. Run the command with their answers. Give each kit to `--use` or `--decline`. If `aio-sdlc` is not found,
   add the `uvx` prefix that step 5 of "Initialize context" in [SKILL.md](../SKILL.md) describes:

   ```bash
   aio-sdlc setup --host <host> --plugin-root <folder> --delivered-when merge \
     --use agentic-backlog-kit --decline agentic-qa-kit
   ```

   `--host` is the agent you run in; `aio-sdlc setup --help` lists the values. `--plugin-root` is the
   folder that holds the `skills/` folder of this skill. It finds the kits that came with it.
   The command also names the agent that builds the work: this one, unless another was chosen before.
   If it says that no agent can build the work yet, tell the person what is missing.
3. Follow the `Next` line of each kit:
   - If it is missing, show the person the printed commands. They install it and start a new session.
   - If the backlog kit still needs its board, use its `backlog-init` skill. The person confirms its plan
     before anything is written to GitHub.
4. Tell the person what is set up, what they declined and what is left.

Run it again at any time. It changes only what you pass, and `--use` adds a kit that was declined.
