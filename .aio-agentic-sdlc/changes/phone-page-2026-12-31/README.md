# A page for the phone, 2026-12-31

The owner asked for something he can test on his phone, running on his laptop and
reached through Tailscale. `intent.json` is the draft of that requirement, Project Page.

## What Claude chose

- A page in a browser, served by the framework itself with `aio-sdlc ui`. It needs no
  new dependency and no install on the phone.
- The design is version 4 of the mock-up: the owner's pick, version 3, on the data that
  `aio-sdlc view` really has.
- The server listens on its own computer only. Tailscale Serve carries it to the phone
  and says who is asking. One login is allowed.
- The page runs the commands that the view gives. It starts an agent only if the server
  was started with one, and only when the person presses.
- An idea goes through `aio-sdlc propose`: the agent returns a draft as data and the
  framework writes the requirement (`idea-intent.json`, Idea Intake).
- A made-up project to try, and projects that are only shown, so that a test tap can't
  change a real product.

The owner asked for the page. The wording of the requirement, its approval and the
mapping are recorded under his 2026-12-22 instruction to go with Claude's
recommendations. He didn't review them individually.

## Not covered

- Changing a plan, answering a problem that testing found, and finishing a build: after
  the agent returns, an agent session still records the evidence.
- A run with a real agent. The tests use a stand-in.
- Several people on one page.
