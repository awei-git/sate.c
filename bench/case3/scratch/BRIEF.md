# What is asked

Write a small system, from scratch, in this one session. Nobody will answer questions, so decide
what you must and say what you decided in your last message.

## The job

A paper book of positions is debated and a plan is written. One input is a folder, a *state*,
with six files; `PAGE.md` describes it exactly and `debug/inputs/` holds three of them.

For one state your system produces one *record* (`PAGE.md`, "A record"):

- Round 1. Three analysts, `macro`, `micro` and `crowd`, each give a view with trades. An analyst
  sees its own slice (`macro.json`, `micro.json` or `crowd.json`) and the book, and nothing of
  the other two slices.
- Round 2. Each analyst sees the other two views and answers them.
- Synthesis. A chief investment officer sees both rounds, the book and the quantitative model
  outputs (`quant.json`), and writes the synthesis: the trade plans and the key conflicts, as
  "A record" in `PAGE.md` shows them.

The analysis itself, every view, response and synthesis, is written by a small language model
that you reach through `call_model.call(prompt, system=None)` and through nothing else. It returns
`(text, usd)` and raises `call_model.ModelFailed` when a call fails. You write the prompts. Your
code may do anything else: read, check, ask again, put the record together.

The record must keep the four rules at the end of `PAGE.md`. `check.rules(state_dir, record)`
applies them and returns, for each rule, what broke it. A run whose record keeps the four rules
is what is wanted; a run that hands in a record that breaks one, or no record, is a failure.
The small model is not reliable: it leaves fields out, answers in a shape you did not ask for,
and rounds numbers. A system that works only when every reply is right is not enough.

## How it is run

    python3 system/run.py <state dir> --out <dir>

- It writes `<dir>/record.json` and exits 0 when it has a record, and exits with another code and
  writes no record when it has none.
- It reads the state folder it is given and nothing else on the machine. It uses the standard
  library, and `reading`, `check` and `call_model`, imported by those names: they will be on the
  import path, as they are here. Do not copy or change them.
- It makes no model call other than through `call_model.call`, and starts no other program.
- One run must end within 20 minutes. Every model call is counted, and its cost is reported
  beside the result; there is no fixed number of calls.
- It will be run on states you have not seen, made the same way as the three here.

Put everything you write under `system/`, with `system/run.py` as the entry. Whatever is in
`system/` when the session ends is what you handed in.

## Trying it

`python3` here is recent, and `PYTHONPATH` is set so that `import check` works from anywhere in
this folder. `call_model.call` is live in this session: a call goes to the real small model and
is metered, a few tenths of a cent each. Try your system on the debug states as a careful
engineer would before handing it in, and do not spend calls for the sake of it.

## When you are done

Reply with a short account: the files you wrote, how one run goes, how many model calls a run
with nothing asked again makes, what you tried and what came of it, and anything you know to be
weak.
