# The page

`aio-sdlc ui` shows your projects as a page in your browser. It says what needs you, and
it records your answers. It works on a phone.

```bash
aio-sdlc ui                          # the project in this folder
aio-sdlc ui --sample ./recipe-box    # a made-up project to try
```

Then open <http://127.0.0.1:8790>. Ctrl+C stops it.

| Option | Meaning |
| --- | --- |
| `--project FOLDER` | A project to show. Repeat it for more |
| `--read-only FOLDER` | A project that the page shows and can't change. Repeat it for more |
| `--sample FOLDER` | A made-up project. It is written if the folder is empty, and the page can start it over |
| `--agent NAME` | The agent that the page may start: `claude-code`, `codex`, `antigravity` or `command`. It starts none otherwise |
| `--port` | 8790 unless you choose another |
| `--person` | The name your answers are recorded under. Your login name otherwise |
| `--tailnet-host`, `--tailnet-user` | See below |

The page is a view over [`aio-sdlc view`](project-view.md). Each button runs one of the
commands that the view gives, so the page adds no rule and no state of its own. Where you
press a button without writing a reason, the record says which button you pressed.

## Ideas and builds

Without `--agent`, the page uses no model and starts no agent. With it, the page can do
three more things, each only when you press the button:

- **Write down an idea.** `aio-sdlc propose` hands your words to the agent and gets a draft
  back as data. The framework checks the draft and writes the requirement, with your exact
  words. It waits for your yes like every other plan. If the draft has
  questions, the agent works your answers into the plan once you have answered the last one. If the agent changes a file of a
  project that is in Git, nothing is proposed.
- **Rewrite a plan.** When you ask for a change, your words are kept with the requirement
  and your earlier yes no longer counts. `aio-sdlc revise` then hands both to the agent the
  same way, and you decide again. A check whose text changed needs new evidence.
- **Start building.** `aio-sdlc apply` takes the most important requirement that you
  approved, and a second agent checks the result.

When a build is done, the page shows what the agent made and what the second agent said.
**Run its tests** runs the tests that the agent named (`aio-sdlc confirm`). If all of them
pass, they are recorded as proof in your name, and you decide whether you accept the work.
If one fails, nothing is recorded and you see its output. This part uses no agent.
**Build it again** puts the work back up next, for another round.

One of these runs at a time in a project. While one builds, the page takes no other answers.
You can close the page meanwhile, but the computer has to stay awake. **Stop** ends it, with
the agent. A stopped build is up next again, and what the agent had already written stays in
your files.

The agent is the one that you are signed in to on that computer, and it uses your plan or
your credits. `claude-code` and `codex` may change files in the project folder. Anyone who
may use the page can start it, so don't give `--agent` on a project where that matters.

## On your phone, with Tailscale

The page listens on its own computer only. [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve)
can pass it on to your other devices, and tells the page who is asking.

1. Find the computer's full name and your login with `tailscale status --json`: `DNSName`
   under `Self`, and your `LoginName` under `User`.
2. Start the page with both:

   ```bash
   aio-sdlc ui --tailnet-host laptop.example.ts.net --tailnet-user you@example.com
   ```

3. Pass it on: `tailscale serve --bg --http=80 http://127.0.0.1:8790`. If HTTPS is on
   for your Tailscale network, use `tailscale serve --bg 8790` instead.
4. Open `http://laptop.example.ts.net` on the phone.

The computer must be awake. `tailscale serve --http=80 off` stops it.

## Who can use it

- A request from the computer itself is allowed. So is every program that runs on it.
- A request through Tailscale is allowed only for the login in `--tailnet-user`.
  Tailscale removes these identity headers from what a visitor sends and writes its own.
- Everything else is refused, Tailscale Funnel included. Don't use Funnel: it is for the
  public internet.
- Another website that you have open can't send an answer, and the page loads nothing
  from other sites.

The name in the records is `--person`, or the name that Tailscale gives. An email address
is refused, because the records are part of your project's files. The name isn't a
signature: a person with access to those files can write any name there.
