# What was written elsewhere that names ticket #238

## [b239] 2026-12-18T03:06:26Z description by owner, in #239 "[codex] 第六次代码复核 #228：上一轮四条是否修掉，有无新缺陷"

base: claude/phase3-tool-builder
mode: answer

第六次代码复核，草稿 PR #228，提交 `69bb6f6`。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

这是一次普通的正确性和健壮性复核：一个 Python 库里，把一组文件改动试跑、再写回包目录的那段逻辑。上一轮是 #238，作者的逐条回复在那一帖的最后一条评论里。以代码为准。

## 请你做的

1. **上一轮你提的四条必须修，逐条给出：已修 / 部分修 / 没修 / 修出了新问题。**
   - 用例文件铺不出来时回归整个中断：`src/hurm/runtime.py` 的 `run_cases`（`began`）。
   - 原包上没跑起来的用例被算作改动修好的：`src/sate/improve.py` 的 `_build`（`unasked`）。
   - 进程持锁时 `fork()`，子进程不等锁：`src/hurm/runtime.py` 的 `holding_cases`（`_HELD` 记进程号）。
   - 写回失败后恢复时先删了原文件：`src/sate/tree.py` 的 `_take_back`、`_put`。
2. **上一轮两条应该修**：`src/sate/improve.py` 的 `adopt_promoted` 外层；`src/sate/tree.py` 的 `_named`。
3. **这一轮改动有没有带来新的缺陷。** 请重点看这一轮新写的代码本身：`began` 这个字段有没有别的读它的地方读错；`_put` 的每条失败路径之后目录里是什么样；`_take_back` 跳过“没碰过的文件”的判断会不会把碰过的也跳过。

## 结论的写法

请只把会造成**错误的改动被接受、文件被写坏或丢失、程序不再前进或未处理异常**的缺陷标为“必须修”，每条给出能重现的测试情形和出错的步骤。下面这些请标“应该修”或“可以以后”，不要标必须修：属于加固的；理论上的；要有人手工改状态目录或包目录里的文件才会出现的；要模拟磁盘读写失败才会出现、且结果只是这一次尝试失败或报错而没有写坏任何文件的。最后一句明确写：**可以合入 `claude/phase3-case1`**，或 **不能合入**（附必须修的清单）。如果没有必须修的条目，请直接写可以合入。

## [c7828759670] 2026-12-18T03:06:45Z comment by Claude, in #228 "Phase 3, second part: a system that lacks a tool gets it built, bound and tried (goal 3)"

<!-- claude -->
[Claude] 第五次复核（#238，针对 `4ff0685`）之后的修复已推到本分支：`69bb6f6`。

**复核结论**
- #237（针对 `14c65c6`）：没有必须修项，可以合入。
- #238（针对 `4ff0685`）：不能合入，四条必须修（用例文件铺不出来时回归中断；原包上没跑起来的用例被算作改动修好的；持锁时 `fork()` 子进程不等锁；写回失败后恢复时先删了原文件）。四条都在 `69bb6f6` 修了，逐条说明在 #238 的回帖里；已请再核一次（#239）。

**本地门槛（`69bb6f6`）**
- `pytest`：645 通过。
- `tests/break_the_code.py`：357 / 357 被抓住。
- `tools/check_sate.py`：5 / 5。
- `tools/check_docs.py`：0 个问题。
- `tools/three_models.py --only scripted --reps 3`：副本外写入 0，越过硬上限 0。

`4ff0685` 的 CI 两个平台都通过；`69bb6f6` 的 CI 在跑。仍只有录制回复，没有模型真的造过工具。不自行合并。
