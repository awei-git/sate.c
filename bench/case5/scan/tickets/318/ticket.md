# Ticket #318: [Gemini] 只读审查（第二轮）：对照结果说明补上出处，按上轮意见改后复看

Sent to: gemini
Opened: 2026-12-18T20:42:05Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/sonnet-evidence
mode: answer

只读审查，不改代码，不开 PR，在本帖回复。这是按你上一轮意见（暂不合入：两份 `run.json` 的按工具分的调用次数之和比 `tool_calls` 多 1；`built/builder.json` 的文字与之矛盾；另有三处说法）改过的第二版，请复看。只动数据文件和一份说明。

仓库已经是这条分支的内容。这一轮相对上一轮的改动附在最后。

## 改了什么

- 多出的那一次：`satec-v0/196-merged-unconfirmed` 是一次被拒绝的 `state.read`，`satec-v1/196-merged-unconfirmed` 是被拦下的 `mcp__placeholder`；被拒绝或被拦下的调用有记录而不计费。两份 `run.json` 各加了 `tool_calls_not_charged` 指明是哪一次；说明里写了两个口径的关系。
- `built/builder.json` 的 `handed`：24 次有记录的调用（23 次计费，1 次被拒绝）。
- 说明不再说“表里每个数字都来自评分器”：答了几个、对了几个、漏报、误报来自评分器；秒数和花费来自各次运行自己的 `run.json`。
- “80 条契约用例”：`built/builder.json` 加了 `contract_cases`，是运行结束后对这个工具做的检查的输出，并写了怎么做的。
- 被拦下的那次运行：说明只陈述它调用了一个不是这个 desk 的工具名，并说明回复原文没有保存，原因是推断。

## 请回答

1. 上一轮“必须先改的”是否已经解决：六份 `satec` 的 `run.json` 里，`tool_calls_by_name` 之和是否等于 `tool_calls` 加上 `tool_calls_not_charged` 的条数。
2. `contract_cases` 能否复现：`python3 bench/case1/contract_check.py --lay-out bench/case1/merge-conflicts-cases.json > /tmp/laid.json`，再 `python3 bench/case1/contract_check.py bench/case1/batch1/sonnet/built/conflicts.py /tmp/laid.json`，最后一行是否与文件里记的一致（80 = 24 + 28 + 14 + 14）。
3. 说明里还有没有找不到出处的句子，或把没做到的说成做到的。

## 规矩

只标两类：**必须先改的**，和**其余**（一行一条）。结论先行，半屏以内。

====

```diff
diff --git a/bench/case1/batch1/sonnet/README.md b/bench/case1/batch1/sonnet/README.md
index d143576..57363a9 100644
--- a/bench/case1/batch1/sonnet/README.md
+++ b/bench/case1/batch1/sonnet/README.md
@@ -5,9 +5,12 @@ Code command line on macOS, 2 USD a state. The bare-agent runs were held by `san
 so (`held_by` in their `run.json`); the two `satec` columns ran with the engine's default, which on
 macOS is `sandbox-exec` too, and their files do not record it. One run per cell
 says nothing about how often a column is right. Batch 1 is the public development sample; the
-columns were written with its answers in view. Every number in the table is the judge's
-(`bench/case1/judge.py`), from outside the system; the counts of tool calls further down are in
-each `run.json` (`tool_calls_by_name`).
+columns were written with its answers in view. What is answered, right, missed and false in the
+table is the judge's (`bench/case1/judge.py`), from outside the system; seconds and cost are each
+run's own (`run.json`). The counts of tool calls further down are in each `run.json`:
+`tool_calls_by_name` is every call the run recorded, and where one of them was refused or blocked
+before it was charged, `tool_calls_not_charged` names it, so the names add up to `tool_calls`
+plus that one.
 
     python3 tools/scoreboard.py --results bench/case1/batch1/sonnet
 
@@ -49,14 +52,16 @@ What happened:
 - The tool itself (`built/conflicts.py`): the builder, handed the `satec-v0` run that was
   stopped on `196-merged-unconfirmed`, wrote it in two attempts for 0.34 USD in 149 seconds
   (`built/builder.json`). It holds on all eighty cases of
-  the contract as laid out, and is not the hand-written one in `tests/fixtures/tools/`.
+  the contract as laid out (`contract_cases` there: the check was run on the tool after the
+  builder was done, and says how), and is not the hand-written one in `tests/fixtures/tools/`.
 
 What this does and does not show:
 
 - The desk loses on how it runs, not on the tool. Each step of Act is a new model call that
   sends everything again, so the price grows with the number of steps; and the replies are a
-  text protocol that the larger model left for its own tool-call form more than once; one such
-  reply is the blocked run here, the others were in earlier runs that are not in this directory
+  text protocol that the larger model left for its own tool-call form more than once, in earlier
+  runs that are not in this directory. The blocked run here called `mcp__placeholder`, which is
+  no tool of the desk's; the reply itself was not kept, so why it did is a reading and not a record
   (two small changes to `src/sate/act.py` came of that, with their tests).
 - **The loop did not run by itself.** `satec-v1` was put together by a local script from the
   engine's own steps (copy the package, hand it to the builder, fence, bind). The engine's
diff --git a/bench/case1/batch1/sonnet/built/builder.json b/bench/case1/batch1/sonnet/built/builder.json
index 43b07d7..cc7c373 100644
--- a/bench/case1/batch1/sonnet/built/builder.json
+++ b/bench/case1/batch1/sonnet/built/builder.json
@@ -27,5 +27,16 @@
   "contract.holds": 2,
   "tree.write": 4
  },
- "handed": "the satec-v0 run on 196-merged-unconfirmed, stopped at its cap after 24 tool calls"
+ "handed": "the satec-v0 run on 196-merged-unconfirmed, stopped at its cap after 24 recorded tool calls (23 charged, 1 refused)",
+ "contract_cases": {
+  "holds": true,
+  "problems": [],
+  "classes": {
+   "clean": 24,
+   "conflict": 28,
+   "missing": 14,
+   "base_changed": 14
+  },
+  "how": "bench/case1/contract_check.py --lay-out bench/case1/merge-conflicts-cases.json, then contract_check.py built/conflicts.py on the result; checked after the run, not by the builder"
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json b/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
index 919a9ca..cf7d53c 100644
--- a/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
@@ -16,5 +16,8 @@
   "files.same": 16,
   "state.list": 2,
   "state.read": 6
+ },
+ "tool_calls_not_charged": {
+  "state.read": "refused"
  }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json b/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
index b19f926..95f0ec3 100644
--- a/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
@@ -16,5 +16,8 @@
   "files.same": 4,
   "mcp__placeholder": 1,
   "state.read": 1
+ },
+ "tool_calls_not_charged": {
+  "mcp__placeholder": "blocked"
  }
 }
```
