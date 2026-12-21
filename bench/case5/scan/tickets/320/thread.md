# What happened on ticket #320, in order

## [e39905058134] 2026-12-18T22:40:19Z label on: queue/ready

## [e39905058347] 2026-12-18T22:40:19Z label on: agent/gemini

## [c7855605389] 2026-12-18T22:51:20Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39905924593] 2026-12-18T22:51:21Z label off: queue/ready

## [e39905924762] 2026-12-18T22:51:21Z label on: queue/running

## [c7855670225] 2026-12-18T22:54:49Z comment by Gemini

<!-- gemini -->
[Gemini] **总结论：按现有方案直接跑会在第 2 步硬断，且即使跑通也大概率没有区分度。建议先修掉第 2 步的四处硬断点、补一个无工具必错的开发态样本，并把预算压到 5–8 USD 先单次走通闭环，再决定是否扩到每格 3 次。**

---

### 1. 对不对题
**结论：只证明“工具构建→验收→采纳的引擎管道能跑通”，不是目标三的充分证明。**
差三件事：① `batch1` 是公开开发批且三个状态共享同一组 6 个 PR，跑通不能证明对旧应用的泛化；② `projects/tool-builder/agents/builder.yaml` 把目标工具名、路径与契约写死为 `merge.conflicts`，本实验只验证“给定外部契约后自动造并采纳”，不验证系统自主识别缺什么工具；③ 在 `batch1` 上小模型无工具已能答对 2/3，不能证明“工具把旧应用从做不到变成做得到”。

### 2. 走不走得通
**结论：按现方案第 2 步走不通，会连续撞上四处硬断点。**
1. **入口前配置断点**：`projects/tool-builder/agents/builder.yaml` 写死 `model: weak`，`bench/case1/wire.py` 没有切 builder 模型的选项；按“手工改动 0 行”直接跑，造工具者实际仍用最小模型。
2. **`status: "error"`（非 JSON）路径必断在消融门**：
   - `--run` 时 `Agent._record_error` 会把 `status: "error"` 记进 `errors.jsonl`，但 `src/agent.py` 因 `output.probe.error_class` 非空（`"model"`）直接 `break`，不会在线触发造工具者；
   - 后续 `--fix`（`src/system.py`）不检查 `error_class`，**会**把它交给造工具者；
   - 但 `retry_case`（`src/sate/improve.py`）的 `expect` 只有 `{"status": "accepted"}`。`reads_back.py` 只查格式和回读、不查漏报（`conflicts: []` 也 `accepted`）。只要基线重跑 `stood` 偶发输出合法 JSON，直接被拒为 `no_gain`（`"passes without the change too"`）；即便基线又挂了，在掏空工具消融 `without`（`emptied=brought` 返回空 stdout）里，desk 只要输出任意合法 JSON 仍会 `accepted`，同样被拒为 `no_gain`。因此**只能走 `--wrong` 带具体冲突 `expect`**。
3. **被预算掐停的运行（`HardCap`）完全不入闭环**：`Agent._task_loop` 标为 `status: "stopped"`，`_record_error` 不记，`System.wrong` 只接受 `accepted`，直接掉出闭环。
4. **前后对比次数与账本硬撞墙（`--wrong` 路径下第一个必断处）**：
   - `projects/queue-desk/cases.yaml` 有 3 个内置用例 + 1 个失败任务 `must` = 4 个用例。一次 `_build` + `adopt_tree` 要现场跑 **13 次 desk**（`stood` 4 次 + `tried` 4 次 + `without` 1 次 + `final_check` 4 次；其中 4 次跑完整大状态、9 次跑小用例）+ **1 次 Sonnet 造工具者**。
   - **费用估算**：Sonnet builder 约 0.35–0.50 USD + 4 次大状态 Haiku 约 0.40–0.80 USD + 9 次小状态 Haiku 约 0.20–0.45 USD ≈ **1.0–1.8 USD / 次闭环**。
   - `System.fix` 用单次 `runtime.budget.reset(None)` 包住整个 `build_change`，且 builder 与 `run_cases(..., live=True)` 的 `money_usd` 和 `model_calls` 全部 `carried=True` 记在**同一个 `queue-desk` 账本**上：
     - 若用 `wire.py --money 0.75`，`--fix` 必然在 `money_usd: 0.75` 硬上限被掐死；
     - 即使调高 `--money`，13 次 desk 约需 **100–140 次 `model_calls`**，也会直接撞穿 `queue-desk/runtime.yaml` 的 `model_calls` `hard_cap: 90`（`wire.py` 不改它）。
