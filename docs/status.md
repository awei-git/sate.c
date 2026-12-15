# Status

What has been run with a real model, what has not, and what this repository is not.

**What has been run, and what has not.** Live means a real model answered. The records are in
[#32](https://github.com/awei-git/sate.c/issues/32).

| Run live | What happened |
|---|---|
| The architect on each idea above | Each built, on Sonnet in one or two rounds. Two of the ideas were also built by the architect on Haiku and on Opus |
| Each of the three built systems, on inputs the architect never saw | Correct on most cases tried; what went wrong is in the rows below and in the tables above |
| The Evolver on refused runs of `portfolio-drift` | A bad input file: an input check, adopted. A prompt that left a format unclear: fixed, three live runs of three |
| The owner's correction of a delivered run, on `order-reply` | The system had answered from its sample table in place of the owner's. One line of the index changed; right in three live runs on the owner's table |
| The owner refusing an act, on `refund-desk` | Nothing sent, exit 4, the refusal and its note kept in the run. Approved: sent, exit 0 |
| A correction that says a criterion is wrong, on `refund-desk` and `order-reply` | The Evolver changed nothing in the criteria and said which check stands in the way |
| The architect's own Evolution, on two of its runs | One the owner sent back, one that never got its criteria approved. Each change showed a gain in three live architect runs, and the owner adopted both into [the architect's prompts](../prototype/architect/prompts/) |
| One model per agent | The architect on Opus wrote the refund desk with its judge on Sonnet and the rest on Haiku; right on five tickets |
| A system that calls two others as tools, on [`front-desk`](../prototype/examples/packages/front-desk/), five messages | The call, the grant, the called system's own state and its own approval gate all held, and the called system's calls and cost are listed apart (the record now also gives the total cost, the called systems included; not yet rerun live). Two of the five were delivered: see the limits below |
| The architect writing a system that calls two others, then that system on five messages | The architect on Opus, pointed to `refund-desk` and `order-reply`, wrote a front desk in one round; the two packages were copied unchanged, and it built and passed its replay set. Live, it delivered none of the five: its worker never wrote its summary in the form its own check asks for, and each revision called the systems below again. The architect had written that form into the worker's prompt; reading its reply cut the prompt at the form's fence, so the worker never saw it (below). A second run, on the fixed engine, wrote the desk again and was measured on 72 unseen tickets against a flat system on the same model and budget: 25 right against 71. In 40 of the 44 runs not delivered, the caller's reviewer refused a summary that reported the called system's reply, because it was not shown the text that system returned ([measurement](https://github.com/awei-git/sate.c/issues/85#issuecomment-7716111992)) |

| Not run yet | Where it stands |
|---|---|
| A system more than one level down, live | Every live run so far has one level below the caller. Three levels run whole in a replayed test (`test_a_run_s_line_covers_what_it_delegates_at_every_level`) |
| A built system that builds or changes a system below it | The architect and the Evolver have only been run by a person; no built system calls either of them |
| The Orchestrator role, and parallel fan-out | The same: in the engine, with tests; the build wires workers and evaluators in a handoff only |
| An act tool that reaches outside the working directory | Every act tool so far writes a file there |
| A person answering the judgment points | A Claude session stood in for the owner in every live run |
| A system running on its schedule | `portfolio-drift` declares a daily interval and the run queue has tests; no scheduled run has been made |

Limits the live runs showed:

- **The counts are small.** Each result above rests on one to three runs. One Evolver case went
  three of three, then failed at its first live run, then three of three again; the cause was a
  check that asked for a literal phrase, which the owner had already said was wrong.
- **An approval covers the files the trial ran on.** `adopt.py` refuses when any file the trial
  started from has changed since, names it, and prints the command that runs the trial again on
  the current files; it never applies a change to files it was not tried on. The two changes to the architect's prompts were applied by hand to newer files and
  confirmed with one architect run each; one part of the second was left out because it described
  a rule of the build that had been fixed in the meantime.
- **The architect keeps a default it stated when the default is about an agent.** For a number it
  has written a different value (a cap of 16 model calls where the accepted default said 20)
  without marking it. Its prompts now require such a departure to be named in notes.md and in the
  plain text of the criteria ([`architect.md`](architect.md) §4). In the two live runs since,
  the rule did not hold: the owner accepted 2 rounds and 8 model calls, and the package has 3 and
  12; the owner accepted Sonnet at medium for one worker, and the package has every agent on Haiku
  at low. Both times notes.md listed no departures. Since then, code checks it at build, for
  Budget numbers, models and efforts a question's default names (`sets`); not yet rerun live. An
  answer that takes part of a default in the person's own words ("default, but 20 calls") is not
  checked by code.
- **A file of the architect's reply was cut short, silently.** In one live run the architect wrote
  the worker's prompt with the exact form its check requires as a three-backtick block, inside a
  three-backtick fence; reading the reply ended the file at the inner fence, so the worker never
  saw the form, the criteria or the feedback, and the system delivered none of five messages.
  Fixed since: a file ends at its last fence line before the next file, and text left over
  refuses the reply; not yet rerun live.
- A caller sent back to revise called the system again. On `front-desk` this ran a called system a
  second time for the same message, and started again a refund its owner had just refused; the
  called system's own guards stopped both. Fixed in the engine since: within one run, a call of
  the same system with the same input files returns the earlier result, and the record says so
  (`answered_from`). Live, it answered from the earlier call twice. It does not hold when the worker
  rewrites the input between attempts: the key is the input files as given, so a ticket with one
  word changed is a new call and runs the system again. The key stays as it is; what removes the
  case is an input built by code where the package says so, and no step builds an input before a
  call today (a called system's output can already reach the caller by code).
- **A caller's cap did not cover the systems it calls.** What a caller granted a called system was
  on top of its own line: in one run the caller made 4 model calls and the called system 9,
  against a caller's cap of 8. Changed since: a run's line covers everything done in it, every
  level down, and a grant is taken out of it (`front-desk` now has 20 in all). Rerun live since, it
  held (the highest run spent 19 of 20). In the same measurement the architect granted a called
  system less than one full run of it (7 where its 3 attempts of 3 agents need 9): it ran out 7
  times, and 3 of 6 times before its approval point. Such a grant is now a blocking question at
  build; not yet rerun live.
- **A called system acts when it is accepted, whatever becomes of the caller.** This is how it
  works, and it is kept so. A called system's act tool runs when that system's own run is
  accepted, under its own owner's approval at its judgment points; the caller is judged
  afterwards, and its outcome does not undo the act. The caller's record, the call's result and
  the last line of a caller not accepted name every act already carried out below (#90); this held
  live. In the levels measurement the refund desk sent 23 replies, 22 of them the right reply, and
  17 of the 23 were in caller runs that were not delivered
  ([measurement](https://github.com/awei-git/sate.c/issues/85#issuecomment-7716111992)); in the
  rerun after the carried reply and the grant floor, 17 sent, all right, 3 of them in caller runs
  not delivered ([rerun](https://github.com/awei-git/sate.c/issues/85#issuecomment-7719408176)).
- `front-desk` asks a model to copy the called system's reply word for word, and it failed to in
  three runs of four. A fact should travel by code. Since then it can: the files a called system
  returns are in the caller's tool log, and an artifact whose writer is the calling tool gets the
  returned file by code, which the caller's checks and reviewer read. `front-desk` uses it: the
  reply is carried, its worker points to it, and a check compares it with what the last call
  returned; not yet rerun live. The form has a limit: one artifact name carries one called
  system's file, so two called systems that return a file of the same name cannot both be carried
  into one caller (`front-desk`'s own answer is `answer.md` because order-reply returns
  `reply.md`).
- A called system's input was typed by the caller's model, so a field missing from the message
  could reach the called system as an empty value. Since then an input whose fields are all in
  the caller's own files is built by code before the call, and when a field is missing the system
  is not called. `front-desk` builds `ticket.json` and `question.txt` from `message.txt`; the build
  checks each on the seed against the called system's input check. Not yet rerun live.
- On `front-desk`, a message that was neither a refund request nor an order question was given to
  a called system, which accepted it, and the desk was accepted. Nothing in its criteria said
  otherwise. It has one since (C4): such a message goes to no system, no reply is carried, and
  `answer.md` says only that it was received and staff will follow up. Which kind a message is, is a judgment, so the reviewer
  judges it; code checks that a run with no call says so. Not yet rerun live.

One directory per system, a JSON index and the files it refers to by hash, is the only source.
The single engineering doc is retired ([#58](https://github.com/awei-git/sate.c/issues/58)).

## What this is not

- **Not a production framework.** The prototype runs offline by default: the model is a
  deterministic stub, and nothing calls a network. A real model can be put behind the same seam
  by environment variable ([`docs/prototype.md` §5](prototype.md#5-what-is-a-stub)); that
  makes the example real, not the prototype a product.
- **Not a sandbox.** Isolation is by process at most: a tool call can run in its own process
  and be killed at its timeout, but nothing confines its file system or network access
  ([known boundaries](prototype.md#6-known-boundaries)). The one exception is the Evolver's
  trial: on macOS it runs the changed system in a child process that can write only in its own
  directory and has no network; on other systems it makes no live run. Checks that execute code a
  worker wrote run it unconfined, so for such a system the guarantees hold only as far as that
  code is trusted. The same limit covers a worker that is one agent run
  ([`usage.md`](usage.md#a-worker-that-is-one-agent-run)). The engine takes back only its write
  scope and refuses the rest. What keeps it from reading or writing outside its copy is its
  command line's own permission rules: file tools only, no shell. The engine does not confine
  it, and nothing here has shown those rules hold against an agent that tries to get out.
  Unattended long runs, and a unit whose worker reads input that is not trusted, need a
  container; none is built here. A change set that would come back under `.git` is refused; the
  check ignores case and trailing dots and spaces in each path part, and no more: other names
  git or a file system may treat as `.git` are not covered.
- **Not a measurement.** The fifteen incidents were chosen by the author from its own system.
  Ten of them have a partial count of the tasks behind them
  ([`evidence/part3/denominator.md`](../evidence/part3/denominator.md)), which is not a failure
  rate. They show that these failures happen, not how often.

## Open in the framework

**Open in v1** (Part 4's gaps): G1 population search, G2 changing agents mid-run, G3 fleet
observation shown in practice, G4 measured error decorrelation, G5 the permissions half of the
fence shown holding, G6 context engineering, G7 judgment-point quota and timeout, G8 when not to
build and cost data, G9 removal conditions. Since Part 4 was drafted, G7 has a rule in the
framework (I-17, [`framework/support.md`](../framework/support.md) §2.1), and
[`docs/evidence/`](evidence/) holds a first experiment for G4 and first records for G5.
