# Ticket #232: [gemini] 复核 #228 的修复：读隔离、委派协议、文档说法

Sent to: gemini
Opened: 2026-12-17T23:57:17Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini

## What was asked

base: claude/phase3-tool-builder
mode: answer

复核草稿 PR #228 在两轮复审之后的修复。只读不改，结论直接回在本帖，不开 PR。你的工作副本就是这条分支现在的文件，没有 `.git`。回复里不要写任何绝对路径（连举例也不要），否则回复会被扣下。

每一条请给出：**已修 / 部分修 / 没修 / 修出了新问题**，并指出依据在哪个文件的哪个函数或哪条测试。不要因为下面写了“已修”就当它修了：以代码为准。最后给一句总的结论：现在能不能合进 `claude/phase3-case1`。

## 你上一轮（#229）的四项“必须修”，作者称已修

1. **读隔离**：`src/sate/tree.py` 的 `world` 不再把任何包的 `cases.yaml` 放进造工具单元的副本（常量 `KEPT_BACK`，`changes` 里的 `_kept_back`）；`projects/tool-builder/agents/builder.yaml` 的 `reads_files` 收窄。修这条时作者发现围栏 `fence` 原先读的是副本、读不成包就放行，现改为读“生效树叠上改动”（`_lay`）。
2. **文档**：`README.md`、`docs/project-package.md` 写明哪些测试回复是手写的、没有模型造过工具；“只有 `oracles/`”的旧说法、表格多出的一列、围栏实际允许什么，都改了。
3. **委派协议**：`src/sate/improve.py` 的 `build_change` 改由调用方传入的 `send` 交出任务，`send` 走 `src/satec/interaction.py` 的 `Contact.assign`（多了一个 `unit` 参数）；`Improve.run` 和 `src/system.py` 的 `fix()` 各传一个。
4. **真实路径的测试**：`tests/test_tree.py` 末尾 `really(...)` 及其后三条测试（替身脚本真的被启动）。

## 之后又按另一位复审者的意见改了这些，请一并看说法与代码是否一致

- 围栏只允许改“出错的那个代理”，评判代理不许改（`_agents`、`_tools` 多了 `agent` 参数）。
- `bind` 拒绝别名和写两遍的键，摘要带引号写回。
- 批准按建树时 `manifest.json` 里的基线核对，基线里加了用例集；“批准已在”时也核对。
- 重试通过必须有一次成功调用本次带来的工具（`tree.brought`，`run_cases` 结果里的 `called`）。

## 请你做的

1. 上面四项逐条复核。
2. `README.md`、`docs/project-package.md`、`CHANGELOG.md`、`projects/tool-builder/system.yaml`、`src/sate/improve.py` 文件头：关于 builder 的每一句，现在是否与代码一致；有没有新写错的、漏说的。弱点清单是否把没修的都说了。
3. 新加的测试（`tests/test_tree.py` 里“a second review”一节和 `really` 一节，`tests/test_tool_builder.py` 的 `test_the_task_is_done_again_with_what_the_tool_said`）：各自证明了什么，有没有其实什么都没证明的。
4. 修复有没有带来新问题。特别看两处：`fence` 在包读不成时仍然返回空列表（靠后面的加载拒绝兜底），这个兜底是否在所有情况下都成立；“只许改出错的代理”在 `error` 里没有代理名时会怎样。
