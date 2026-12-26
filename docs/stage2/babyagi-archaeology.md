# BabyAGI: archaeology file (stage 2, Phase A)

What this file fixes before any conversion starts: which code, which behaviour, which tests, and
where SATE.C's layers are missing. It holds no conversion code and proposes no fix.

**The baseline of upstream tests does not exist.** BabyAGI has no tests, now or anywhere in its
history (§3). The first of the three equivalence gates (upstream's own tests, unchanged, all green)
therefore has nothing to run on this carrier. Everything known here about its behaviour comes from
the golden set (§5), which was recorded for this file. Whether a conversion may start on that alone
is a decision for the owner, and is left open.

## 1. Pinned upstream

| Item | Value |
|---|---|
| Repository | https://github.com/yoheinakajima/babyagi_archive (MIT, `LICENSE`, © 2023 Yohei Nakajima) |
| Commit | `e8726e3f83b81e51bdbfebf6df6ab034d52e58ec` (2024-09-30, "Update README.md"), the head of `main`, fetched 2026-12-25 |
| `babyagi.py` | sha256 `fcad178a3277d5994d78a5fd5641659ba658921244c1d4d40c87869f7ea9073a`, last changed 2023-08-19 |
| Status | README: an archive of the original repository, snapshotted in September 2024 |
| Declared dependencies | `openai==0.27.4`, `chromadb==0.4.6`, `tiktoken==0.3.3`, `python-dotenv==1.0.0`, `argparse==1.4.0`, and without an upper bound `pre-commit`, `llama-cpp-python`; the Dockerfile uses Python 3.11 |

## 2. Size and scope (measured at the pin)

| Part | Files | Lines | In scope |
|---|---:|---:|---|
| Tracked files, whole repository | 153 | | |
| All `.py` | 51 | 6,393 | |
| **`babyagi.py`** | 1 | 609 (431 without blank lines and comment lines) | **yes, whole** |
| `extensions/` | 8 `.py` | 454 | what `babyagi.py` imports from it: command line, extra settings files and human mode are in the golden set; the Ray, Pinecone and Weaviate stores were read only, with one probe (§6) |
| `tools/` | 4 `.py` | 216 | no: viewers for a running instance |
| `classic/` | 36 `.py` | 4,298 | no: later variants, and `classic/babyagi.py` (138 lines), the first version, kept as a copy |
| `babycoder/` | 2 `.py` | 816 | no: another program |
| `node/` | | | no: a rewrite in JavaScript |

## 3. Upstream tests, run with no changes

There are none. No file at the pin is a test, no path in the 444 commits of its history has `test`
in its name, and there is no CI configuration; the only automated check is a pre-commit file with formatters and
linters.

```
$ python -m pytest            # Python 3.11.13, pytest 9.2.0, requirements.txt installed as it is
collected 0 items
============================ no tests ran in 0.01s =============================
exit 5

$ python -m pytest            # Python 3.10.21, pytest 7.4.4, the same requirements as of 2023-12-31
collected 0 items
============================ no tests ran in 0.01s =============================
exit 5
```

Passed 0, failed 0, skipped 0. This is a fact about upstream and not about the environment: the
requirements install, and the unchanged script starts and runs to its end in both environments.
No test was written here to stand in for upstream's.

On Python 3.12 the requirements did not install as they are: `tiktoken==0.3.3` had to be built from source, which needs a Rust
compiler that the machine did not have.

## 4. Behaviour contract

What an observer of the process can see: requests to the model, waits, output, exit code, results
store. Line numbers are `babyagi.py` at the pin. "Bug" marks what §7 lists; the contract keeps it,
because equivalence comes before improvement.

| # | Contract | Lines | Golden |
|---|---|---|---|
| B-01 | One turn: take the first task, ask the model to carry it out, store the reply, ask for new tasks, ask for a ranking, wait 5 s. Always three requests in that order | 548–605 | L01, L02 |
| B-02 | The run ends when the list is empty, prints `Done.` and exits 0. Nothing else ends it on purpose | 552, 603–605 | L01, L04 |
| B-03 | There is no limit on turns, requests, tokens, money or time | 548–605 | L04 |
| B-04 | The first task has id 1; tasks created later take the next number of a counter | 296–298, 540–545, 592 | L03 |
| B-05 | The request that carries out a task holds the objective, the task and the names of up to five stored tasks. It never holds their results | 509–517, 246 | L03 |
| B-06 | Those five are the ones nearest to the *objective*, not to the task. The task just finished can be missing | 509, 521–536 | L03 |
| B-07 | The request for new tasks holds the last result, its task and the names of the waiting tasks (that part is left out if none wait) | 419–440 | L01, L02 |
| B-08 | New tasks are read line by line: the text before the first `.` must contain a digit. Other lines are dropped without a word (bug) | 445–457 | P02 |
| B-09 | Every character of a task name that is not a letter, a digit, `_` or white space is removed (bug) | 451, 488 | P01 |
| B-10 | Repeated tasks are kept | 591–594 | P03 |
| B-11 | A ranking that can be read *replaces* the list: what it leaves out is gone, what it adds is work (bug) | 597–599, 479–492 | R01, R02, R04 |
| B-12 | In a ranking, a line needs a `.` and a name but no number, so a sentence can become a task with an empty id (bug) | 484–490 | R04 |
| B-13 | A ranking that is empty, or in which no line can be read, leaves the list as it was. Only the empty one is reported | 479–481, 598 | L03, R03 |
| B-14 | The ranking is asked for even when no task waits (bug, with B-11) | 596–597 | L01, R02 |
| B-15 | A ranked task takes the number the ranking gave it, and the result is stored under that number. Rankings start at 1, so results overwrite each other (bug) | 487–490, 577 | L02, M01 |
| B-16 | The store is a Chroma collection in `./chroma`, named by the settings, and outlives the run. Each entry keeps the reply as its document, and the task name and the reply as metadata | 190–246 | all that store |
| B-17 | A later run with another objective reads and overwrites the same entries (bug) | 206, 577 | M02 |
| B-18 | The task list lives in process memory. After a crash the next start begins with the first task again | 279–305 | M03 |
| B-19 | Any reply is a result: a refusal and an empty text are stored and followed like any other | 564–579 | T01, T02 |
| B-20 | Rate limit, timeout, server, connection and "invalid request" errors are retried after 10 s, without a limit (for an invalid request, a bug) | 339–416 | E01, E02, E03 |
| B-21 | Any other error ends the process with exit code 1: a refused key, a reply with no content (bug), a control token in the text (bug) | 384–416, 328 | E04, E05, E06 |
| B-22 | A `gpt-` model gets one system message, cut at 4000 − 2000 = 2000 tokens from the front, whatever the model's real limit. What falls off is the end, where the instructions are (bug) | 372–383 | E07 |
| B-23 | A model whose name starts with none of `gpt-`, `llama`, `human` goes to the completions endpoint, not cut | 356–367 | E08 |
| B-24 | A `gpt-` name the tokenizer does not know is counted as `gpt2` | 323–326 | E09 |
| B-25 | A missing key, store name, objective or first task ends the start with exit code 1, before any request | 33, 37, 103–104 | C01–C04 |
| B-26 | Older names of the settings work: `TABLE_NAME`, `FIRST_TASK`, `BABY_NAME`, `OPENAI_API_MODEL` | 28–46 | C05 |
| B-27 | `COOPERATIVE_MODE` in the environment is not read (bug) | 41 | C06 |
| B-28 | Files named in `DOTENV_EXTENSIONS` are read after the main settings, too late to set them (bug) | 45–88 | C07 |
| B-29 | A Pinecone key without the package means Chroma, with no message that says so (bug) | 260–276 | C08 |
| B-30 | `llama` without its package means `gpt-3.5-turbo` at OpenAI. It is printed, and the run goes on; the key was not checked (bug) | 32–33, 141–147 | C09, C10 |
| B-31 | Command-line arguments count only with `ENABLE_COMMAND_LINE_ARGS=true`; otherwise they are ignored without a word | 66–73 | A01, A02 |
| B-32 | Refused command lines (joining without a mode, distributed mode) print help and exit 0 (bug) | `argparseext.py` 100–109 | A03, A04 |
| B-33 | In human mode the prompt is printed and the answer read from standard input to its end; nothing is stored, so no later request has context | 215–216, 354–355 | H01, H02 |

## 5. Golden set

[`golden.py`](../../tests/golden/babyagi/golden.py): **41 cases**, expected outputs in
[`expected/`](../../tests/golden/babyagi/expected/), sealed by
[`MANIFEST.sha256`](../../tests/golden/babyagi/MANIFEST.sha256).

- **Method.** This is the usual way to hold code that has no tests: characterization tests
  (a "golden master"), here recorded and replayed at the network boundary. The script runs as a
  process of its own, unedited, in an empty folder, with its real `openai`, `chromadb` and `tiktoken`
  packages, and talks to a scripted model on localhost. Because nothing inside the script is
  replaced but `time.sleep`, the cases do not depend on how the code is arranged.
- **Recorded per case.** Every request in order with its parameters, every wait, the printed
  output, the exit code and the error that ended the run, and what is left in the store.
- **No upstream text.** Prompts are kept as a hash, a length and the case's own strings found in
  them. No upstream code or prompt is in this repository. What the script prints besides its
  prompts is kept as printed.
- **Two environments, same result.** 41/41 cases equal on Python 3.11.13 with today's versions of the
  unpinned dependencies, and on Python 3.10.21 with those of the end of 2023; each checked twice.
- **Seal check.** One byte of one expected file changed (`result_1` to `result_2` in M01):

  ```
  $ python golden.py check
  SEAL BROKEN  expected/M01_ranked_ids_restart_and_results_overwrite.json
  exit 1
  ```

  [`tests/test_golden_babyagi.py`](../../tests/test_golden_babyagi.py) repeats this in every run
  of this repository's tests, without the upstream checkout.
- **Mutation check.** Eight copies of the script with one behaviour changed; each was found:

  | Change | Equal | Cases that differ |
  |---|---:|---|
  | Results stored under numbers of their own | 36/41 | L02 R01 R02 R04 M01 |
  | Punctuation kept in created names | 40/41 | P01 |
  | An invalid request ends the run | 40/41 | E03 |
  | Rate limit waits 5 s | 40/41 | E01 |
  | Six names of context, not five | 39/41 | L03 L04 |
  | One space added to the execution prompt | 7/41 | every case that sends or prints it |
  | No ranking when the list is empty | 13/41 | every case that empties its list |
  | Control tokens encoded as text | 40/41 | E06 |

```bash
git clone https://github.com/yoheinakajima/babyagi_archive && cd babyagi_archive && git checkout e8726e3
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt      # needs a C++ compiler
.venv/bin/python <sate.c>/tests/golden/babyagi/golden.py check            # 41/41 cases equal
```

`BABYAGI_IMPL=<script>` points the same cases at another implementation.

**Limits.** The replies are written by hand, not captured from a live model. The embeddings are a word
count, so the order of the five names is that of this stand-in, not of OpenAI's. Timeout and
connection errors were read, not replayed. A real Llama model and the Ray, Pinecone and Weaviate stores are not
covered. A conversion that keeps its results elsewhere than in Chroma needs its own reader for the
`store` part of a trace, and one that rewords a prompt differs in every case that sends it.

## 6. Layer gap diagnosis

What is there, what was never there, and where the shapes do not meet. No remedy is proposed.

| Layer | What BabyAGI has | Missing | Where the shapes do not meet |
|---|---|---|---|
| **S** (Create: restore, scope, budget) | A start from settings; a numbered first task | Restoring anything: the list is lost with the process (M03). A budget of any kind (L04). A check that the store belongs to this objective (M02) | What persists is the results and what does not is the obligation, the wrong way round for a restart. The list is also the only stop condition, so state and end of run are one thing |
| **A** (Act) | The whole program: a loop of three requests | Any action. No tool is called; "carry out a task" returns text about it | One turn is one task and two more requests that plan. Planning is inside the loop of the work, on the same model, with no line between the two |
| **T** (Eval) | Nothing. The word "result" is the reply itself | Any judgment of a result, of the plan or of the end: a refusal counts as done (T01), and an empty list counts as the objective reached (H02) | Two places parse a reply (B-08, B-12). That is a reading of its form, it differs between the two, and neither says that it failed |
| **E** (Improve, Adopt change) | Nothing | Proposals, versions, comparison, taking back. The prompts are text in the source | The program looks as if it adapts, because its list changes. That is a change of the work, not of the system that does it |
| **.C** (contact) | Three functions named `…_agent`; a mode in which processes share one list through Ray | Agents in SATE.C's sense: the three have no state, scope or name of their own, and share one model and one list. Nobody owns a task in the shared list: in the code, asking whether it is empty and taking from it are two calls (read, not run) | The hand-over is text in a prompt, read back by splitting lines. There is no message with a sender, a receiver and a status |

| Support | What BabyAGI binds it to | What is coupled |
|---|---|---|
| **H** · Human | A person may *be* the model (`LLM_MODEL=human`), reading prompts and typing replies | The human stands where the model does, and has no place to approve, refuse or stop. Pressing Ctrl-C is the only control |
| **U** · toolUse | Nothing | There is no slot for a tool, so nothing could be allowed or denied either |
| **R** · Runtime | `openai_call`: a choice of four kinds of model and an endless retry (B-20); a fixed wait of 5 s | Failures that pass and failures that stay are treated alike. The store and the model are chosen at import time, by falling back (B-29, B-30) |
| **M** · Memory | Chroma for results; a `deque` for tasks | A result's address is a number a model wrote (B-15). Only task names are read back, so the results are kept and never used by the program (B-05) |

What is new here against the first two carriers: BabyAGI keeps its plan as data and lets the
model rewrite all of it on every turn, with nothing comparing the list before and after. R01, R02,
R04 and M01 all follow from that one decision.

## 7. Upstream bugs and silent failures

"Silent" means that the run goes on or ends with exit code 0 and nothing printed says that something went wrong. All were
seen in unchanged code, except where the last column says *read*.

| # | What happens | When | Silent | Evidence |
|---|---|---|---|---|
| U-01 | Results overwrite each other: after four tasks the store holds one result | The ranking can be read, which is the normal case. Its numbers start at 1 again on each turn | yes | M01, L02 |
| U-02 | A waiting task disappears | The ranking leaves it out | yes | R01 |
| U-03 | A run whose work is done gets new work | The model names a task when asked to rank an empty list | yes | R02 |
| U-04 | A sentence of the reply becomes a task and is carried out before the real one, under the id `result_` | The ranking opens with a sentence that has a full stop inside the line | yes | R04 |
| U-05 | The request for new tasks loses the task, the list format and the instructions | The last result is close to the 2000 tokens it is allowed; with `gpt-4` too | yes | E07 |
| U-06 | A request that can never succeed is sent every 10 s for ever | Any "invalid request" error, such as an unknown parameter | no, printed each time | E03 |
| U-07 | The process ends with `ValueError` and the list is lost | A result contains `<\|endoftext\|>` or another control token | no | E06 |
| U-08 | The process ends with `AttributeError` | The model's reply has no content | no | E05 |
| U-09 | Names change meaning: `C++ v2.0` becomes `C v20`, `$HOME/.ssh` becomes `HOMEssh` | Any punctuation in a task | yes | P01 |
| U-10 | New tasks are dropped | The model writes `1)` or `-` where `1.` is expected | yes | P02 |
| U-11 | A run is shown the tasks of another objective as its own completed ones, and overwrites their results | Same folder and store name, which is what the example settings give | yes | M02 |
| U-12 | A refusal or an empty reply is stored as the result of a finished task; with no answers at all the run prints `Done.` and exits 0 | Always | yes | T01, T02, H02 |
| U-13 | `COOPERATIVE_MODE=local` has no effect | Set in the environment, as `.env.example` shows it | yes (the output says `alone`) | C06 |
| U-14 | An extension file cannot set the objective or the other main settings | Command-line arguments not enabled | no: with no objective elsewhere the start fails | C07 |
| U-15 | Results go to a local Chroma folder, not to Pinecone | A Pinecone key is set and its package is not installed | yes (the output names Chroma as the default) | C08 |
| U-16 | A run meant for a local model sends its prompts to OpenAI | `LLM_MODEL=llama` without `llama-cpp-python` | no, printed; it does not stop | C09, C10 |
| U-17 | Refused command lines exit 0 | `-j` without a mode; `-m d` | exit code only; the reason is printed | A03, A04 |
| U-18 | The Weaviate store cannot save a result: `add() missing 1 required positional argument: 'vector'` | Every run with Weaviate, at its first result, after the model was paid for it | no | probe: the method called with the arguments of line 579, client replaced by a stand-in, `weaviate-client` 3.26.7 |
| U-19 | Weaviate refuses the store name that `.env.example` gives | The example settings with Weaviate switched on | no | the same probe |
| U-20 | Telemetry is switched off for a client that is not used, and stays on for the results store | Always, with Chroma | yes | probe: `anonymized_telemetry` read from both clients after start: `False` and `True` |
| U-21 | A finished run is started again, and pays again | `docker-compose up`: `restart: unless-stopped` restarts a process that ended with 0 | yes | *read*, not run |
| U-22 | A Llama prompt is cut at 1024 characters, where 1024 is the model's limit in tokens | Any longer prompt with `llama` | yes | *read* (lines 114, 342), not run |