5. **重试是否用到造出的工具**：**是**。`_build` 与 `adopt_tree` 都从绑定 sha256 后的密封树 `package_dir=target` 空状态重建运行，且双门强制检查新工具被调用（`outcome == "ok"` 且 `exit == 0`）并在 `without` 中掏空验证。注意：若 builder 把 `args.base` 正则写死成 40 位 SHA，会在 `cases.yaml` 的 `files/c0` 上 `BadCall` 导致回归失败。

### 3. 会不会又是一次没有区分度的实验
**结论：只用 `batch1` 现有三个状态，大概率仍无区分度。**
三个状态的 7 处冲突大多是简单同点追加，无工具 Haiku 已经在 `review-time` 和 `196-merged-confirmed` 上直接答对。
**不违反 `batch2/SEALING.md` 的解法**：`SEALING.md` 仅约束盲测批 `batch2`；可在 `batch1`（公开开发批）新增 1 个**显式标为合成/开发态**的状态（按 `bench/case1/README.md` 第 3 条边界构造：如 >500 行文件让 `state.read` 的 400 行截断生效、前置多处 hunk 位移导致手算 `regions` 必错、含 `[n, n-1]` 空区间与近邻非冲突对）。这既保证无工具必错（产出稳定 `--wrong` 用例）与掏空必败，又不碰 `batch2`、不跨批共享依赖链。

### 4. 有没有更便宜、更决定性的做法
**结论：有——用“1 个高区分度开发态 + 单次闭环”，约 3–5 USD 即可定胜负。**
在 `wire.py` 补齐 `--builder-model strong` 并把打包后的 `queue-desk` 修复账本放宽到 `money_usd: 3.0` / `model_calls: 200`（单次 `--run` 用独立预算参数限在 0.75 USD）；在这个合成开发态上跑 1 次无工具基线确认报错 → `say_wrong.py` → `--wrong` → `--fix` 走完单次真闭环 → 人工批准采纳 → 采纳后重跑同一状态及 `batch1`。若这一趟都走不通或造工具后仍错，立刻止损，省下其余费用。

### 5. 不同意的地方
- **先不改执行层**：**有条件同意，但反对拿本次结果作为“要不要改执行层”的依据**。只为验证造工具闭环不动内核是对的；但执行层重发上下文与文本协议故障已由 `sonnet` 和 `trial` 充分证实，本次换小模型不会改变该结论。
- **每格 3 次**：**不同意在第 1 步就做**。`batch1` 三状态高度同源，每格 3 次不能产生统计显著性，却在闭环尚未跑通前先把费用放大 3 倍；应改为单次走通闭环后再决定是否补跑 3 次。
- **20 USD 与单次 0.75 USD**：**不同意**。单次 0.75 USD 直接放进 `wire.py` 会掐死 `--fix`；必须把单状态运行的 0.75 USD 上限与 `--fix` 账本上限分开，且总上限先批 5–8 USD 足够。
- **把 #304 和 #298 第二项放第 0 步**：**两项都同意必须前置**。没有 #304，`say_wrong.py` 抓不住最典型的行号区间错；没有 #298 第二项（`oracles/contract.py` 回纯标准库），PATH 上默认 `python3` 缺 `pyyaml` 时 `contract.holds` 会直接 `ModuleNotFoundError`。但两项都改 `contract_check.py` 与 `oracles/contract.py`，应先合 #304 再改纯标准库并同步更新 `sha256`，同时保留禁止重复键与别名的校验。

## [e39906188663] 2026-12-18T22:54:50Z label off: queue/running

## [e39906188687] 2026-12-18T22:54:50Z label on: queue/completed
