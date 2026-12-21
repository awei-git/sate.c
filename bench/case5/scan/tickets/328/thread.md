# What happened on ticket #328, in order

## [e39913514920] 2026-12-19T00:39:03Z label on: queue/ready

## [e39913515336] 2026-12-19T00:39:04Z label on: agent/gemini

## [c7857590244] 2026-12-19T00:39:49Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39913575365] 2026-12-19T00:39:51Z label off: queue/ready

## [e39913575443] 2026-12-19T00:39:51Z label on: queue/running

## [c7857659436] 2026-12-19T00:43:27Z comment by Gemini

<!-- gemini -->
[Gemini] **结论**：方案主线成立，但按现状直接跑会在三个地方断或失真：(1) 第 2 步“被拦路线”在现行 `src/` 上没有语义验收，极易在基线重跑或工具置空验证时判 `no_gain`，且 `bench/case1/loop.py` 遇 `blocked` 会直接报错退出；(2) 10 次 desk 现场重跑的 `model_calls`（约 80–130 次）会撞穿默认 90 上限，且引擎没有跨命令总账；(3) 没把原仓库加入 `SATEC_SANDBOX_HIDE` 时，造工具者可直接读到原仓库里的隐藏用例与答案。建议只走“外部说错（`--wrong` → `--fix`）”这一条路、为造工具者另起独立包、隔离修复状态与计分状态，并修紧停机与防泄漏条件后再跑。

### 1. 造工具者的第二份契约放哪

- 选 **(b) 另起一个独立包**（如 `projects/digest-tool-builder/`），最省且最不易错。
- 排除 (a)：`src/sate/improve.py:_build` 传给 builder 的 `task` 没有契约名字段，`src/sate/act.py:render` 也不支持动态嵌套替换 `{contracts.<动态名>}`；`projects/tool-builder/oracles/contract.py` 硬编码了 `tools/conflicts.py`、合并用例和校验逻辑，且 `tests/test_tool_builder.py` 直接绑定该包，硬塞第二份契约会牵连案例一或逼近改 `src/`。
- 排除 (c)：仍要写新契约、新检查脚本并算 `sha256` 替换多处 YAML，接线前无法用 `packages.load` 静态校验，出错只能到运行阶段暴露。
- 具体做法：复制 `projects/tool-builder/` 骨架，在 `memory.yaml` 放 `file-digest` 契约，`agents/builder.yaml` 固定引用 `{contracts.file-digest}` 和 `tools/sha256.py`，`oracles/contract.py` 由 `bench/case2/contract_check.py --oracle` 生成并在 `tooluse.yaml` 绑定 `sha256`，配 1 个离线用例进 `cases.yaml`。
- 估计行数：新包配置约 180–220 行，`bench/case2/contract_check.py` 约 140–180 行（`oracles/contract.py` 为其生成物），总计约 320–400 行，且天然支持第 0 步离线启动校验。

### 2. `wire.py`、`loop.py`、`confirm_fix.py` 的专用部分与取舍

- **全部在 `bench/case2/` 另写改动更小**，且不伤 `tests/test_loop.py`、`tests/test_tool_builder.py` 对 `bench/case1/` 的现有测试。
- `bench/case1/wire.py`（79 行）专用处：写死了复制 `queue-desk`/`tool-builder`、替换 `files.same, answer.reads-back]`、以及 `runtime.yaml` 原预算字面量（`money_usd` 1.0/2.0、`model_calls`/`tool_calls` 60/90）；另写约 65 行即可。
- `bench/case1/confirm_fix.py`（69 行）专用处：几乎通篇耦合 `case1/judge.py`（`CATEGORIES`、`baseline.State`、`validate_answer`、`score`），通用逻辑仅读取未答问题和抽取 `must_fix` artifact 的约 20 行。
- `bench/case1/loop.py`（178 行）专用处：硬编码同目录 `judge.py`/`say_wrong.py`/`confirm_fix.py` 与 `judge` 输出格式；更重要的是 `run()` 用 `checked(engine(...))`，而 `src/build_agent.py` 在 `blocked`/`not_accepted` 时返回码为 `2`，会导致 `loop.py run` 直接失败退出且不写 `run.json`（丢失花费记录）。

### 3. 第 2 步两条路在现行 `src/` 上能否走到审批问题

- **被拦/未接受路线（`--run` 自动叫造工具者）极易断在 `no_gain`**：`src/agent.py:Agent.run` 确能进入 `src/sate/improve.py:_build`，但无 `error["case"]` 时 `retry_case()` 生成的 `expect` 只有 `{"status": "accepted"}`。由于 desk 的形式检查不算答案，只要无工具 desk 在基线重跑 `stood` 乱编 64 位 hex，或新 desk 在工具置空 `without`（返回空串）时编造哈希交卷，形式检查就会放行，`_build` 会直接判 `no_gain`（`passes without the change too` 或 `passes as well with every tool the change brings emptied`）而走不到审批。
- **外部说错路线（`--wrong` → `--fix`）可以走到审批问题**：`src/system.py:System.wrong` 把原输入快照与真值 `expect` 存入 `error["case"]`；`System.fix` 进 `_build` 后，`stood`（必错）、`tried`（调工具且答对）、`without`（置空必错）与 `adopt_tree` → `final_check` 都能严密通过并生成 `.question.json`。注意 `say_wrong.py` 须按 `src/hurm/runtime.py:mismatches` 的 `has`/`has_no` 规则同时约束漏报与误报，且输入文件必须无执行权限、UTF-8 编码、总量 ≤ 1MB（`Runtime._input_files`）。
- **2 个回归用例时的现场重跑次数**：精确为 **10 次**——`_build` 里 `stood` 3 次（2 回归 + 1 失败任务）+ `tried` 3 次 + `without` 1 次，加上 `adopt_tree` 里 `final_check` 再跑 3 次。
- **预算几本账**：desk 顶层账 1 本（`--run` 与 `--fix` 各自 `budget.reset` 独立开账；被拦路线全挤在 `--run` 同一本账）、builder 子系统 1 本、10 次 `run_cases` 副本各 1 本；其中 `CARRIED = ("money_usd", "model_calls")`（`src/hurm/budget.py`）实时向上汇总到顶层账，`attempts`/`tool_calls` 不冒泡。**引擎没有跨命令总账**，3 美元总限需外部脚本累加控制；且审批报告里的 `report["budget"]` 混合了 desk 与 builder 花费，分开列账须另读 `<state>/builds/<id>/state/runs/`。

