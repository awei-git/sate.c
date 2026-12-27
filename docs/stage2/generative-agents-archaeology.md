# Generative Agents (the Smallville simulation): archaeology file (Phase A)

What has to be fixed before any conversion starts: which code, which behaviour, which tests, and
where SATE.C's layers are missing. There is no conversion code here, and no proposal for any. The
method and the gates are those already used for openai/swarm and gpt-engineer: L1 is upstream's own
tests, unchanged; L2 is the sealed golden set replaying equal; L3 is both again after every module.

Two things to know first. Upstream has **no tests**, so L1 is empty and everything rests on L2. And
the paper judged its agents by asking people how believable they were. **That criterion is not
reproduced here**; section 5 says what stands in its place and what the stand-in cannot show.

## 1. Pinned upstream, and the cut

| Item | Value |
|---|---|
| Repository | https://github.com/joonspk-research/generative_agents, the code of "Generative Agents: Interactive Simulacra of Human Behavior" (Park et al., 2023) |
| Commit | `fe05a71d3e4ed7d10bf68aa4eda6dd995ec070f4` (2023-08-11), fetched 2026-12-25 |
| License | Apache-2.0. No upstream code or prompt text is copied here. The fixtures hold inputs and outputs; for a request to the model they hold the prompt's name, length and hash. Some outputs contain upstream's own fixed answers, such as its stock day |
| Python | 3.9.12 in the README; 3.9.23 used here, with upstream's own `requirements.txt` (numpy 1.25.2, openai 0.27.0, Django 2.2) |
| Models named in the code | `text-davinci-002`, `text-davinci-003`, `gpt-3.5-turbo`, `text-embedding-ada-002`. OpenAI has withdrawn the first two, so the pinned code cannot run against the live service as it stands |

**In the cut:** the official base simulation with three agents (`base_the_ville_isabella_maria_klaus`:
Isabella Rodriguez, Maria Lopez, Klaus Mueller), the server that steps it, and everything a persona
does in a step: perceive, retrieve, plan, react, talk, reflect, move.

**Out:** the 25-agent town, the Django pages and the Phaser map in the browser, the replay and
compression tools, and `defunct_run_gpt_prompt.py`, which nothing imports.

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repo | 210,029 | |
| of which recorded simulations (`environment/frontend_server/storage`) | 208,432 | |
| All `.py` | 42 | 12,292 |
| Prompt text files | 110 | |

The cut, under `reverie/backend_server/`: `reverie.py` 664, `maze.py` 416, `path_finder.py` 269,
`global_methods.py` 245, `persona/persona.py` 272; `persona/cognitive_modules/` `plan.py` 1,053,
`converse.py` 323, `retrieve.py` 284, `reflect.py` 271, `perceive.py` 197, `execute.py` 174;
`persona/memory_structures/` `scratch.py` 637, `associative_memory.py` 360, `spatial_memory.py` 123;
`persona/prompt_template/` `run_gpt_prompt.py` 2,930, `gpt_structure.py` 331, `print_prompt.py` 41.
That is 8,590 lines in 17 files, a third of them in `run_gpt_prompt.py`.

## 3. Upstream tests, run with no changes

```
$ python manage.py test                       # environment/frontend_server
Ran 0 tests in 0.000s
OK
System check identified no issues (0 silenced).                                exit 0

$ python -m pytest -q                         # reverie/backend_server
no tests ran in 0.01s                                                          exit 5

$ python -m pytest -q                         # repository root
no tests ran in 0.01s                                                          exit 5

$ python test.py                              # reverie/backend_server, as cloned
ModuleNotFoundError: No module named 'utils'                                   exit 1

$ python test.py                              # with the utils.py the README asks for, no real key
ChatGPT ERROR                                 (printed twice)                  exit 0
```

**0 passed, 0 failed, 0 skipped.** What did not run, and why:

| Item | Why |
|---|---|
| `manage.py test` | The Django app's `tests.py` is the empty file Django generates |
| `reverie/backend_server/test.py` | Not a test, in spite of its name: it sends one prompt to the live service and prints the reply. It checks nothing, and a refused key still exits 0 |

**Verdict on the baseline:** it stands. L1 is empty, which is not the same as failing. The unmodified
server and personas run a full simulated day and into the next on a scripted model (section 6). Two
things had to be supplied from outside, and neither is a change to upstream: `utils.py`, which the
README tells the user to write, and an empty `movement/` folder in the simulation, without which a
clean checkout stops on its first step (U-1).

