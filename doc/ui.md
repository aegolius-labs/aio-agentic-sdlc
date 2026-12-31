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
| `--port` | 8790 unless you choose another |
| `--person` | The name your answers are recorded under. Your login name otherwise |
| `--tailnet-host`, `--tailnet-user` | See below |

The page is a view over [`aio-sdlc view`](project-view.md). Each button runs one of the
commands that the view gives, so the page adds no rule and no state of its own. Where you
press a button without writing a reason, the record says which button you pressed.

It uses no model and starts no agent. It can't write down a new idea, start a build,
change a plan, or answer a problem that testing found. Ask your agent for those.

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

The name in the records is `--person`, or the name that Tailscale gives. It isn't a
signature: a person with access to the project's files can write any name there.
