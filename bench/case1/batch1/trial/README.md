# A trial run of two columns

One run per state, on the three states of batch 1, with the smallest model (`claude-haiku-5-5`,
through the Claude Code command line 2.1.341, on macOS, each command held by `sandbox-exec`). It is
a trial of the harness, not the comparison: one run per cell says nothing about how often a
column is right. Batch 1 is the public development sample, and both columns were written with
its answers in view.

    python3 tools/scoreboard.py --results bench/case1/batch1/trial

| | script | bare-agent | satec-v0 |
| --- | --- | --- | --- |
| states answered | 3 of 3 | 2 of 3 | 2 of 3 |
| wrong_release | 0 | 0 | 0 |
| missed_release | 0 | 0 | 0 |
| wrong_other | 0 | 0 | 0 |
| conflicts_missed | 0 | 0 | 0 |
| conflicts_false | 0 | 1 | 0 |
| evidence_bad | 0 | 0 | 0 |
| seconds, three states | 1 | 1215 | 1125 |
| usd, three states | 0 | 1.39 | 0.34 |
| human_minutes, hand_changed_lines | 0, 0 | 0, 0 | 0, 0 |

What each column was:

- `script`: `bench/case1/baseline.py`.
- `bare-agent`: `bench/case1/bare_agent.py`, one Claude Code run per state with Read, Glob and
  Grep, no shell and no web tools, the contract's rules in its prompt, 0.75 USD a state.
- `satec-v0`: `projects/queue-desk`, one task per state, 0.75 USD a state. Its tools read the
  state and compare two files; none merges.

What happened:

- The same state went unanswered in both columns, the one where a pull request is merged and
  nobody has confirmed it. The bare agent spent its budget (0.80 USD, 53 turns) without an
  answer. The system's model replied with something that was not a JSON object after twelve tool
  calls; the run ended as `error`, nothing was delivered, and the error is written down in the
  system's state for its Evolver.
- On the two states it answered, the bare agent's advice was right for all twenty tasks and it
  found every conflict. At review time it also reported one between two pull requests that do
  not conflict.
- On the two states it answered, the system's output was accepted at the first attempt and the
  judge found nothing wrong. This says less than it seems to: the check that accepts an output
  there is the package's oracle, which works out the same answer the judge does. An accepted
  output is right by construction; what the run shows is that the model reached one. That oracle
  has since been taken out of the package (it is `bench/case1/holds.py` now); the package's own
  check only reads the answer back from the state. This trial was run on the package as it was.
- The script is right on all three in a second, for nothing. On a task whose rules are fixed
  and written down, that is the expected result.

What the trial does not show: how often either column answers, since each cell is one run; what
either does on tasks it was not written against (batch 2 has rules and no tasks yet); what a
larger model does. The first state of the bare agent's column ran on the contract one sentence
shorter than the other two (the sentence on checks that are both failing and stale, which no
state of this batch has).