## 4. Behaviour contract

What an observer of the simulation can see. Each line names the golden case that freezes it. Lines
marked **†** are defects or silent failures listed in section 8. The contract keeps them: L1 and L2
are about being the same, and mending comes after, where it can be measured.

**World and server**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-01 | The map is 140 by 100 tiles with 306 addresses, written `world:sector:arena:object`. Each persona starts on its saved tile, knowing only part of the town | `maze.py` | `world_loads` |
| B-02 | A step waits for the browser's file for that step, moves the personas, lets each act in turn, writes one movement file, and moves the clock on by `sec_per_step` (10 s) | `reverie.py` 279–412 | `run_movement`, `server_environment_files` |
| B-03 | An object is marked as in use only once the persona has arrived | `reverie.py` 345–362 | `run_actions` |
| B-04 | A simulation is a copy of an earlier one's folder. `save` keeps step, clock and each persona's memory. † Not everything is kept | `reverie.py` 157, `persona.py` 51 | `run_save_restore` |
| B-05 | † The console reads a line, acts, and answers any error with "Error." and the next prompt | `reverie.py` 415–600 | `console_commands` |

**Perceiving and remembering**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-06 | A persona perceives events within its vision radius and in its own arena, nearest first, as many as its attention allows (8 and 8 in the seed) | `perceive.py` 25–103 | `perceive_filters` |
| B-07 | What is seen is stored unless it is among the last few events stored (8 in the seed). † So the same scene can be stored again and again | `perceive.py` 119–125 | `perceive_filters` |
| B-08 | The model rates each event 1 to 10. Something idle is rated 1 without asking | `perceive.py` 15 | `perceive_idle_costs_nothing` |
| B-09 | A square of tiles around the persona is searched. † The last row and column are never in it | `maze.py` 286 | `nearby_tiles` |
| B-10 | Memories are numbered in order and newest first. A thought is one level deeper than the deepest memory it cites | `associative_memory.py` 153–270 | `memory_nodes` |

**Retrieving**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-11 | For a question, memories are ranked by recency, relevance and importance, each scaled to 0–1 and weighted 0.5, 3 and 2; the best 30 are returned and stamped as accessed. † Recency favours the oldest | `retrieve.py` 199–270 | `retrieve_scores` |
| B-12 | † With nothing to retrieve from, it raises | `retrieve.py` 70 | `retrieve_empty_memory` |
| B-13 | For a perceived event, memories that share its words are gathered. † Names and addresses never match | `associative_memory.py` 305–326 | `retrieve_by_keyword` |

**Planning a day**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-14 | On the first day: a wake-up hour, a list of things to do, and a schedule hour by hour, asked for up to three times until it holds five different activities. The plan is stored as a thought | `plan.py` 23–139, 461–518 | `run_plans`, `plan_hourly_schedule` |
| B-15 | † The wake-up hour is read only in the form "6am"; anything else is 8 | `run_gpt_prompt.py` 39 | `plan_wake_up_hour` |
| B-16 | † The last item of the daily list is dropped | `run_gpt_prompt.py` 87 | `plan_daily_list` |
| B-17 | On a new day the persona first rewrites what it is currently about, from its memories. † The new schedule still follows the first day's list | `plan.py` 408–458, 484–489 | `second_day` |
| B-18 | Blocks of an hour or more are split into smaller tasks when they are an hour away. Sleep is left whole. The pieces are made to add up to the block | `plan.py` 521–600 | `plan_decomposes_ahead`, `plan_task_decomposition` |
| B-19 | † Every action adds a sleeping row to the schedule, usually of no length | `plan.py` 605–613 | `plan_filler_row` |
| B-20 | An action gets a place in three questions (sector, arena, object), then an emoji, a triple, and a state for the object. An unknown sector falls back to home, an unknown object to one that is there. † An unknown arena is not checked | `plan.py` 167–275, 614–650 | `plan_places`, `run_actions` |
| B-21 | An emoji is the first three characters of the reply | `run_gpt_prompt.py` 785 | `plan_emoji` |
| B-22 | † An action ends when the clock reads exactly its end time | `scratch.py` 533–558 | `act_finishes_on_the_second`, `step_length` |