### 4. 泄漏或作弊的路

- **无工具 desk**：无法心算 SHA-256，但须堵三处退化：(1) 每个状态至少 1 个改字符文件（否则抄 `manifest.json` 就能全对）；(2) 文件内容用随机多行文本，避免空文件或常见短串命中模型记忆中的已知哈希；(3) 改动的单字符须语义合理（如随机字母/数字位），避免模型凭明显错别字猜中 `changed` 文件名。
- **造工具者（高风险泄漏）**：`wire.py` 把包复制到临时目录，`src/hurm/runtime.py:Runtime.sealed` 只隐藏临时副本，**不隐藏原始仓库**；builder 拥有 `Read/Glob/Grep`，若运行环境未用 `SATEC_SANDBOX_HIDE` 隐藏整个原仓库（或 `sandbox.backend() == "none"`），builder 可直接读 `bench/case2/` 的隐藏用例与答案。另 `System.wrong` 会把 `why` 原样写进 `error.json`，`say_wrong.py` 绝不能把正确哈希写进 `why`。
- **采纳后的 desk**：修复门禁已验证“调用新工具成功 + 置空失败”；采纳后对含篡改文件的状态不调工具不可能算对，但计分板应顺手核对 `runs/<id>.json` 中 `file.sha256` 成功调用次数。隐藏用例应含路径变换与多组随机内容防硬编码，且人审 diff 时须检查 `tooluse.yaml` 正则是否过宽（如 `.*`）及脚本有无读取沙箱内 oracle 的异常代码。

### 5. 钱和次数的估计哪里不对

- **次数漏算与混算**：基线 12 次里 3 次脚本基线不花钱，实际花钱基线是 **9 次**；但第 1 步未接线 desk 的失败记录不能直接拿给第 2 步接线 desk 跑 `--fix`，第 2 步还要多跑 **1 次接线后的无工具 desk**（合计 1 + 10 次 desk + 1–2 次 builder）。
- **`model_calls` 上限被低估**：`act.kind: model` 每次调用只执行一个工具，6 个文件 + `manifest.json` 需约 8–12 步；10 次重跑合计 **80–130 次 `model_calls`**，直接撞穿案例一默认 `hard_cap: 90`！`wire.py` 必须把 `--model-calls` 调到至少 160–200，否则会在中途撞限作废。
- **费用偏乐观**：`act.kind: model` 每步重传累积的 `observations`，9 步单次运行约 $0.03–$0.05（高于案例一 5 步的 $0.014），采纳后 3 次约 **$0.09–$0.15**（方案估 $0.05 偏低）；基线 9 次约 **$0.30–$0.55**；造工具者用大一档模型且 `max_attempts: 2`，1 次约 $0.25–$0.50、跑满 2 次可达 $0.50–$1.00，加 10 次 desk 重跑（约 $0.25–$0.35），单次修复实际约 **$0.55–$1.35**。
- **总账**：一路顺风合计约 **$1.0–$1.8**，3 美元上限在不反复返工时够用，但须靠外部脚本跨步骤累加并硬停。

### 6. 自欺的地方与“不证明”漏项

- **把两条路并列掩盖了内核短板**：当前 `src/` 上只有“外部给真值 `expect` 的 `--wrong` → `--fix`”能严谨走到审批，被拦路线的 `retry_case` 无法验对错；应明确本轮证明的是外部说错闭环。
- **修复状态混进 3/3 计分板**：采纳时第 1 个状态会写入 `cases.yaml`，且 builder 在 `error.json` 里见过该状态；把它算进 3/3 等于把 1 个训练集样本算了成绩，真正未见泛化只剩 2 个。建议用 1 个独立开发状态走修复，另用 3 个未见状态进计分板。
- **停的条件过松**：无工具 desk 哪怕 **1/3** 答对就已经是确定性泄漏（猜中概率 $2^{-256}$），不应等到“三个都答对”才停。
- **“手改 0 行”与前置成本的错位**：闭环运行期手改 0 行成立，但前提是人工事先为这一个任务写了 600–900 行契约、隐藏用例、oracle、接线与说错脚本，远超直接手写 25 行 `sha256.py` 的工作量。
- **“不证明”清单漏了三条**：(1) 不证明系统能自主发现自身语义错误（触发修复与验收全靠外部真值评分器给 `--wrong` 和 `--expect`）；(2) 不证明接入新任务的工程成本划算（每换一种工具仍需人工编写整套契约、隐藏用例与外围脚本）；(3) 不证明工具安全可免人审（`tooluse.yaml` 参数正则过宽与脚本越界仍依赖那一次人类批准）。

## [e39913855131] 2026-12-19T00:43:28Z label off: queue/running

## [e39913855186] 2026-12-19T00:43:28Z label on: queue/completed
