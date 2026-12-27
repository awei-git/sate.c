# ChatDev 1.0: archaeology file (stage 2, Phase A)

An older multi-agent framework, read and measured before any conversion into SATE.C form. This file
fixes the version, the cut, the baseline, the behaviour a conversion has to keep, and the gaps. It
contains no conversion code and proposes none.

ChatDev plays a software company: roles such as CEO, programmer, reviewer and tester talk in pairs,
phase after phase, and leave a program in a folder.

*Done since: [`apps/chatdev`](../../apps/chatdev/README.md), on 2026-12-26. The rest of this file is as it was before.*

## 1. Pinned upstream

| Item | Value |
|---|---|
| Repository | https://github.com/OpenBMB/ChatDev, branch `chatdev1.0` (Apache-2.0) |
| Commit | `31fd994416a251ecdeb1f0a73c329271743bfb56` (2025-09-23, "update news") |
| Fetched | 2026-12-25 |
| Python | 3.9, named by its README and Dockerfile; no declared range |

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repository | 1,143 | n/a |
| All `.py` | 216 | 16,447 |
| of which `WareHouse/`, programs ChatDev wrote earlier | 169 | 8,886 |
| `camel/` | 25 | 3,303 |
| `chatdev/` | 10 | 2,254 |
| `ecl/` | 9 | 1,758 |
| Imported by `run.py` in a default run | 36 | 5,992 |

## 3. Cut

The line is drawn around what `python3 run.py` executes with its default company.

**In:** `run.py` (142 lines); `chatdev/` without `eval_quality.py` (9 files, 2,055 lines); the
agents, messages, configuration, model backend, types and utilities of `camel/` (11 files, 1,761
lines); `CompanyConfig/Default` (3 JSON files) and `CompanyConfig/Human` (2), which adds a person.

**Out:** `WareHouse/`, `MultiAgentEbook/`, `SRDD/` (data), `misc/`, `readme/`, `visualizer/`; the other
company configurations (`Art`, `Incremental`); and what the default switches off: `ecl/` (experience
memory), git management, self-improvement of the task, the web spider. Part of this is still imported
in every run, which is why the closure in §2 is larger than the cut.

## 4. Upstream tests, run with no changes

There are none. No file imports pytest or unittest, and there is no `def test_` and no `TestCase`.

```
$ python -m pytest -q
no tests ran in 0.06s                      (exit 5)

$ python -m unittest discover
Ran 1 test in 0.000s
FAILED (errors=1)
```

passed 0, failed 0, skipped 0. The one error of the second command is not a test: discovery tried to
import the package `camel`, which stops when `OPENAI_API_KEY` is not set.

**So L1, "upstream's own tests stay green", does not exist for this carrier.** Tests written here would
be ours, and are not presented as upstream's. The baseline is a different question: does unmodified
upstream run from its own entry point to its end? It does: C01 below is the plain case, and 30 of the 34
cases reach the last phase with exit code 0. The other four (C05, C28, C29, C34) end early, and that is what they record.

**One thing had to be done to the environment, none to the code.** `requirements.txt` pins
`openai==1.47.1` and leaves `httpx` open. Installed today that gives `httpx 0.28.1`, and every start
ends in `TypeError: __init__() got an unexpected keyword argument 'proxies'`. With `httpx==0.27.2` it
starts.

**Verdict on the baseline:** it stands, on that one added pin, and rests on the golden set alone.

## 5. Behaviour contract

