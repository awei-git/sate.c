# Ticket #276: [codex] 评判的结论变成改动要过的检查：expect 能说“列表里有/没有这样一项”，case 1 的评判能产出 --expect

Sent to: codex
Opened: 2026-12-18T14:51:02Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/outside-says-wrong

推进目标 3（系统自己造工具）。实现类工作：请直接改、开 PR（不合并），PR 的基线也是 `claude/outside-says-wrong`。

## 背景

PR #275 加了 `--wrong RUN --why TEXT --expect JSON`：外面说一次被接受的运行答错了，记成错误；带 `--expect` 时，这道任务作为用例随错误一起走，Evolver 或造工具单元的改动要过这条用例（见 `docs/project-package.md` 里 “Said wrong from outside” 一段，和 `tests/test_said_wrong.py`）。

现在有一处限制：用例的 `expect` 由 `src/hurm/runtime.py` 的 `mismatches` 比较，对象按“部分”读，列表却要整体相等。`bench/case1/judge.py` 的评判是按语义比的：冲突按 `between` 和 `path` 对，`regions` 只要求重叠；建议按任务对。所以评判发现“漏了一处冲突”或“某个任务的建议错了”，写不成一条 `--expect`：desk 的答案里别的项和它自己写的 `regions` 稍有不同，整张列表就不相等。结果是真实的 desk 即使被评判说错，也没有一条造工具单元的改动能被约束到的检查。

## 要做的

1. `mismatches` 增加对列表的两种读法，只在“期望是一个只含这两个键的对象、实际值是列表”时生效，别的情况行为不变：
   - `{"has": [<部分>, ...]}`：每个部分，实际列表里至少有一项“持有”它（部分按现在对象的读法比：只比它写出的键）。
   - `{"has_no": [<部分>, ...]}`：实际列表里没有任何一项持有其中任何一个部分。
   两个键可以同时出现。键名如果你有更合适的可以换，但请在 PR 说明里讲理由，并保持“对象仍按部分读、标量和普通列表仍要相等”。
2. 不相符时的说明要说出是哪个部分没有找到或不该出现，格式和现有的 `"<路径>: expected ..., got ..."` 一致，便于人读。
3. `bench/case1/` 加一个小脚本（建议名 `say_wrong.py`），用法：`python3 bench/case1/say_wrong.py <inputs/state> <answers/state.json> <output.json>`。它调用 `judge.py` 的评判；答案没有问题时什么都不输出、退出 0；有问题时在标准输出打印一个 JSON 对象 `{"why": "...", "expect": {...}}`，可以直接交给 `--wrong`：
   - 漏掉的冲突 → `artifact.conflicts` 的 `has`，每项只写 `between` 和 `path`；
   - 不存在的冲突 → `artifact.conflicts` 的 `has_no`；
   - 建议错了或缺了的任务 → `artifact.advice` 的 `has`，每项写 `issue` 和正确的 `advice`；
   - `why` 用一两句话说出各类问题的数量，不抄答案。
4. 测试（只用录制回复）：
   - `mismatches` 两种读法各自的成立与不成立，以及“别的情况行为不变”（已有用例的 `expect` 不受影响）。
   - `tests/test_tool_builder.py` 里已有 `said_wrong(...)` 这个搭建函数：加一条测试，desk 的答案漏了冲突，用 `say_wrong.py` 产出的 `expect`（而不是手写整张列表）去 `system.wrong(...)`，之后和 `test_an_answer_said_wrong_from_outside_gets_the_tool_built` 一样走到“等人批准”。
   - `say_wrong.py` 对一个正确答案不输出；对漏冲突、多冲突、建议错各一例。
5. `tests/break_the_code.py` 有对应条目；`docs/project-package.md`（“Said wrong from outside” 里那句 “A judge whose word is not one exact output cannot be given this way yet” 以及讲用例 `expect` 的地方）、`bench/case1/README.md`（“When the desk is accepted and wrong” 一节的第一条限制）、`CHANGELOG.md` 同一个 PR 更新。

## 边界

- 不在任何模型上真跑，只用录制回复。
- 不读 `bench/case1/batch2/` 下除 `SEALING.md` 以外的任何东西。`say_wrong.py` 的说明里写明只用于开发批：期望会成为包里的用例。
- `src/` 里只改 `src/hurm/runtime.py` 的 `mismatches`（以及读用例形状时必须跟着改的地方）。发现还必须改别处时，在 PR 说明里写明缺什么，不要顺手改。
- 不写任何本机路径、用户名或私人信息。

## 完成的样子

PR 说明里写：改了什么、每条新测试断言什么、`python3 -m pytest tests/test_said_wrong.py tests/test_tool_builder.py tests/test_case1.py` 的结果、推进的是目标 3。
