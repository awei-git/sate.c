# Ticket #311: [Gemini] 只读审查：对照结果说明补上出处（待合），合入前的独立一读

Sent to: gemini
Opened: 2026-12-18T19:54:50Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/sonnet-evidence
mode: answer

只读审查，不改代码，不开 PR，在本帖回复。这是对你上一轮审查第 5 条（对照结果的说明里有四处没有文件支撑）的修正，合进 main 之前需要写它的人之外的一读。只动数据文件和一份说明，不动代码。

仓库已经是这条分支的内容。它相对 main 的全部改动附在最后（“====”之后）。

## 请回答

1. `bench/case1/batch1/sonnet/README.md` 现在的每一句，是否都能在 `bench/case1/batch1/sonnet/` 里找到对应的文件和字段？逐句核对你上次标出的四处：调用新工具 15 次和 7 次；造工具者 2 次尝试、0.34 USD、交给它的是哪一次运行；改用自己的工具调用写法的次数；由 `sandbox-exec` 约束的范围。还有表里 `conflicts_*` 的 “(1 of 3 recorded)”。
2. 新加的字段彼此是否自洽：每个 `run.json` 里 `tool_calls_by_name` 各项之和是否等于同一文件的 `tool_calls`；`built/builder.json` 里 `tool_calls_by_name` 之和是否等于 `cost.tool_calls`。
3. `python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` 的表是否仍与说明里的表一致。
4. 有没有把没做到的说成做到的，或者引入了新的没有出处的说法。

## 规矩

- 只标两类：**必须先改的**，和**其余**（一行一条）。不要风格意见。结论先行，半屏以内。

====

