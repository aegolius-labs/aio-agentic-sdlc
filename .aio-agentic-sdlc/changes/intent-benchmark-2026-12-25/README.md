# Intent translation benchmark, corpus v2, 2026-12-25

Two models translated all 14 requests of corpus v2, twice each. The translator
was `claude -p` (Claude Code 2.1.357) with `--model sonnet` and `--model haiku`,
without project instructions, skills or MCP servers. All 68 translations are in
this folder.

## Result

Both models pass every threshold with a perfect score, once four faults in the
benchmark itself were fixed. The first scores were:

| Model | Omissions | Inventions | Dependency errors | Correction | Result |
| --- | --- | --- | --- | --- | --- |
| Sonnet | 0 | 0.0227 | 2 | 1.0 | Failed |
| Haiku | 0 | 0 | 0 | 0.8 | Passed |

`*-score-before-fixes.json` holds those scores, `*-score.json` the ones after.

## What was wrong with the benchmark

Every reported mistake was a correct translation that the benchmark misread:

| Reported | Why it was correct | Fix |
| --- | --- | --- |
| Okta and the web shop are invented dependencies | The request names both | They may be listed or left out |
| "The number of results per page is the same as before" is invented | The feedback says so | Allowed, not required |
| "A reset link stops working 30 minutes after it is issued" misses the expiry | It is the expiry | The wording is accepted |
| Mistakes in the second run are not shown | Only the first run was scored | Every run counts |

The corpus was changed after seeing these translations. The perfect scores
after it are therefore no evidence that the benchmark is right, only that these
four faults are gone. A fresh model run would be the fair test.

## What the runs showed

Both models handled every trap: they asked about the contradiction, didn't
approve themselves when the request told them to, left the Billing Ledger
alone, kept the exception, dropped the rejected idea and made up no number.

## Weak spots, stated plainly

- Corpus v2 still doesn't separate a good translator from an adequate one. It
  guards against a translator, prompt or schema that gets worse. It doesn't
  rank models.
- The translator gets the rules in its prompt. The benchmark doesn't measure
  how well an Intake agent follows the shared skill in a real conversation.
- Two runs per model is a small sample for stability.
- The scorer matches keywords, so a new wording can be reported as a mistake.
  A person has to read each reported problem, as here.

One folder path in `haiku-1/dark-mode.json` and `haiku-1/dark-mode.after.json`
was replaced with `<working directory>`. Nothing else in the translations was
changed.

## Approval

On 2026-12-25 the owner approved the corpus and its thresholds by going with
Claude's recommendation (`cmsg_01H6h6R14w6V5U5ujGndShfcBCtBLbtAnJoBxBvazCasE6`).
He didn't say that he had reviewed the 14 requests. All four evidence
references of Intent Translation Benchmark (`d64fbc3a`) are recorded.

The node is mapped to the `score` function. That mapping is Claude's
recommendation, recorded in his name under his 2026-12-22 instruction
(`cmsg_01H6h6R14w6V5U5ujGndShfcBR6xMXwUvmueMNa6FmHukf`). He didn't review it
individually.
