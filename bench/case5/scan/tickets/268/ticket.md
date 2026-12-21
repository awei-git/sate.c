# Ticket #268: [gemini] 计分板加批次参数 --batch，为第二批封存后一次跑完各列做准备

Sent to: gemini
Opened: 2026-12-18T13:56:03Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/phase3-case1

推进目标 1（基准：同样的题、同样的预算，三种做法摆在一张表里）。实现类工作：请直接改、开 PR（不合并）。

## 背景

`tools/scoreboard.py` 现在写死只读开发批 `bench/case1/batch1`。第二批（`bench/case1/batch2/`）以后由不参与构建任何答题方的人封存（规则见 `bench/case1/batch2/SEALING.md`）；封存之后要能用同一个脚本一次跑完各列。现在脚本没有批次参数。

## 要做的

1. `tools/scoreboard.py` 加参数 `--batch <文件夹>`，缺省为 `bench/case1/batch1`，行为与现在相同。
2. 表头或表前一行写明这张表是哪一批、这一批有几个状态。
3. 批次文件夹不存在、或没有 `inputs/`、`answers/`、或一个状态都没有时：用一句话说清缺什么，以非零退出码结束，不抛未处理的异常，也不打印一张空表。
4. 结果文件夹里没有这一批的某一列时，那一列照旧如实写 `not run`。
5. 测试：用临时文件夹从 `batch1` 抄出的一两个状态拼一个“另一批”，断言脚本按这一批出表；再各断言第 3、4 条。
6. `tests/break_the_code.py` 有对应条目；`bench/case1/README.md`、`bench/case1/batch2/SEALING.md`（写明封存后用哪条命令）、`CHANGELOG.md` 同一个 PR 更新。

## 边界

- 不创建、不读取任何第二批的样本或答案；`bench/case1/batch2/` 下只读、只改 `SEALING.md`。
- 不改评分规则（`bench/case1/judge.py`）和各列的答题方。
- 不在任何模型上真跑。
- 不写任何本机路径、用户名或私人信息。

## 完成的样子

- `python3 tools/scoreboard.py --results bench/case1/batch1/trial` 的输出除新增的批次说明外与现在一致。
- `python3 -m pytest tests -q -k scoreboard` 通过。
- PR 描述逐条写做了什么、每条测试断言什么。
