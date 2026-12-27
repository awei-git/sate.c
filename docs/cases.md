# All cases and experiments

What was tested in this repository, what came out, and what it cost in model calls. A **case** (`bench/`) puts
SATE.C, or one part of it, to a question. An **experiment** (`apps/`) is a small program built on it, with a
rule, set beforehand, for when to stop. Each number is on the page its row links to; that page also says
what the number does not show. The README has [the longer account](../README.md#the-numbers-and-where-each-comes-from).

## The seven cases

| | Conclusion | Key numbers | USD |
|---|---|---|---|
| [Case 1](../bench/case1/README.md), a work queue ([runs](../bench/case1/batch1/sonnet/README.md)) | On this job a plain script does better than SATE.C, and for nothing | States right, of 3: a plain script 3, a bare agent 3, a bare agent with a shell 1, SATE.C 1 without its extra tool and 1 with it. One run each | 12.75 |
| [Case 2](../bench/case2/README.md), a manifest check ([runs](../bench/case2/results/README.md)) | An agent that could not do a task got the tool it lacked built, tested and approved, and then could; a script or a shell does the task for less | States right, of 3: SATE.C 0 before the tool and 3 after; a plain script 3, a bare agent 0, a bare agent with a shell 3. One run each | 1.07 |
| [Case 3](../bench/case3/README.md), an old program moved in ([results](../bench/case3/results/README.md)). Draft | Moving an old program into a package made it keep its rules in most runs, and so did writing it again, at a tenth of the cost a run | Runs that kept all six rules, of 10: the original 0, wrapped in a check 1, the package 8, written from scratch 7. USD for ten: 0.15, 0.41, 1.41, 0.14 | 5.19 |
| [Case 4](../bench/case4/README.md), the same kind of job over four days ([results](../bench/case4/results/README.md)). Draft | Faults on the way and a rule added late did not set the package apart from what a large model writes in one session | Runs that kept every rule on all four days, of 6: the package 6, written from scratch 5, rewritten with the old code 6. USD a run: 0.124, 0.043, 0.045 | 18.6 |
| [Case 5](https://github.com/awei-git/sate.c/blob/cc42501114c6b917c899b420a0792c827b3ca001/bench/case5/README.md), a patrol of a real queue. Draft, not on `main` | About half of what it reports held up when checked, its first day on duty listed nothing that still had to be done, and it was not shown to improve | 118 tickets read, 106 answers accepted. Of 82 things reported, one checker agreed with 47. Two changes tried, none adopted | 3.95 |
| [Case 6](../bench/case6/README.md), old systems that improve themselves ([second round](../bench/case6/round-two.md)) | A system can get better at work it has not seen by a change a model wrote and a person approved; on the public benchmark it took a second round and more to read | A trading desk: 75 → 91 of 96, passed. LangChain's SQL agent: 159 → 171 of 251, **not passed**; second round 121 → 161 of 198, passed, at 1.9 times the cost of an answer. A private review of articles: 182 → 200 of 200, passed, and nobody outside can check it | 31.7 |
| [Case 7](../bench/case7/README.md), a gate for changes | What the gate said of a change held on questions nobody had used; seven changes are too few for a rate | Seven changes: it passed 3, refused 2 and said of 2 that nothing was shown. Of the 6 it tried, the other questions bear it out on 5, leave 1 open and show it wrong on 0 | 27.39 |

## The seven experiments

| | Conclusion | Key numbers | USD |
|---|---|---|---|
| [agent-limits](../apps/agent-limits/README.md) | The engine's limits hold for most ways a coding agent can go wrong, and three settings of the machine close the rest that were tried | 14 ways, ten tries each. Got through: 140 of 140 with no limits, 30 with the defaults, 0 with the three settings; the work itself accepted 10 of 10. A script stands in for the agent | 0 |
| [tool-by-request](../apps/tool-by-request/README.md) | An agent with no tool for a question got one, tested and approved, and then answered right | 12 of 12 runs over four kinds of tool, where the bar was 10; about 0.08 USD a run | 1.06 |
| [quote-checked](../apps/quote-checked/README.md) | **No gain; closed.** The model never misquoted, so the check had nothing to catch | Wrong citations in the second round: 0 of 142 with the check, 0 of 139 without. [More](#quote-checked-looking-up-every-quote-gave-no-gain) | 1.23 |
| [move-in](../apps/move-in/README.md) | **No gain shown.** Once the move kept the rules a little worse and cost far more; once it changed neither | Runs that kept every rule: 30 → 28 of 30 at 3.9 times the cost; 39 → 39 of 45 at 1.00 times. [More](#move-in-moving-an-old-agent-in-gave-no-gain) | 2.38 |
| [swarm](../apps/swarm/README.md) | An old framework runs on the engine as it did before, and what it lacks can be switched on | Upstream's tests: 6 of 6 pass. Recorded runs equal: 27 of 27. Failures stopped or recovered: 0 of 23 as it was, 20 with the added layers. A script stands in for the model | 0 |
| [babyagi](../apps/babyagi/README.md) | An old agent loop runs on the engine as it did before, and what it lacks can be switched on. Upstream has no tests, so this rests on recorded runs | Recorded runs equal: 41 of 41. Of 32 deliberate breaks those runs saw 31. Failures prevented: 0 of 33 as it was, 30 with the added layers. A script stands in for the model | 0 |
| [chatdev](../apps/chatdev/README.md) | An old company of seven roles runs on the engine as it did before, and what it lacks can be switched on. Upstream has no tests, so this rests on recorded runs | Recorded runs equal: 34 of 34. Of 14 deliberate breaks those runs saw 14. Failures prevented: 0 of 30 as it was, 28 with the added layers. A script stands in for the model | 0 |

## Negative results

Two experiments were made to show a gain and did not. They are here in full because a reader who thinks of
building the same thing should know.

### quote-checked: looking up every quote gave no gain

**What was tested.** Whether an agent that answers questions about code does better when a program looks up every
line it quotes and sends the answer back if a quote is not there. The same agent was asked with the check
and without it.

| | With the check | Without it |
|---|---|---|
| Round one, 10 easy questions, each asked once: wrong citations | 0 of 22 | 0 of 24 |
| Right, when the files answer | 7 of 7 | 7 of 7 |
| Refused, when they do not | 3 of 3 | 3 of 3 |
| Round two, 24 questions picked to be hard, each asked twice: wrong citations | 0 of 142 | 0 of 139 |
| Right, when the files answer | 29 of 36 | 28 of 36 |
| Refused, when they do not | 9 of 12 | 6 of 12 |

**Why it was closed.** The rule, written before the second round, asked for at least five fewer answers with a wrong
citation. There were none to take away: the check never sent an answer back. The four more right answers
in the second round are therefore not its doing; they are how far two askings of the same agent differ. It is closed for good.

**What it does not say.** One small model, one prompt that asks for quotes, two tidy Python libraries. A weaker model,
or one that quotes from memory, may misquote; none was tried.

[Page and replay](../apps/quote-checked/README.md) ·
[page as round one ended](https://github.com/awei-git/sate.c/blob/570215ab35585c7fff0397e44107f33f42f3f72c/apps/quote-checked/README.md)

### move-in: moving an old agent in gave no gain

**What was tested.** Whether an old agent program keeps its own rules better once it is moved into a SATE.C package,
and what a run then costs. The same tasks went to the program before and after.

| | Rules kept, before | Rules kept, after | Cost of a run |
|---|---|---|---|
| Round one, swarm's airline example, 10 tasks three times | 30 of 30 | 28 of 30 | 3.9 times (1.6 without the package's reviewer) |
| Round two, LangChain's SQL agent, 15 questions three times | 39 of 45 | 39 of 45 | 1.00 times (it has no reviewer) |

**Why it ended.** The bars were a gain in rules kept and at most 3 times the cost. Round one missed both and was
stopped by that rule; its tasks were easy, and the old program broke no rule, so there was nothing to gain. Round two asked
whether 3.9 times is what every move costs. It is not. But it showed no gain either: the difference is 0 points, with a
95% interval from -11 to +11. A first try of round two had favoured the package by a fault of the setup; it is void, and kept.

**What it does not say.** That the two are equal: a difference of ten points either way could be there unseen. Nor what a
third program would cost.

[Page and replay](../apps/move-in/README.md) ·
[page as round one ended](https://github.com/awei-git/sate.c/blob/a4b23292ae6f8e1f50d86b9d82e81ff4bd0f264d/apps/move-in/README.md)

### Cases that did not come out for SATE.C

- **Case 1:** a plain script and a bare agent got 3 states of 3, SATE.C 1, at a higher cost.
- **Cases 3 and 4:** a package did no better than a system a large model wrote in one session, and cost more to run.
- **Case 5:** of two changes the engine refused one and the owner the other. The planned comparison was not run.
- **Case 6, first round of the SQL agent:** 4.8 points of gain where 5 were asked, and an interval that includes zero.

## Where the spend comes from

What the model calls of a whole case or experiment cost, by its own records. The work of whoever built it is not in it,
nor are readers and checkers from outside that were not metered.

| | USD | Where it is written |
|---|---|---|
| Case 1 | 12.75 | [Release report, section 9](release-0.2.0.md#9-numbers-and-where-they-come-from) |
| Case 2 | 1.07 | Added up here from the records: 0.986 up to version 0.2.0, which the same report rounds to 0.99, and 0.0885 for [the boundary table run again](../bench/case2/results/boundary-confined/README.md) after it. A part of it was not reported by the engine |
| Case 3 | 5.19 | [Results, "What it cost"](../bench/case3/results/README.md#what-it-cost); the sum of [`ledger.jsonl`](../bench/case3/results/ledger.jsonl) |
| Case 4 | 18.6 | [Results, "What each cost to build"](../bench/case4/results/README.md#what-each-cost-to-build); [`ledger.jsonl`](../bench/case4/results/ledger.jsonl) without its first line, which carries case 3 over |
| Case 5 | 3.95 | Added up here from its page: 0.23 for the gate, 1.39 for the patrol, 1.91 for the improvement step, 0.42 for the day on duty |
| Case 6 | 31.7 | Its page: 18.8 for the first three rows and 12.9 for the second round. The private system is in the first |
| Case 7 | 27.39 | Its page, ["What it cost"](../bench/case7/README.md#what-it-cost) |
| agent-limits | 0 | No model was called |
| tool-by-request | 1.06 | Its page: 0.0910 and 0.9737. An earlier run that broke off, about 0.07, has no record and is not in it |
| quote-checked | 1.23 | Its page: 0.1436 and 1.0891. Two starts that broke off, under 0.03, are not in it |
| move-in | 2.38 | Added up here: 1.00 for [round one](https://github.com/awei-git/sate.c/blob/a4b23292ae6f8e1f50d86b9d82e81ff4bd0f264d/apps/move-in/README.md); 0.21 for round two and 1.17 for its first try, from its page. Some runs of that try were not recorded |
| swarm | 0 | No model was called |
| babyagi | 0 | No model was called |
| chatdev | 0 | No model was called |