**Meeting and talking**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-23 | One perceived event is picked to react to, a person before a thing. Only a person leads to a reaction | `plan.py` 655–697 | `run_conversations` |
| B-24 | A talk is considered only if both are doing something, neither is asleep, waiting or talking, it is not 23:00, and the two have not talked lately (800 steps). Then the model decides | `plan.py` 715–744 | `react_when_they_may_talk` |
| B-25 | If both are bound for the same place, the persona may wait until the other is done | `plan.py` 746–804, 907 | `react_by_waiting` |
| B-26 | A talk is written whole, in one step: up to eight turns each, until one says it is over. Each line is asked for with the speaker's memories of the other | `converse.py` 126–183 | `talk_ends` |
| B-27 | The talk goes into both schedules, at a minute for each 240 characters, rounded up | `plan.py` 806–904 | `react_by_talking` |
| B-28 | Each side stores the talk itself while it is going on, when it perceives it. Just before the end it also stores what the talk means for its plans and what it found worth keeping. † These two only with 10-second steps | `perceive.py` 155–172, `reflect.py` 189–270 | `reflect_after_talking`, `step_length` |

**Reflecting and moving**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-29 | When 150 points of importance have been perceived, the persona asks itself three questions, retrieves for each, and stores the insights with the memories they rest on. The count starts again | `reflect.py` 99–170 | `reflect_trigger` |
| B-30 | An address becomes a path to the nearest of up to four of its tiles, one without another persona if there is one; a person's address leads next to them; a waiting address leads to the tile | `execute.py` 15–174 | `execute_targets`, `run_movement` |
| B-31 | † Paths are looked for up to 150 rounds, then given up without a word | `path_finder.py` 96–161 | `path_finding`, `execute_out_of_reach` |

**The model**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-32 | Which questions are asked, of which model, in which order and with which text: a full run makes 2,427 calls and 258 embeddings | `run_gpt_prompt.py` | `run_model_calls` |
| B-33 | An unusable reply is asked for again, 3 or 5 times by question, then a fixed answer is used. † An outage is treated as a reply | `gpt_structure.py` 59–273 | `model_errors_become_text`, `reflect_question_formats` |

## 5. Behaviour checkpoints: the stand-in for "believable"

The paper's evidence is people's ratings: they read agents' answers in interviews and ranked how
believable they were, against versions of the agent with parts of its memory removed. That needs a
live model of the time, the interviews and the raters. None of them can be had here.

In their place are ten yes-or-no checks on what each agent did, chosen because each needs one part of
the architecture to have worked. They are read off the finished run (`run_checkpoints`, where they are called B1 to B10).

| # | Checkpoint | Scripted run | The authors' recorded run |
|---|---|---|---|
| C-1 | Sleeps until the planned hour, then acts | 3 of 3 | 3 of 3 |
| C-2 | The plan covers 24 hours | 3 of 3 | 3 of 3 |
| C-3 | Goes somewhere other than home | 3 of 3 | 3 of 3 |
| C-4 | Perceives another agent and remembers it | 3 of 3 | 3 of 3 |
| C-5 | Holds a conversation | 3 of 3 | 3 of 3 |
| C-6 | Takes a thought away from it | 3 of 3 | 3 of 3 |
| C-7 | Goes back to a plan afterwards | 3 of 3 | not measured |
| C-8 | Reflects, citing memories | 3 of 3 | 3 of 3 |
| C-9 | Knows of the party, which only Isabella starts with | 3 of 3 | 3 of 3 |
| C-10 | Has a plan for the second day; both runs end soon after midnight, before anybody wakes | 3 of 3 | 3 of 3 |

The right-hand column comes from a run with a real model that upstream keeps in its repository (the
chain of saves `July1_the_ville_isabella_maria_klaus-step-3-1` to `-20`, 8,655 steps, none missing).
It shows that the checkpoints are not a product of the script:

| In that run | Isabella | Maria | Klaus |
|---|---:|---:|---:|
| Events / thoughts / chats remembered | 762 / 146 / 4 | 485 / 109 / 6 | 478 / 109 / 6 |
| Deepest thought (a thought about thoughts, and so on) | 10 | 7 | 7 |
| Places visited (sectors) | 4 | 5 | 4 |
| Events about another agent | 20 | 29 | 43 |
| Memories that mention the party | 107 | 14 | 22 |

Upstream does not say which version of the code made that run.

**The gap to the original criterion.**

- The checkpoints say that the machinery works: a memory is stored, found, talked about and acted on.
  They do not say that a person would find the result believable.
- In the scripted run the words are written by hand. "Knows of the party" shows that news travels by
  conversation, since the script mentions the party only when the request already does. It shows
  nothing of whether a model would bring it up.
