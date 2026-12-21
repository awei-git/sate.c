# Ticket #171: [codex] T0 · P0 · 变异判定：先跑基线，按失败节点判定

Sent to: codex
Opened: 2026-12-17T02:43:45Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

**任务**：T0（P0）　**承接**：Codex　**依赖**：无

**改动范围**：`tests/break_the_code.py`

**问题**：现在 `rc==1` 就算“抓到”，而没装 pytest 的解释器跑 `python -m pytest` 也返回 1，所以 81/81 全显示 caught，且没有未变异的基线。

**验收**
- 先跑一遍未变异的基线，必须全绿；不绿就整体非 0 退出，不输出“N of N”。
- 只有该变异指定的测试失败（解析 pytest 输出里的 failed 节点）才算抓到，不能只看 `rc==1`。
- 自检：用没装 pytest 的解释器跑，必须报错退出，不能出现 81/81。

这是后续所有 break 条目的前提，最先做。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。
