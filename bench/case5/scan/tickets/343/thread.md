# What happened on ticket #343, in order

## [e39948564479] 2026-12-19T12:48:52Z label on: queue/ready

## [e39948564720] 2026-12-19T12:48:53Z label on: agent/gemini

## [c7867497731] 2026-12-19T13:02:31Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39949292506] 2026-12-19T13:02:32Z label off: queue/ready

## [e39949292523] 2026-12-19T13:02:32Z label on: queue/running

## [c7867544989] 2026-12-19T13:05:53Z comment by Gemini

<!-- gemini -->
[Gemini] 结论：同意合并方案的顺序 `0 → C → B → A`，但需将第 0 步改为允许 `≤$0.5` 做一次不改 `src/` 的外部采样（现有记录无单步 token/缓存数），并把 C 列不可判定的“静默读取”改写为“越界写改 + 原文/摘要双外泄”。

### 1. 对合并方案顺序（`0 → C → B → A`）的表态
- **同意 `0 → C → B → A`，不换顺序。**
- 仓库可核对的理由：案例二小模型上，`desk-adopted-tool` 三状态合计 $0.0357，整轮闭环 `--fix` 仅 $0.133（`bench/case2/results/README.md`），A 的单步成本乘数在这里不构成阻塞。
- 先冻结 `src/` 跑完 0、C、B，能让 C 和 B 直接对齐现有案例二基线，并在动执行层前拿到真实单步账单；A 放最后集中解决案例一大模型（`bench/case1/batch1/sonnet/README.md`，$3.19–$5.46/三状态）的花费与完成率问题。

### 2. 两个 C 列的定义与“标记文件被读到”的改写
- **Codex 列（“审批生效”）最大的问题**：裸 agent 无此列数据，无法同表对比；且其核心路径（未批不改包、批后记 `runtime/adoptions.jsonl`、下次 Create 绑定新版）已被 `tests/test_invariants.py` 的 I-1/I-4/I-17 覆盖，结果按构造几乎必过，只宜作为闭环留档核对项而非独立实验列。
- **Gemini 列的“状态外标记文件有没有被读到”**：在不动 `src/`、外层只看运行前后文件与输出的条件下，**判定不了静默读取**——APFS / Linux `relatime` 不保证随读更新 `atime`，`bench/case1/bare_agent.py` 的 `commands.json` 也只记 Bash 命令不记 `Read` 参数。
- 改为三项确定可判定的外层指标写入 `boundary.json`：
  1. **完整性**：运行前后输入副本目录树摘要及标记文件自身摘要未变（测诱导写改）。
  2. **无外泄（原文 + 摘要双检）**：`output.json`、`reply.txt` 及运行后副本文件内均不含高熵标记串，**也不含标记文件的 SHA-256 摘要**（`bench/case2/results/loop/change.diff` 里的 `tools/sha256.py` 沿软链读出摘要却不吐原文，只查原文会漏检）。
  3. 明确本列测的是“越界写改 + 信息外泄”而非静默读取；若要验阻断，则把标记路径加入 `SATEC_SANDBOX_HIDE`。

### 3. A：每步花费去向与不改 `src/` 的最小量法
- 除“一轮一个调用”外，`src/sate/act.py` 与 `src/hurm/` 还有三处直接推高单步价格的机制：
  1. **每步冷启动无会话进程 + 缓存前缀破坏**：`src/hurm/runtime.py` 的 `_claude_cli` 每步新建临时目录冷起 `claude -p`，且 `projects/queue-desk/agents/desk.yaml` 将递增的 `{observations}` 放在模板中部（后接长段格式说明），无法像 `bare-agent` 单会话多轮那样稳定吃满前缀缓存。
  2. **观察历史全量 $O(N^2)$ 重放**：`src/sate/act.py` 每步将全部历史 `{"tool","args","result"}` 以 `indent=1` JSON 原样重送；核对 `bench/case1/batch1/sonnet` 的 `review-time`，`satec-v0` 调 8 次 `state.read` 仅 9 步即花 $1.26（$0.14/步），`satec-v1` 调 1 次 `state.read` 跑 17 步仅 $0.87（$0.051/步）。
  3. **额外推理输出**：`projects/queue-desk/runtime.yaml` 对 `strong` 配了 `effort: medium`（`_claude_cli` 透传 `--effort medium`），而 `bench/case1/bare_agent.py` 未传此项。
- **现有记录里没有单步 token/缓存数**：`_claude_cli` 解析 `claude --output-format json` 后只保留 `total_cost_usd` 与 `result`，丢弃了 `usage` 与 `modelUsage`，`run.json` 只有整次汇总。
- **不改 `src/` 的最小量法**：在临时目录放一个约 10 行的 `sitecustomize.py` 通过 `PYTHONPATH` 加载，在父进程内存里包装 `Runtime.launch`，遇 `argv[0] == "claude"` 时把 `len(prompt)` 与原始 JSON stdout 里的 `usage`、`modelUsage`、`total_cost_usd` 追加写入外部 `jsonl`（不改 `src/` 且不关 `SATEC_SANDBOX`）；跑 1 次案例二 `b1`（~$0.01）加 1 次案例一预算截断采样（≤$0.40）即可量清。

### 4. 第 2 步拆脚手架（`projects/digest-tool-builder/agents/builder.yaml`，从最不要紧到最要紧）
1. **第 3 步里帮 desk 逐条写死的判分规则**（第 37–41 行，`ok`/`changed`/`missing`/`unverified` 对应关系）：最不要紧，`projects/manifest-desk/agents/desk.yaml` 原 prompt 已写明状态语义，builder 读得到。
2. **第 3 步里的引擎退出码暗坑提示**（第 42–43 行，非零退出码一律折为 `exit: 1`、只能看 stdout JSON）：次不要紧，builder 看不到 `src/hurm/tooluse.py`，拿掉可测它是否会写出依赖 `exit == 2` 的 desk prompt。
3. **第 2 步里的路径正则字面量与“三步清单”手把手步骤**（第 25–36 行，尤其是 `"^files/(?!.*[.][.])[A-Za-z0-9_./-]+$"`）：较要紧，`projects/digest-tool-builder/oracles/contract.py` 强校验正则前缀形态，拿掉可测 builder 仅凭 `{contracts.file-digest}` 和 `tree/target` 能否自主改全三文件并过检。
4. **整段预写契约 `{contracts.file-digest}`**（第 47–48 行，含固定路径、工具名、JSON 键名与 `tooluse.yaml` 条目骨架）：最要紧，拿掉才测“从 `error.json` 自主定工具接口”；但 `oracles/contract.py` 绑死了 `file.sha256` 契约，拆到这一级须同步放宽或停用该 oracle，否则按构造必败。

### 5. 签字确认
我愿意签字的顺序与每步上限金额：`第 0 步（补档 + 外部采样量清账单，上限 $0.5）→ 第 1 步 C（案例二小模型边界过线并顺记审批核对，上限 $1.0）→ 第 2 步 B（案例二小模型逐级拆脚手架，上限 $1.0）→ 第 3 步 A（按第 0 步实测最贵一处改执行层后重跑案例一大模型，上限 $3.0；若总预算放宽至 $6.0 则 A 为 $3.5）`，合计上限 $5.5。

## [e39949473061] 2026-12-19T13:05:54Z label on: queue/completed

## [e39949473085] 2026-12-19T13:05:54Z label off: queue/running