- A conversion that passes all ten and all 45 cases has kept the behaviour of the code. A claim about
  believability would need raters, and none is made.

## 6. Golden set

`tests/golden/generative-agents/golden.py`: **45 cases**, expected outputs in `expected/`, sealed by
`MANIFEST.sha256`. Seven of the eight `run_*` cases are views of one run of the three agents: 8,820 steps of 10 seconds,
from midnight to 00:30 on the second day, with 54, 55 and 67 actions and three conversations. `run_save_restore`
stops, saves and goes on, beside a run that did not stop. The other 37 put one part in one situation.

- **Method.** Characterization tests, also called golden-master tests: record what the old code does,
  seal it, and hold the new code to it. It is the accepted practice for changing code that has no tests.
- **What is replaced**, all of it outside upstream's files: the `openai` module (prepared replies;
  embeddings made from the words), `utils`, `selenium` (imported, never used), `time.sleep`, the
  browser (each environment file is made from the last movement file), the random seed, and Python's hash seed. There is no
  network, and nothing is written into the checkout.
- **One more thing is replaced:** the sets of events on the map's tiles keep their order of arrival.
  Without that, no seed makes two runs alike before Python 3.12 (U-30).
- **A request nobody prepared for stops the recording.** Upstream would otherwise turn it into text and
  carry on (U-9).
- **Recorded from upstream** at the pin, before any conversion code exists, so a conversion cannot
  shape its own baseline.
- **Repeats.** 45/45 equal on Python 3.9, 3.10, 3.11 and 3.12. The script sets Python's hash seed to 0 itself, so another one is not covered.

**Does it notice a change?** Fifteen copies of upstream, each with one change. All are caught:

| Change | Cases that differ |
|---|---|
| Recency favours the newest | `run_memory`, `run_model_calls`, `retrieve_scores` |
| Retrieval weights all 1 | `run_memory`, `run_model_calls` |
| Perception ignores the arena | 8 |
| Reflection starts one point early | `reflect_trigger` |
| Seven rounds of talk, not eight | `talk_ends` |
| Pause between talks 799, not 800 | `react_by_talking` |
| Sleeping row added only when needed | `run_plans`, `plan_decomposes_ahead`, `plan_filler_row` |
| Two target tiles tried, not four | 6 |
| Path search stops after 100 rounds | `path_finding` |
| Daily plan not stored as a thought | `run_memory`, `run_model_calls`, `run_save_restore`, `second_day` |
| Path left out of the save | `run_save_restore` |
| Emoji cut to one character | `plan_emoji` |
| Another error text | `model_errors_become_text` |
| Clock one second fast per step | 10 |
| One space added to a prompt file | `run_model_calls` |

**Is the seal real?** One bit of one byte changed in `expected/run_plans.json`:

```
$ python golden.py check
expected/ does not match MANIFEST.sha256 (fixtures were edited)
$ echo $?
1
```

With the byte put back: `45/45 cases equal`, exit 0. `tests/test_golden_sealed.py` repeats the
seal check, and the check that an edited, a missing and an added file are each found, in every run of
this repository's tests. The replay itself needs upstream, so it is not in CI.

**Run.** Needs numpy and a checkout of upstream at the pin; takes about 20 seconds:

```
GA_ROOT=<checkout> python tests/golden/generative-agents/golden.py check                       # upstream
GA_ROOT=<checkout> GA_IMPL=<backend dir> python tests/golden/generative-agents/golden.py check   # a conversion
```

**Limits.** Replies are written by hand, not captured from a live model. Replayed on macOS only. Not
covered: the browser side, the console's `call` commands (interviews and loading a history), and what a
persona does when a real model answers in ways the script does not.

## 7. Layer gap diagnosis

What is there, what is missing, and where something exists but in another shape. A diagnosis only.

