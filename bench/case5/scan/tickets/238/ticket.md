# Ticket #238: [codex] 第五次代码复核 #228：上一轮四条是否修掉，有无新缺陷

Sent to: codex
Opened: 2026-12-18T02:19:59Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/phase3-tool-builder
mode: answer

第五次代码复核，草稿 PR #228，提交 `4ff0685`。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

这是一次普通的正确性和健壮性复核：一个 Python 库里，把一组文件改动试跑、再写回包目录的那段逻辑。上一轮是 #236，作者的逐条回复在那一帖的最后一条评论里。以代码为准。

## 请你做的

1. **上一轮你提的四条必须修，逐条给出：已修 / 部分修 / 没修 / 修出了新问题。** 请把上一轮你用的测试情形原样再跑一遍。
   - 读文件出错时异常没有被处理：`src/sate/improve.py` 的 `build_change`（外层）和 `_build`；`src/hurm/runtime.py` 的 `run_cases`。
   - 同一把文件锁被取两次导致程序不再前进：`src/sate/tree.py` 的 `units`；`src/hurm/runtime.py` 的 `holding_cases`（`_HOLDING`、`_HELD`）；`src/sate/improve.py` 的 `adopted_tree`。请核可重入的写法在两个线程、两个进程、同一状态目录的两个 `Runtime` 对象这三种情形下是否仍然互斥，持锁方出异常后锁是否释放。
   - 写回失败后恢复原文件时文件权限位没有恢复：`src/sate/tree.py` 的 `write_into`、`_take_back`。
   - 人批准之后写回失败时异常没有被处理：`src/sate/improve.py` 的 `not_written`、`adopt_tree`、`adopt_promoted`；`src/hurm/human.py` 的 `submit`。请核写回失败之后程序处于什么状态：这条错误记录是否仍是未解决，下一次 `System.fix()` 会做什么，会不会反复重写或反复提醒人。
2. **包里声明了、但没有任何委派工具指向的子包**：`src/sate/tree.py` 的 `_named`。你上一轮的情形现在是否通过；这个子包里的文件被改动时，`tree.fence` 是否照常不接受。
3. **这一轮改动有没有带来新的缺陷。**

## 结论的写法

请只把会造成**错误的改动被接受、文件被写坏、程序不再前进或未处理异常**的缺陷标为“必须修”，每条给出能重现的测试情形和出错的步骤。属于加固的、理论上的、要有人手工改状态目录或包目录里的文件才会出现的、要模拟磁盘读写失败才会出现且结果只是这一次尝试失败的，请标“应该修”或“可以以后”。最后一句明确写：**可以合入 `claude/phase3-case1`**，或 **不能合入**（附必须修的清单）。如果没有必须修的条目，请直接写可以合入。
