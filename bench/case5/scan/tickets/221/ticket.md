# Ticket #221: [gemini] 缺工具自己造：合并冲突工具的四类验收用例

Sent to: gemini
Opened: 2026-12-17T21:12:27Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/phase3-case1

第三阶段“缺工具自己造”这一段的三方分工之一。你在这里仍是**独立评测方**：不写任何工具、不写任何答题程序，只按契约手推验收用例。有改动就开一个指向 `claude/phase3-case1` 的 PR。

先读 `bench/case1/merge-conflicts.md`（要造的工具的契约，包括用例的格式），以及 `bench/case1/README.md` 的规则第 3 条和 “An output” 一节里 `regions` 的定义。

## 要交的

只动两个新文件：`bench/case1/merge-conflicts-cases.json` 和 `bench/case1/merge-conflicts-NOTES.md`。

1. `merge-conflicts-cases.json`：`{"cases": [...]}`，每条按契约 “The cases that accept it” 一节的格式，用**整份文件**写（`base` / `ours` / `theirs`），不要手写 diff。四类各至少四条，总数不少于十八条。文件尽量小（十几行以内），每条只考一件事，`id` 用短横线连接的英文短名。希望覆盖到：
   - `clean`：两边改同一个文件的不同位置；两边做了完全相同的改动；两边没有共同改动的路径（`compared` 为空）；一边新增文件另一边不动它；`theirs_as: folder` 的情形；一个 diff 里有多个文件、多处改动。
   - `conflict`：两边改同一行；两边都往同一个列表末尾追加不同的行；一边删掉文件另一边改它（两个方向各一条，注意 `[1, 0]` 的情形）；一边在冲突处是空的（`[n, n - 1]`）；同一个文件里两处冲突；多个文件里只有一个冲突；`theirs_as: folder` 下的冲突；两边新增同名文件但内容不同。
   - `missing`：三个参数各缺一次；两个同时缺时按契约的顺序报第一个。
   - `base_changed`：`shown_base` 里被改动的那几行和 diff 的上下文对不上；diff 要改的文件在 `shown_base` 里不存在；diff 要新建的文件在 `shown_base` 里已经存在；`ours` 能套上而 `theirs` 套不上；两个都套不上时报 `ours`。
2. 每条的 `expect` 自己按契约推出来，`regions` 按 `ours` 一侧的行号写。拿不准 `git merge-file` 在某种边界上会不会合并相邻区间的，把这条的文件写得让两处改动隔开足够远，或者在 NOTES 里标出“区间可能差一两行”，不要猜。
3. `merge-conflicts-NOTES.md`：契约里你读到的含糊、漏掉或自相矛盾的地方（只列出，不要改契约）；哪些用例的期望值你把握不足以及原因；这套用例作为验收的弱点（什么样的错误工具能全过）。

## 规则

- 不写、不提交任何实现契约的工具或脚本；可以写一次性的小脚本帮你核对，但不提交。
- 不改 `bench/case1/merge-conflicts.md`、`bench/case1/README.md`、`src/`、`tests/`、`projects/`、`README.md`、`CHANGELOG.md`、`docs/`。
- 你的工作副本里没有 `.git`，也可能跑不了 `git`。跑不了就手推，并在 NOTES 里写明哪些是手推、没有机器核对过。合入时会有人用 `git merge-file` 逐条机器核对，对不上的会回到这张单上说明，不会悄悄改掉。
- 公开仓库：不写任何私人信息、本机路径、内部仓库或内部编号。
