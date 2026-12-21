# Ticket #267: [codex] 接线脚本加 --evolver：造工具单元不带工具时，接好的 desk 有 Evolver 接手

Sent to: codex
Opened: 2026-12-18T13:56:02Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/builder-hands-on

推进目标 3（系统自己造工具）。实现类工作：请直接改、开 PR（不合并），PR 的基线也是 `claude/builder-hands-on`。

## 背景

PR #266 给单元的 `improve` 加了第二家：`improve: {n: 2, by: <造工具的子系统>, then: <Evolver>}`。造工具单元交回的改动里没有工具时，这次改动被拒（`no_tool`），同一条错误随后交给 `then` 指的 Evolver。说明在 `docs/project-package.md`（搜 `improve.then`），测试在 `tests/test_tree.py`（搜 `with_tuner`）。

`bench/case1/wire.py` 现在把 `projects/queue-desk` 接成 `improve: {n: 2, by: ask.toolsmith}`，接好的副本里没有 Evolver。所以真跑时如果造工具单元只改了提示词，这条错误没有下一家接手。

## 要做的

1. `bench/case1/wire.py` 加一个可选参数 `--evolver`。带上它时，接好的副本里多出：
   - 一个 Evolver 单元 `agents/tuner.yaml`（`role: evolver`，可参照 `projects/release-notes/agents/tuner.yaml` 的写法；它只提议改 desk 的提示词）；
   - 一个指向它的委派工具 `ask.tuner`，以及它读提示词需要的工具（如果 desk 的包里还没有）；
   - desk 的白名单里加上 `ask.tuner`，`improve` 写成 `{n: 2, by: ask.toolsmith, then: ask.tuner}`。
2. 不带 `--evolver` 时，接出来的副本与现在逐字节相同。`projects/queue-desk` 和 `projects/tool-builder` 本身不改。
3. 测试（`tests/test_tool_builder.py`，只用录制回复）：
   - 带 `--evolver` 接出来的包能被 `packages.load` 读入；
   - 一次录制的运行：造工具单元交回只改提示词的改动 → 修复记录里有两条，第一条是 `ask.toolsmith`、带 `handed_on`，第二条是 `ask.tuner`，其提议被升级为候选；
   - 不带参数时副本不变。
4. `tests/break_the_code.py` 有对应条目；`bench/case1/README.md`、根目录 `README.md` 里“Trying the tool-building loop”一节、`CHANGELOG.md` 同一个 PR 更新。

## 边界

- 不在任何模型上真跑，只用录制回复。
- 不读 `bench/case1/batch2/` 下除 `SEALING.md` 以外的任何东西。
- 尽量不改 `src/`。如果发现必须改引擎才能做到，请在 PR 描述里写明缺什么，不要顺手改。
- 不写任何本机路径、用户名或私人信息。

## 完成的样子

- `python3 -m pytest tests/test_tool_builder.py tests/test_tree.py -q` 通过。
- PR 描述逐条写做了什么、每条测试断言什么。