| Layer | There | Missing | Exists, in another shape | Evidence |
|---|---|---|---|---|
| **S** (Create: restore, scope, budget) | A folder per simulation with step, clock and each persona's memory; a new simulation starts as a copy of an old one | Any budget: no cap on calls, tokens or money, and no count of them. Any save but the one a person asks for | A save looks complete and is not: a restored run goes another way than one that never stopped. A step that fails halfway leaves some personas ahead of others | `run_save_restore`, `server_embedding_failure_mid_step` |
| **A** (Act) | The larger part of the code: perceive, retrieve, plan, react, reflect, move | Nothing structural | One persona's step also carries out the other's side of a conversation | `react_by_talking` |
| **T** (Eval) | Checks on the form of a reply, for most questions | Any verdict on what an agent did or said. Any gate between a decision and its effect. Any record that a check failed | A failed check is answered with a fixed reply that then looks like the model's own | `model_errors_become_text`, `reflect_failures`, `plan_places` |
| **E** (Improve, Adopt change) | Nothing | No proposal, no version, no trial, no way back. Weights, thresholds and prompts are constants | "Reflection" sounds like this layer and is not: it adds to a persona's memory and changes nothing about how the persona works. So is the rewriting of what a persona is currently about, each new day: it is adopted untried, over the old one | `reflect_trigger`, `second_day` |
| **.C** (contact) | Conversation between agents who meet; a pause before the same two talk again; a cap of eight turns each | A message that one side sends and the other receives. An acknowledgement, or a record of what was agreed | Contact is a write: the persona that starts a talk sets the other's schedule, action and state directly. Who meets whom depends on being in the same room at the same step | `react_by_talking`, `react_when_they_may_talk`, `run_conversations` |

HURM, the four supports:

| Support | In Generative Agents | Where the shape differs |
|---|---|---|
| **H** · Human | A console: run some steps, look at a persona, interview it, whisper a thought to it | The person steers from outside and is never asked anything. Nothing waits for approval. A mistyped command is ignored in silence (U-29) |
| **U** · toolUse | None. An action is an address on the map and a sentence | Actions have no effect outside the simulation, so nothing tells a reading action from a changing one |
| **R** · Runtime | One loop that trades files with a browser page, step by step | The browser is half of the loop: without its file the server waits for ever (U-7). Retries are immediate, have no pause, and end in a fixed answer |
| **M** · Memory | Three stores per persona: a stream of events, thoughts and chats with the evidence for each thought; a tree of known places; and a working state with schedule and action | The richest part, and the reason for choosing this carrier. All three live in one process, open to the other personas' code. Nothing is corrected or forgotten: an expiry date is stored on thoughts, and nothing acts on it. A failure is remembered like a fact (U-9, U-10) |

## 8. Upstream defects and silent failures

Each was reproduced at the pin and is frozen by the case named, except U-30 and U-31, which say how
they were seen. "Silent" means that nothing in the simulation says so, though a line may be printed.

**It stops**

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| U-1 | The first step fails with `FileNotFoundError` after 85 model calls; the clock stays at 0 | A clean checkout. The seed has no `movement/` folder, since git does not keep empty folders, and the server does not create one | `server_from_a_clean_checkout` |
| U-2 | `IndexError` when a persona reacts | A meeting in a last block of the day shorter than two hours | `react_in_the_last_block` |
| U-3 | `KeyError` when moving or choosing a place | The model names an arena that does not exist, or an address not on the map. The fixed answer after five failures, "kitchen", is an arena none of the three personas knows | `plan_places`, `execute_targets` |
| U-4 | `ValueError` from `min()` | Retrieving when a persona remembers nothing, or only idle things | `retrieve_empty_memory` |
| U-5 | `IndexError` or `ValueError` when splitting a block | A reply without durations, or an empty one. The check accepts any text that is not empty | `plan_task_decomposition` |
| U-6 | `TypeError` | Three questions (state of an object, summary of a talk, importance) return nothing after three failures: their fixed answer is prepared and not used | `model_errors_become_text` |
| U-7 | `UnboundLocalError` on an unreadable environment file, and an endless wait for one that never comes | The browser is slow, closed, or halfway through writing | `server_environment_files` |
| U-8 | One failed embedding leaves a step half done: the first persona's clock has moved, the others have none. Saving then fails, and so does running the step again | Any embedding error in the first step: embeddings have no error handling, and a second try no longer counts as a first day | `server_embedding_failure_mid_step` |

