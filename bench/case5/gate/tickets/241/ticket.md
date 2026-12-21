# Ticket #241: [codex] 合并后复核：造工具闭环整体（#228 已合入 claude/phase3-case1）

Sent to: codex
Opened: 2026-12-18T03:23:19Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/phase3-case1
mode: answer

合并后的代码复核。PR #228（造工具闭环）已合入 `claude/phase3-case1`，合并提交 `ca93642`。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

这是一次普通的正确性和健壮性复核。对象是一个 Python 库里的这段流程：一次运行失败后，把错误交给一个子系统去写一个脚本工具；工具先过一份契约检查，再在包的副本上试跑失败的那个任务，通过后由人批准，最后把改动写回包目录。

## 已知、不用再报的

#239 的四条已经记在 #240 里，正在另一条分支上修：另一个线程持锁时 `fork()` 的子进程卡住；最终检查把没跑起来的回归用例记为不稳定；清空工具输出的对照没跑起来被当成工具必需；恢复写入前读不了文件时跳过恢复。

## 请你做的

把这段流程当作一个整体看一遍，不限于上几轮看过的函数：`src/sate/improve.py`（`build_change`、`_build`、`adopt_tree`、`adopted_tree`、`adopt_promoted`）、`src/sate/tree.py`、`src/hurm/runtime.py`（`run_cases`、`final_check`、`holding_cases`、`add_case`）、`src/system.py` 的 `fix()`、`src/hurm/human.py` 的 `submit`，以及 `bench/case1/contract_check.py` 和 `projects/tool-builder/`。

1. 在**不模拟磁盘故障、不手工改状态目录**的前提下，有没有输入能让一个不该被接受的改动走到“等人批准”或被写回。
2. 测试有没有只在名字上覆盖、实际断言不到位的：从 `tests/test_tree.py`、`tests/test_tool_builder.py`、`tests/test_merge_conflicts.py` 里挑你认为最可疑的五条说明。
3. 这段代码里有没有可以删掉而不改变行为的部分（上几轮为修问题加的机制里，有没有重复或已经用不上的）。

## 结论的写法

每条发现单独成段，写清：文件和函数、能重现的测试情形、出错的步骤、你建议的严重程度（必须修 / 应该修 / 可以以后）。每条发现之后会各开一个 issue 来修，所以请写得能独立看懂。没有发现就直接说没有。