| # | Contract | Where | Golden |
|---|---|---|---|
| D-01 | The phases run in one fixed order: demand, language, coding, completion, review, test, requirements, manual. A clean run makes 12 model calls | `chat_chain.py` 161–168; `CompanyConfig/Default` | C01 |
| D-02 | A phase is a dialogue of two roles. In the first two phases they alternate until one reply's last line begins with `<INFO>`, at most 10 turns (20 calls) | `phase.py` 125–162; `chat_agent.py` 271 | C02, C04 |
| D-03 | With no `<INFO>` after 10 turns, the whole dialogue goes to one more call, whose answer is the conclusion | `phase.py` 165–177 | C03 |
| D-04 | The other phases are one call each, and the reply is the conclusion. Requirements takes a second call, a reflection on the first, and that reply is the conclusion | `phase.py` 179 | C01, C26 |
| D-05 | Every request for a reply carries `temperature` 0.2 and `max_tokens` = the model's limit less the counted prompt | `model_backend.py` 85–99 | all |
| D-06 | Files are read from the reply as a line with a name followed by a fenced block. Names are lowercased, folders dropped, `my-tool.py` becomes `tool.py` | `codes.py` 16–47 | C06 |
| D-07 | A block that contains `__main__` is `main.py`, whatever its name | `codes.py` 41 | C08 |
| D-08 | Blank lines are removed from code, also inside strings | `codes.py` 50 | C09 |
| D-09 | A file with a line `pass` is sent back to be completed; the count that should allow 5 tries allows 2, then one call goes out with no file name in it | `phase.py` 411–426; `composed_phase.py` 149 | C10, C11 |
| D-10 | Review is always three rounds of comment and change; code in the change is written at once | `composed_phase.py` 213–217 | C12, C13 |
| D-11 | Test starts `main.py`, waits 3 seconds, stops it if it still runs, and calls it a bug only if its error output holds "Traceback" | `chat_env.py` 107–157 | C14, C17–C20 |
| D-12 | A bug takes two calls, summary and change, for at most three rounds. For a missing module there is no summary, so one call a round. The program is started twice per round | `composed_phase.py` 149, 152 | C07, C14–C16, C21, C22 |
| D-13 | After the third round the run goes on whatever the last test said | `composed_phase.py` 138–162 | C15, C16 |
| D-14 | A missing module is installed with `pip` during the test, without asking | `chat_env.py` 75–80 | C21 |
| D-15 | A `.png` named in the code is ordered from the image service and saved beside it | `chat_env.py` 215–256 | C25 |
| D-16 | Left in the folder: the code, `requirements.txt`, `manual.md`, `meta.txt`, the task, the three configurations and the log | `chat_chain.py` 186–323 | C01 |
| D-17 | A failed model call is tried 5 times in all, at least 5 seconds apart; then the run ends with exit code 1 | `chat_agent.py` 204 | C27, C28 |
| D-18 | A prompt over the model's limit ends the run with no request made | `chat_agent.py` 274–282, 60 | C29 |
| D-19 | A coding reply with no code ends the run: `ValueError: No Valid Codes.` | `phase.py` 361–362 | C05 |
| D-20 | An unknown `--config` means the default company, without a word | `run.py` 60–67 | C31 |
| D-21 | At the start, loose files in `WareHouse/` other than `.py` and `.log` are deleted | `chat_chain.py` 198–204 | C32 |
| D-22 | The `Human` company reads feedback from the terminal, up to 5 rounds, between review and test; `exit` leaves | `phase.py` 497–522 | C33, C34 |

## 6. Golden set

[`golden.py`](../../tests/golden/chatdev/golden.py): 34 cases, with the recorded results in
[`expected/`](../../tests/golden/chatdev/expected/), sealed by
[`MANIFEST.sha256`](../../tests/golden/chatdev/MANIFEST.sha256).