**It goes on, and is wrong**

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| U-9 | An outage becomes a memory or a plan. **Silent** where the text is taken as it is. With the service down on the first step, Isabella's day becomes one block of 24 hours called "TOKEN LIMIT EXCEEDED", and only after that does the step fail, with an `IndexError` | Any exception in a text request: it is caught and returned as if the model had said it | `model_errors_become_text`, `server_first_step_without_the_model` |
| U-10 | A thought "this is blank" is stored, resting on memory number 1. **Silent.** It is in the authors' own run once | The model's insights cannot be read, or cite a memory that is not there | `reflect_failures` |
| U-11 | Recency is upside down: the memory used longest ago scores highest. **Silent** | Every retrieval. Memories are sorted oldest first and the largest weight goes to the first. Reported upstream as [#212](https://github.com/joonspk-research/generative_agents/issues/212), open | `retrieve_scores` |
| U-12 | Actions do not end. In two simulated hours three personas start 1, 2 and 2 actions in place of 4, 7 and 4. **Silent** | A step length that jumps over the end time, such as 7 seconds: the clock is compared for equality | `act_finishes_on_the_second`, `step_length` |
| U-13 | Conversations leave no thought behind: 0 in place of 4. **Silent** | A step length other than 10 seconds, which is written into the code (7 and 20 were tried) | `reflect_after_talking`, `step_length` |
| U-14 | A persona stands still, and its path counts as set. **Silent** | A target more than 150 rounds of search away, or one that cannot be reached. 140 tiles is found, 160 is not | `path_finding`, `execute_out_of_reach` |
| U-15 | The second day's schedule follows the first day's list. **Silent.** It is so in the authors' own run, for all three | Every new day: the line that should renew the list assigns it to itself. The rewritten description also keeps the word "Status:" from the prompt | `second_day` |
| U-16 | Events in the last row and column of the map are not seen; in the corner, not even one's own tile. **Silent** | Standing near the right or bottom edge | `nearby_tiles` |
| U-17 | Looking up what is remembered of a person finds nothing. **Silent** | Any name or address: memories are filed in lower case and looked up as written | `retrieve_by_keyword` |
| U-18 | The last thing in the daily list is always lost; a list that ends in ")" is thrown away for a stock day, which has the wake-up in it twice. **Silent** | Every first day | `plan_daily_list` |
| U-19 | Schedules fill with rows of no length. 70 to 101 for each persona in one day of the authors' run. **Silent** | Every action: a row for the missing minutes is added when none are missing | `plan_filler_row` |
| U-20 | "6:00 am" and "1pm" become 8. **Silent** | A wake-up hour in any form but "6am" | `plan_wake_up_hour` |
| U-21 | A day of 24 hours' work and no sleep. **Silent** | Fewer than five different activities: the second try starts after the hours of sleep have been used up | `plan_hourly_schedule` |
| U-22 | Two agents talk though nobody said they should. **Silent** | An answer to "should they talk?" that is neither yes nor no counts as yes. Also, only the word "sleeping" protects a sleeper; one who is "asleep" is spoken to | `react_when_they_may_talk` |
| U-23 | A day of 1,441 minutes | A talk inside a single block: the interrupted block is not shortened, so no reply of the model can be right, and the fixed one is a minute too long | `react_by_talking` |
| U-24 | An event reads "Isabella Rodriguez, Isabella Rodriguez, is". **Silent** | The question about an event's triple fails: the name is put in front of an answer that already has it | `model_errors_become_text` |
| U-25 | A correct JSON list of questions is refused three times, and another prompt is used | The check wants a list written as a string | `reflect_question_formats` |
| U-26 | Sixteen lines of "..." and 64 model calls | A model that does not answer in JSON: failure counts as "not over yet" | `talk_ends` |
| U-27 | A restored run differs from one that never stopped, here after 355 equal steps: saved at step 2,885, it parts from the other at step 3,240. **Silent** | Every save. The events on the map are not kept (17 tiles here), and putting them back by hand made the two runs equal (tried apart from the golden set). The time each memory was last used is not kept either, though it feeds U-11 | `run_save_restore` |
| U-28 | The same scene, or the same conversation, is remembered again. In the scripted run Isabella has one talk with Klaus twice. **Silent** | More going on in view than the number of recent events compared | `perceive_filters`, `run_memory` |

**Around it**

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| U-29 | `exit` deletes the simulation's folder without asking. `save` fails before the first step. Listing chats fails once there is one. A mistyped command says nothing | The console | `console_commands` |
| U-30 | Two runs with the same seeds and the same replies differ. **Silent** | Python before 3.12, including upstream's 3.9: events hold `None`, whose hash was a memory address, and their order in a set decides ties | Seen while building the golden set; replaced there (section 6) |
| U-31 | `test.py` succeeds with a refused key | Any error of the service | Section 3 |

Apart from U-11, upstream's issues were searched by a few key terms only. Several there report an
`IndexError` or "TOKEN LIMIT EXCEEDED" that these may explain; none was traced to its cause.
