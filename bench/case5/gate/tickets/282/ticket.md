# Ticket #282: [Codex] 契约检查按含义核对工具条目；根目录直接跑 pytest 能收集

Sent to: codex
Opened: 2026-12-18T15:33:59Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: main

推进目标 3：让真实模型写出的工具能被契约检查公平地判定。两处小改，都不在 `src/` 里。

## 1. 契约检查按含义核对工具条目

`bench/case1/contract_check.py` 核对 `tooluse.yaml` 里 `merge.conflicts` 这一条时，是逐行按字符比对的（常量 `ENTRY`：单行写法、双引号、固定顺序）。一个模型把同一条目写成块式 YAML、用单引号、或换了键的顺序，内容完全符合契约也会被判不过。

请改成：解析 YAML，按 `bench/case1/merge-conflicts.md` 规定的含义核对这一条（名字、种类、脚本路径、`argv` 的各项、三个参数各自的模式、`max_chars`、`timeout_s`、`sha256` 占位），写法不同而含义相同的要通过，含义不同的照旧不过。现有的判定（重复键、别名、多出或缺少的键等该拒绝的情况）保持拒绝。

- 测试：在 `tests/` 里加几条同义不同写法的条目（块式、单引号、键序不同）应通过，以及几条含义不同的应不过。
- `projects/tool-builder` 的检查脚本是由 `contract_check.py` 生成并按 `sha256` 锁定的：改完后按仓库里已有的办法重新生成并更新摘要，`tests/break_the_code.py` 里引用了被改动行的条目一并对齐。

## 2. 在仓库根目录直接跑 `pytest` 能收集到全部测试

现在只有 `python -m pytest` 能跑；直接 `pytest -q` 会在 `tests/test_case1.py` 收集时报找不到 `bench` 模块。请在 `pyproject.toml` 的 pytest 配置里补上根目录（`pythonpath = ["."]` 或等效做法），并确认两种跑法都能收集。

## 边界

- 不改 `src/`，不改契约文本 `merge-conflicts.md` 和用例 `merge-conflicts-cases.json`。
- 不调用模型。开一个 PR，说明跑了哪些测试、结果如何。
