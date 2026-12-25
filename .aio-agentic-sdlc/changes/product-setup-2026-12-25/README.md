# Product Setup, 2026-12-25

The product flow map assumed one setup for all products. Claude drafted the
requirement, and the owner first kept it on hold. On 2026-12-25 the owner answered
"Yes but private for now" (`cmsg_01H6h6R14w6V5U5ujGndShfcRctJiHNEYFcGtpsEDgXMKp`)
to one plugin assembled from the products, with one shared setup. Claude read that
yes as the recommended option and recorded it as the approval of this requirement.
He did not review the draft's wording individually.

`intent.json` is the draft that was recorded and then approved.

## What the owner decided

- One plugin and one shared setup now, before the kits reach 1.0.
- The plugin is published privately for now.

## What Claude chose

- The setup is a command, `aio-sdlc setup`, and the skill asks the questions.
- The agent passes the host with `--host`. Detecting it would be a guess.
- A kit counts as present when its skill is in the same plugin, or when the host's
  own `plugin list` shows it as installed.
- The answers live in `config.json` as `kits`, and a kit can be added later.
- The QA kit needs no setup step, because its first session does it.

The mapping and the refreshed receipts are recorded under the owner's 2026-12-22
instruction to go with Claude's recommendations. He didn't review them
individually.

## Not covered

- No signed-in agent has run the new skill text yet.
- `agentic-product-playbook` is not offered while its place is undecided.