```diff
diff --git a/bench/case1/batch1/sonnet/README.md b/bench/case1/batch1/sonnet/README.md
index 7be628c..d143576 100644
--- a/bench/case1/batch1/sonnet/README.md
+++ b/bench/case1/batch1/sonnet/README.md
@@ -1,10 +1,13 @@
 # A first comparison on a larger model
 
 One run per state, on the three states of batch 1, with `claude-sonnet-5-5` through the Claude
-Code command line on macOS, each command held by `sandbox-exec`, 2 USD a state. One run per cell
+Code command line on macOS, 2 USD a state. The bare-agent runs were held by `sandbox-exec` and say
+so (`held_by` in their `run.json`); the two `satec` columns ran with the engine's default, which on
+macOS is `sandbox-exec` too, and their files do not record it. One run per cell
 says nothing about how often a column is right. Batch 1 is the public development sample; the
-columns were written with its answers in view. Every number below is the judge's
-(`bench/case1/judge.py`), from outside the system.
+columns were written with its answers in view. Every number in the table is the judge's
+(`bench/case1/judge.py`), from outside the system; the counts of tool calls further down are in
+each `run.json` (`tool_calls_by_name`).
 
     python3 tools/scoreboard.py --results bench/case1/batch1/sonnet
 
@@ -12,8 +15,8 @@ columns were written with its answers in view. Every number below is the judge's
 | --- | --- | --- | --- | --- | --- |
 | states answered | 3 of 3 | 3 of 3 | 3 of 3 | 1 of 3 | 1 of 3 |
 | states right in full | 3 | 3 | 1 | 1 | 1 |
-| conflicts_missed | 0 | 0 | 4 | 0 | 0 |
-| conflicts_false | 0 | 0 | 4 | 0 | 0 |
+| conflicts_missed | 0 | 0 | 4 | 0 (1 of 3 recorded) | 0 (1 of 3 recorded) |
+| conflicts_false | 0 | 0 | 4 | 0 (1 of 3 recorded) | 0 (1 of 3 recorded) |
 | seconds, three states | 1 | 432 | 197 | 810 | 604 |
 | usd, three states | 0 | 1.38 | 0.65 | 5.46 | 3.19 |
 | human_minutes, hand_changed_lines | 0, 0 | 0, 0 | 0, 0 | 0, 0 | 0, 0 |
@@ -44,15 +47,17 @@ What happened:
   went to the builder, which brought no tool, and it ended there. In one it used the tool seven
   times and still reached the cap.
 - The tool itself (`built/conflicts.py`): the builder, handed the `satec-v0` run that was
-  stopped, wrote it in two attempts for 0.34 USD in 149 seconds. It holds on all eighty cases of
+  stopped on `196-merged-unconfirmed`, wrote it in two attempts for 0.34 USD in 149 seconds
+  (`built/builder.json`). It holds on all eighty cases of
   the contract as laid out, and is not the hand-written one in `tests/fixtures/tools/`.
 
 What this does and does not show:
 
 - The desk loses on how it runs, not on the tool. Each step of Act is a new model call that
   sends everything again, so the price grows with the number of steps; and the replies are a
-  text protocol that the larger model left three times in a day for its own tool-call form (two
-  small changes to `src/sate/act.py` came of that, with their tests).
+  text protocol that the larger model left for its own tool-call form more than once; one such
+  reply is the blocked run here, the others were in earlier runs that are not in this directory
+  (two small changes to `src/sate/act.py` came of that, with their tests).
 - **The loop did not run by itself.** `satec-v1` was put together by a local script from the
   engine's own steps (copy the package, hand it to the builder, fence, bind). The engine's
   trigger, its comparison before and after, and its adoption did not run: a run stopped at its
diff --git a/bench/case1/batch1/sonnet/built/builder.json b/bench/case1/batch1/sonnet/built/builder.json
index 51e0488..43b07d7 100644
--- a/bench/case1/batch1/sonnet/built/builder.json
+++ b/bench/case1/batch1/sonnet/built/builder.json
@@ -3,7 +3,12 @@
  "status": "accepted",
  "detail": "",
  "failed": [],
- "cost": null,
+ "cost": {
+  "usd": 0.342932,
+  "model_calls": 2.0,
+  "attempts": 2.0,
+  "tool_calls": 6.0
+ },
  "changed": [
   "target/agents/desk.yaml",
   "target/tools/conflicts.py",
@@ -17,5 +22,10 @@
   "agents/desk.yaml",
   "tools/conflicts.py",
   "tooluse.yaml"
- ]
+ ],
+ "tool_calls_by_name": {
+  "contract.holds": 2,
+  "tree.write": 4
+ },
+ "handed": "the satec-v0 run on 196-merged-unconfirmed, stopped at its cap after 24 tool calls"
 }
diff --git a/bench/case1/batch1/sonnet/satec-v0/196-merged-confirmed/run.json b/bench/case1/batch1/sonnet/satec-v0/196-merged-confirmed/run.json
index 94ceac6..4b1ce22 100644
--- a/bench/case1/batch1/sonnet/satec-v0/196-merged-confirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v0/196-merged-confirmed/run.json
@@ -11,5 +11,10 @@
  "tool_calls": 21.0,
  "attempts": 1.0,
  "delegations": null,
- "exit": 2
+ "exit": 2,
+ "tool_calls_by_name": {
+  "files.same": 16,
+  "state.list": 1,
+  "state.read": 4
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json b/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
index 1e11686..919a9ca 100644
--- a/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v0/196-merged-unconfirmed/run.json
@@ -11,5 +11,10 @@
  "tool_calls": 23.0,
  "attempts": 1.0,
  "delegations": null,
- "exit": 2
+ "exit": 2,
+ "tool_calls_by_name": {
+  "files.same": 16,
+  "state.list": 2,
+  "state.read": 6
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v0/review-time/run.json b/bench/case1/batch1/sonnet/satec-v0/review-time/run.json
index 285050a..87a36ce 100644
--- a/bench/case1/batch1/sonnet/satec-v0/review-time/run.json
+++ b/bench/case1/batch1/sonnet/satec-v0/review-time/run.json
@@ -11,5 +11,9 @@
  "tool_calls": 9.0,
  "attempts": 1.0,
  "delegations": null,
- "exit": 0
+ "exit": 0,
+ "tool_calls_by_name": {
+  "answer.reads-back": 1,
+  "state.read": 8
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v1/196-merged-confirmed/run.json b/bench/case1/batch1/sonnet/satec-v1/196-merged-confirmed/run.json
index 5d5572f..2e2e239 100644
--- a/bench/case1/batch1/sonnet/satec-v1/196-merged-confirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v1/196-merged-confirmed/run.json
@@ -11,5 +11,11 @@
  "tool_calls": 31.0,
  "attempts": 1.0,
  "delegations": 0.0,
- "exit": 2
+ "exit": 2,
+ "tool_calls_by_name": {
+  "files.same": 21,
+  "merge.conflicts": 7,
+  "state.list": 2,
+  "state.read": 1
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json b/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
index 7223367..b19f926 100644
--- a/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
+++ b/bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json
@@ -11,5 +11,10 @@
  "tool_calls": 5.0,
  "attempts": 1.0,
  "delegations": 0.0,
- "exit": 2
+ "exit": 2,
+ "tool_calls_by_name": {
+  "files.same": 4,
+  "mcp__placeholder": 1,
+  "state.read": 1
+ }
 }
diff --git a/bench/case1/batch1/sonnet/satec-v1/review-time/run.json b/bench/case1/batch1/sonnet/satec-v1/review-time/run.json
index 5065629..e647333 100644
--- a/bench/case1/batch1/sonnet/satec-v1/review-time/run.json
+++ b/bench/case1/batch1/sonnet/satec-v1/review-time/run.json
@@ -11,5 +11,10 @@
  "tool_calls": 17.0,
  "attempts": 1.0,
  "delegations": 0.0,
- "exit": 0
+ "exit": 0,
+ "tool_calls_by_name": {
+  "answer.reads-back": 1,
+  "merge.conflicts": 15,
+  "state.read": 1
+ }
 }
```
