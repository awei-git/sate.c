# Ticket #290: [Gemini] CI：PR 上只跑常规三项，破坏测试改到 main 推送之后

Sent to: gemini
Opened: 2026-12-18T17:04:12Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: main

改 CI 的工作流，让 PR 上的检查回到几分钟。推进的是三个目标共同的前提：改动能快速得到反馈。只动 `.github/workflows/` 下的文件，不动 `src/`、`bench/`、`projects/`、`tests/`。

## 现状

`.github/workflows/check.yml` 在 `push`、`pull_request`、`schedule` 三种事件上都跑同一套：`pytest`、破坏测试（`python tests/break_the_code.py`，约 15 分钟）、`check_sate`、`check_docs`、几个示例包的回放，另有一个 macOS 的 job。结果是 PR 上一次检查约 20 分钟；macOS 那一项有时分不到运行机，等 15 分钟后被取消，整次运行记成失败。

## 要改成

1. **PR 上**（`pull_request`）只跑：`pytest`、`tools/check_sate.py`、`tools/check_docs.py`，以及现有的示例包回放（它们本来就快）。不跑破坏测试。
2. **main 推送之后**（`push` 到 main）和**定时**（`schedule`）跑全套，包含破坏测试。
3. **macOS 那一项**：不让“分不到运行机被取消”把整次运行记成失败。可行的做法任选其一并在 PR 里说明理由：只在 main 推送和定时运行时跑；或者设 `continue-on-error`；或者拆成单独的工作流。以 Linux 的结果为准。
4. 文档里如果有哪一句说“每个 PR 都跑破坏测试”，改成与新做法一致（`README.md`、`CONTRIBUTING.md` 或 `docs/` 里，用 `grep` 找）。

## 做到什么算完

- 工作流文件是合法的 YAML，每个 job 的 `if:` 条件写对（用事件名判断）。
- PR 描述里列出：改前改后，PR 事件上各跑哪些步骤；main 推送上各跑哪些步骤。
- `python3 tools/check_docs.py` 0 个问题。

## 范围

- 不加新的检查种类，不删任何现有检查，只改“什么事件上跑哪些”。
- 不改任何检查脚本本身。

## 交回

开一个对 main 的 PR。只会审一轮。
