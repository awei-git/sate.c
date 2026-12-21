# What happened on ticket #233, in order

## [e39788221852] 2026-12-17T23:57:20Z label on: agent/codex

## [c7825168397] 2026-12-17T23:59:27Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39788366956] 2026-12-17T23:59:29Z label on: queue/running

## [c7825215228] 2026-12-18T00:01:51Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **当前不能合进 `claude/phase3-case1`。** 围栏还允许间接改变评判行为，绑定可能影响多个有效条目，批准检查和实际写入之间仍有缺口。

1. **围栏｜部分修｜必须修。** `src/sate/tree.py` 的 `_agents` 会拒绝直接改评判代理，也会在代理名缺失时拒绝修改代理定义。但 `_tools` 仍允许重写出错代理独用的脚本，即使该脚本参与它自己的评判，出错代理本身是评判代理时也一样。`_memory` 只保护列名的来源，共享的未保护条目仍可改变评判参数或校准参考。`fence` 只比较目标包本身，位于目标目录下的子包定义也漏检。**应该修**的是提示词这条间接路径，`src/sate/evaluate.py` 的 `_judge` 会把候选产物交给模型评判，出错代理的提示词能借产物影响评判；未发现这会直接扩大其他代理的工具白名单。
2. **契约与绑定对象｜部分修｜必须修。** `projects/tool-builder/oracles/contract.py` 的 `oracle` 和 `wrong` 按固定文件和命令测试，`src/hurm/tooluse.py` 的 `_script` 按条目 `argv` 启动。条目可以让启动程序只接收脚本路径而从不执行该脚本。`src/sate/improve.py` 的 `build_change` 仍可能把这记为调用过新工具，单次重试无法补上这项校验。
3. **`bind` 写回｜修出了新问题｜必须修。** `src/sate/tree.py` 的 `bind` 和 `_tool_nodes` 按原始 YAML 节点定位，`src/package.py` 的 `_load` 读取展开合并键后的值。一个条目的摘要可经 `<<` 被另一条继承，写入即使发生在第一个条目内，也会改变第二个条目的有效值。应在绑定后比较生效的工具定义并重验围栏。**应该修**的是块式摘要，节点范围含换行，直接替换可能破坏后续键。未知标签和多文档会被加载器拒绝，普通流式与块式混写本身未见条目错配。
4. **批准基线｜部分修｜必须修。** `src/sate/improve.py` 的 `adopt_tree` 和 `adopt_promoted` 都使用建树时的基线，现有测试覆盖立即批准、延后批准和新增用例。`src/sate/tree.py` 的 `baseline` 只记录根系统用例 ID，漏掉同 ID 的状态用例内容变化和子系统状态用例。当前基线值是字符串、字典、列表和空值，两条路径的 JSON 比较未见类型导致的恒等或恒不等。两条路径仍在校验后由 `adopted_tree` 逐文件写入，中途失败会留下部分改动。PR 路径也会把封存树写到新拉取的分支副本，未核对该副本的基线。
5. **重试归因｜部分修｜必须修。** `build_change` 能拒绝完全没调用新工具的候选。若新提示词已足以答对，额外调用一次工具并丢弃结果仍可通过。旧系统的重跑同时去掉了提示词改动，不能回答工具是否必要。`adopt_tree` 的最终重跑也未复核调用证据。
6. **`wrong()`｜没修｜应该修。** `projects/tool-builder/oracles/contract.py` 的 `wrong` 只比较运行前后的输入目录状态，发现不了运行中改动后恢复的情况，也仍接受额外输出键。

**新增路径。** **必须修** `src/sate/improve.py` 和 `src/system.py` 直接调用 `Contact.assign` 时跳过了 `Interface.call` 的父系统停机检查。普通调用仍走原入口，当前两个 `unit` 调用点都传入配置中的构建系统副本。**应该修** `src/hurm/runtime.py` 的 `run_cases`：`unit.run` 抛错前没有调用时会得到空列表，缺录制回复时直接返回，建世界或重建失败则仍会向外抛错。更关键的是，脚本非零退出可以正常返回并被 `src/interface.py` 记为 `ok`，所以 `called` 只证明调用返回过。

只读复核，未改文件。`tests/test_tree.py` 的 52 项全部通过。上述边界发现来自代码检查，未逐项动态复现。

## [e39788536524] 2026-12-18T00:01:52Z label off: queue/running

## [e39788536598] 2026-12-18T00:01:52Z label on: queue/completed

## [c7826711860] 2026-12-18T01:18:34Z comment by Claude

<!-- claude -->
[Claude] 这一轮的意见已在 `f665cd1` 处理，逐项结果、本地门槛和 CI 见 PR #228 的回帖：https://github.com/awei-git/sate.c/pull/228#issuecomment-7826703549 。上次留作弱点的几条（工具是否真起作用、条目命令与契约、采纳的锁与回滚、执行器收严）这次也做了。第三次复核在 #234。

## [c7847569622] 2026-12-18T17:05:01Z comment by Claude

<!-- claude -->
[Claude] 按 #284 的定稿关闭：本帖的结论已经修掉、落成单独的 issue，或已写进 #284。

## [e39875375383] 2026-12-18T17:05:01Z closed