- **Method.** `run.py` is started as a program, unpatched. Its own variable `BASE_URL` points it at a
  small server on the same machine that answers from a prepared list. Recorded: every request (long
  texts by hash, length and both ends, so upstream's prompts are not copied here), the exit code and
  error, every file left, the closing summary, how often the generated program was started, what `pip`
  was asked for, and files written outside the project folder. Times and temporary paths are taken out.
- **Stable:** 34/34 equal on Python 3.9.23 in repeated checks, and on Python 3.11.13 with the results recorded on 3.9.
- **Mutation check:** twelve single changes to a copy of upstream, and one copy with nothing changed.

| Change | Cases that differ | Which |
|---|---:|---|
| nothing (the control) | 0 | none |
| exit code read after the wait, and counted | 4 | C17, C18, C19, C24 |
| review stops on Finished | 1 | C12 |
| folder name quoted | 1 | C24 |
| CODE blocks kept | 1 | C07 |
| blank lines kept | 31 | all but C05, C28, C29 |
| one try fewer at unfinished files | 1 | C11 |
| tagged requirements read | 1 | C26 |
| gpt-4o limit 128000 | 1 | C30 |
| summary priced as 16k | 29 | all but C05, C28, C29, C30, C34 |
| three attempts, not five | 1 | C28 |
| one word of the reflection question | 1 | C03 |
| exit in human mode ignored | 1 | C33 |

- **Tamper check.** One byte of one recorded file changed (`"exit": 0` to `"exit": 1` in C18):

```
$ python golden.py check
DIFF C18_exit_code_one_passes_the_test ['exit']
expected/ does not match MANIFEST.sha256 (fixtures were edited)
33/34 cases equal
(exit 1)
```

  With the byte put back: `34/34 cases equal`, exit 0.
  [`test_golden_sealed.py`](../../tests/test_golden_sealed.py) checks the seal in CI, without upstream.

```bash
git clone -b chatdev1.0 https://github.com/OpenBMB/ChatDev && cd ChatDev && git checkout 31fd994
python3.9 -m venv ../venv && ../venv/bin/pip install -r requirements.txt httpx==0.27.2
CHATDEV_PYTHON=$PWD/../venv/bin/python python3 <sate.c>/tests/golden/chatdev/golden.py check   # 34/34 cases equal
```

`golden.py` itself needs Python 3.9 or later. Give `CHATDEV_PYTHON` as an absolute path. `CHATDEV_ROOT`
points the same cases at a conversion that keeps `run.py`'s command line and its folders.

**Limits.** The replies are written by hand; no live model took part, so nothing here says how often a
model triggers any of this. A bug of §8 that has a case is frozen as it is: a conversion that repairs it
will differ there, and has to say so. The cases ran on macOS only; Windows has its own branch in the test phase and
is not covered. Nor is a program that ignores the stop signal (B-14).

## 7. Layer gap diagnosis

| Layer | What ChatDev has | What it lacks, or where the shape does not fit | Evidence |
|---|---|---|---|
| **S** | One object in memory (`ChatEnv`) shared by all phases; files and a log on disk | No restart: a run that ends early leaves a log and perhaps some files, and nothing reads them back. No limit on money or time, only on rounds. The cost it reports is wrong for its default model. Starting a run deletes other files | C05, C28, C29, C32; B-08 |
| **A** | A chain of phases in a JSON file; two roles per phase; changes made by whole files parsed from prose | The order is fixed and no role can choose the next step. The parser drops or renames files without telling the model. The one early stop in review cannot happen | D-01; C06–C08, C12 |
| **T** | A reviewer role, a tester role, and a real start of the program | The reviewer is the same model as the author. The test sees one kind of failure, and what it cannot see it reports as "successfully without errors". A program that fails its last test is delivered like one that passed: exit code 0, and no word in `meta.txt` or the summary | C15–C20, C24 |
| **E** | Nothing in the default run. `ecl/` can collect experience from old runs and is switched off | Prompts and chain are fixed files; no change is proposed, compared or adopted | §3 |
| **.C** | The point of the framework: seven roles, always in pairs, with one role's conclusion passed on in the shared object | Two agents are two prompts over one model and one writable object. Nobody owns a field, and nothing records who wrote it. The roster only checks that a role's name is known. Only the conclusion survives a phase, so an objection made on the way is lost. There is no disagreement to settle: after the turns run out, one more call decides | C02, C03; `chat_env.py` 62–72 |

**The four supports (HURM)**

| Support | Where it sits | What it is tangled with |
|---|---|---|
| **H · Human** | `input()` inside one phase of the optional `Human` company | Comes before the test, so the person never sees a test result. Nobody is asked before generated code runs or a package is installed. With no terminal the run crashes (C34) |
| **U · toolUse** | `Popen(..., shell=True)` in `ChatEnv`, for the test and for `pip` | Generated code runs with all the rights of the user (C23); the project's name and the program's own output become shell text (C22, C24) |
| **R · Runtime** | `camel/model_backend.py`; the retry on `ChatAgent.step`; two clients made when a module is imported | Model limits stand in more than one table, and the tables disagree; so do the prices. The retry wraps a function that has already changed the history (C27). The image client does not follow `BASE_URL` (C25) |
| **M · Memory** | `ChatEnv.env_dict`, `Codes`, the `WareHouse/` folder | Code is held both in memory and on disk. Closing statistics are read back out of the log's text |

**Where the shape does not fit.** Three things are neither present nor simply missing:

1. The unit that repeats is a *pair* and its dialogue, not one agent with a goal. Both roles share the
   phase's one conclusion, and neither is answerable for it alone.
2. The test is a phase among phases, written into the chain. Its verdict decides whether a loop goes on,
   never whether the result is accepted.
3. The roles are a cast, not a division of authority. Every one of them sees and overwrites the same state.

## 8. Upstream bugs and silent failures

All of these were seen at the pinned commit. **Silent** means that the run ends with exit code 0 and nothing says that something went wrong.

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| B-01 | **Silent.** The test passes programs that do not work. The exit code is read before the process has been asked for it, so it is always `None`; only the word "Traceback" counts | A syntax error in `main.py`; an exit with code 1 and a message; no `main.py` at all | `chat_env.py` 132, 142–151; C17, C18, C19 |
| B-02 | **Silent.** The test never runs the program, and passes it | A space in `--name`: the folder is not quoted in the shell command | `chat_env.py` 124; C24 |
| B-03 | **Silent.** A program still running after 3 seconds passes, also one that would fail later | Any window, server or long job | `chat_env.py` 131–138; C20 |
| B-04 | **Silent.** The last repair is never tested, and a program that failed every test is delivered as a normal one | Three failed rounds | `composed_phase.py` 138–162; C15, C16 |
| B-05 | The review never stops early. The marker `<INFO>` is cut off the conclusion, and the stop looks for it | A reviewer who answers `<INFO> Finished`: 6 calls instead of 2 | `phase.py` 182; `composed_phase.py` 214; C12 |
| B-06 | **Silent.** A file is lost. Any block with the letters `CODE` in it is skipped | A constant such as `EXIT_CODE` or `KEYCODE` | `codes.py` 37; C07 |
| B-07 | **Silent.** Files overwrite each other, or their text changes | Two files with a `__main__` part; two files of one name in different folders (by reading); blank lines in a string | `codes.py` 18–20, 41, 50; C08, C09 |
| B-08 | **Silent.** The closing summary gives less than a fifth of the cost added up call by call: $0.0078 against $0.0408 in C01 | The default model: called as `gpt-3.5-turbo-16k`, summed at the price of `gpt-3.5-turbo` | `statistics.py` 110–111; C01 |
| B-09 | The count of tries is raised twice per round. 5 becomes 2, and one more call asks for "the" file without naming one | A file that keeps its `pass` | `composed_phase.py` 149 with `phase.py` 425; C11 |
| B-10 | The generated program is started twice for every test that finds a bug | Any bug; anything the program does, it does twice | the same double call; C14, C15 |
| B-11 | `max_tokens` is sent as a negative number (-1341 in C30) | `GPT_4O` with a prompt over 4,096 tokens: its limit is 4,096 in one table and 128,000 in another. That the real service refuses it is expected, not tested | `model_backend.py` 94; `camel/utils.py`; C30 |
| B-12 | A retry adds the same message to the history again; the fifth attempt carries it five times | Any failed model call | `chat_agent.py` 204, 222; C27, C28 |
| B-13 | Text printed by the generated program is run by the shell | A program whose error output names a "module" with shell characters in it. The same holds for `--name` (by reading) | `chat_env.py` 77–79; C22 |
| B-14 | The run waits as long as the program does | A program that ignores the stop signal, whose error output is then read to its end. Tried by hand; not in the golden set | `chat_env.py` 136, 145 |
| B-15 | Pictures are ordered from another address than the text | `BASE_URL` is set: the image call uses the library's own default client, which does not read it. By reading: with only `BASE_URL` set to a private gateway, the picture request and the key go to the public service | `chat_env.py` 243; C25 |
| B-16 | **Silent.** No `requirements.txt` is written | The model puts a language after the fence (```` ```text ````) | `documents.py` 15; C26 |
| B-17 | **Silent.** The wrong company runs | A misspelt `--config` | `run.py` 60–67; C31 |
| B-18 | **Silent.** Files that are not ChatDev's are deleted | Notes or data kept loose in `WareHouse/` | `chat_chain.py` 198–204; C32 |
| B-19 | A fresh install does not start | `httpx` is not pinned (§4) | `requirements.txt`; `camel/web_spider.py` |
| B-20 | Dates in the log have day and month swapped (by reading) | Always | `run.py` 118 |
