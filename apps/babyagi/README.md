# BabyAGI, on SATE.C's engine

[BabyAGI](https://github.com/yoheinakajima/babyagi_archive) at `e8726e3` (MIT, © 2023 Yohei Nakajima): the loop that does a
task, makes new tasks from the result, puts the list in order, and takes the next. The loop is taken out and SATE.C's engine put in. It is
started as before and does as before. What it lacks can then be switched on: a look at each reply, a list that survives
a crash, and a limit.

**Result: it behaves as upstream does wherever we looked, and the added layers prevent 30 of 33 failures written down
beforehand, where the same code with them off prevents none.** A script played the model. How a live model does was not measured.

**One of the two equivalence gates does not exist here.** Upstream has no tests of its own, so "as upstream does" rests on 41 recorded
runs and on made-up runs given to both programs, and on nothing written by upstream's author.

It is a conversion of [stage 2](../../docs/stage2/README.md). What it says about the framework is in the
[check record](../../docs/stage2/architecture-check.md#phase-b-babyagi-2026-12-26).

## Use

It was run with Python 3.11. It needs upstream's packages: `pip install -r` upstream's `requirements.txt`, and `pyyaml` for a guard. The settings are
upstream's, in the environment or in `.env`:

```bash
OPENAI_API_KEY=... RESULTS_STORE_NAME=garden OBJECTIVE="Plant a garden" INITIAL_TASK="Develop a task list" \
BABYAGI_GUARD=guard.yaml python apps/babyagi/babyagi.py
```

Without `BABYAGI_GUARD` it is upstream's program. With it, any of these may be set:

```yaml
check: true          # look at each reply before going on with it
attempts: 2          # how often a request is made before its reply is given up on
keep: state          # keep the list and the task in hand in this folder; started again, go on from there
own_results: true    # each result has its own id, and a run is shown only what it did itself
model_calls: 200     # the most requests to the model, over all starts of a kept run
tries: 5             # how often one request is sent while the service answers with an error
```

A task that gets no usable result is set aside and named at the end. A run that set one aside, or came to a limit, ends with exit code 3.

## Check it

No key is needed, and no model is called.

```bash
python apps/babyagi/gates.py                                       # the 41 golden replays; L1 is reported as none
python apps/babyagi/seeds.py                                       # the 33 failures and 5 harmless runs, under each layer
python apps/babyagi/mutations.py                                   # does the golden set see a broken conversion?
python apps/babyagi/differential.py <upstream>/babyagi.py 1500     # made-up runs, given to both
python -m pytest -q tests/test_app_babyagi.py
```

Failures prevented, by layer. T is `check` with 2 attempts, M is `keep` and `own_results`, R is 30 `model_calls` and 3 `tries`.

| Failure (variants) | Off | T | M | R | All |
|---|---|---|---|---|---|
| Plan lost or invented (10) | 0 | 10 | 0 | 0 | 10 |
| Results lost or mixed (4) | 0 | 2 | 4 | 0 | 4 |
| No result, counted as done (8) | 0 | 5 | 0 | 0 | 5 |
| No end (5) | 0 | 1 | 0 | 5 | 5 |
| Interrupted (6) | 0 | 2 | 5 | 0 | 6 |

The five harmless runs were left alone by every layer. Every run is in [`results/seeds.json`](results/seeds.json).

**Would a broken conversion be noticed?** 32 changes were made to copies of it, one at a time. The golden set saw 31 of 32
([`results/mutations.json`](results/mutations.json)). It missed one: a line without a number taken for a new task. The made-up runs see
that one (11 of 150 differ), and so does a test here. The golden set is sealed and was not changed.

## Limits

- **`check` looks at the form of a reply, not at whether it is right.** A wrong answer, a promise to start soon, and a refusal in words
  it does not know all pass: the 3 of 33. A short good result that begins like a refusal is turned down.
- The failures were written by the author of the layers.
- `model_calls` counts requests to the model, not to the embedding service, and not money.
- **A kept run that is killed between two of its notes may repeat the step it was in.** The request to the model may be made again: the charge
  is kept before the request is sent, so a budget that has nothing left stops the run instead. In Chroma the result is stored under the same id, so it is
  there once.
- Raising the limit is up to a person: change the file and start again.
- What a kept run costs in time grows with its length. With a model that answers at once, 100 turns took 4.2 s where upstream took 2.8 s, and 400
  turns 38.6 s where upstream took 6.4 s, kept or not (one measurement each, on a busy machine).
- `keep` holds the objective, the list and the last result in plain text.
- Local Llama, Pinecone, Weaviate and shared lists on Ray go through upstream's files or a copy of its calls. No gate runs them.
  `keep` refuses a shared list, and `own_results` a store other than Chroma.
- Upstream's faults are still there when no guard is set: being equal comes first. The [archaeology](../../docs/stage2/babyagi-archaeology.md) lists 22.
  One stays with any guard: the results store sends its usage statistics unless `ANONYMIZED_TELEMETRY=False`.
- The runs are skipped by the tests where upstream's packages are not installed, which includes this repository's CI.
