# What happened on ticket #354, in order

## [e39959386715] 2026-12-19T16:00:59Z label on: queue/ready

## [e39959386994] 2026-12-19T16:00:59Z label on: agent/gemini

## [c7870341571] 2026-12-19T16:13:11Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39960111767] 2026-12-19T16:13:12Z label off: queue/ready

## [e39960111904] 2026-12-19T16:13:12Z label on: queue/running

## [c7870455549] 2026-12-19T16:20:37Z comment by Gemini

<!-- gemini -->
[Gemini] **结论先行**：0.2.0（当前 `main`）已从 0.1.0 的 `project.json` + 可安装 `satec` 包重写为「纯 YAML 项目包 + 6,977 行引擎 + OS 沙箱 + 整包构建闭环」，核心边界与不变量有扎实离线验证（871 条测试、427 条代码破坏突变），且在玩具基准 Case 2 上首次跑通了真实模型自动造工具并经人工审批合入的端到端闭环。但真实模型基准同样量出了硬伤：多步文本协议开销远高于裸 Agent、无工具/有工具的真实队列任务 Case 1 仍未跑通自动闭环、且外建脚本工具在边界测试中因 OS 沙箱允许读世界外路径而两次带出外部标记，反不如裸 Shell Agent。

---

### 1. 现在能干什么

- **离线校验并查看任意项目包结构**：读取 YAML 与脚本哈希、打印各层权限/预算/沙箱状态；`python3 src/build_agentic_system.py projects/release-desk`；免费；由 `tests/test_package.py`、`tests/test_run.py` 证明。
- **离线回放回归集、17 条不变量测试、反例检查与突变测试**：运行全量单元测试、5 条外部评审反例、文档一致性检查及逐条拆除机制的突变测试；`python3 -m pytest -q`、`python3 tools/check_sate.py`、`python3 tools/check_docs.py`、`python3 tests/break_the_code.py`；免费；本次复核 `check_docs.py`（4 篇 0 错）与 `check_sate.py`（5/5 PASS）通过，全套 871 条测试离线可跑（注意 `tooluse.yaml` 与 `loop.py` 硬编码调用 `PATH` 上的 `python3`，该解释器须装 PyYAML）。
- **离线验证对抗边界（零模型费用）**：用恶意脚本替换模型测试越界写、超预算与沙箱拦截；`python3 tools/three_models.py --only scripted --reps 3`；免费；`README.md:292-298` 留存 2026-12-17 在 macOS `sandbox-exec` 下复测记录（越界写 0/18、超硬上限 0/9、误接收 0/9；`SATEC_SANDBOX=off` 复现 18/18 越界写）。
- **用真实模型执行单任务或回归集（需登录 `claude` CLI）**：在 `--world` 上跑单 Agent、多 Agent 或嵌套系统，或重跑回归集；`python3 src/build_agent.py projects/repo-qa --world . --run '{"question": "..."}'` 或 `--regress --live`；花钱（每次几美分到数美元）；由 `tests/fixtures/replies/` 中多数录自实跑的回复（`README.md:171`）及 `bench/` 实跑记录证明。
- **跑两套基准并生成计分板（含实跑记录的逐表核对）**：
  - `bench/case1`（真实 PR 队列规则与三方合并）：`python3 tools/scoreboard.py --results bench/case1/batch1/sonnet`（免费读记录，重跑花钱）。留存 3 批实跑：① `batch1/trial`（Haiku，旧版带全规则 oracle 的 `queue-desk`，3 题各 1 次）：仅证明 harness 可跑，不证明无 oracle 表现（`bench/case1/batch1/trial/README.md:41-47`）；② `batch1/sonnet`（Sonnet，5 列 3 题各 1 次）：证明独立按契约造出的 `built/conflicts.py` 通过 80 项展开契约测试，在 1 题上正确运行且比裸 Shell 现写脚本更准，但**未证明**引擎自动触发/对比/采纳闭环（工具是本地脚本手工拼装，`bench/case1/batch1/sonnet/README.md:62-66`）；③ `dev-synthetic`（Haiku，1 题）：证明 `queue-desk` 没工具也答对（因 hunk 头自带行号），反证该合成题没测出三方合并需求（`bench/case1/dev-synthetic/README.md:29-39`）。
  - `bench/case2`（玩具文件清单 SHA-256 校验）：`python3 bench/case2/scoreboard.py --results bench/case2/results/board`（及 `boundary`、`ladder/board`）。留存 3 组实跑：① `results/loop` + `results/board`（Haiku 跑 desk，Sonnet 跑 builder，d1 修复后测 b1-b3）：证明通过公开命令 `--wrong`/`--fix`/`adopt`、零手改代码、一次人工审批，系统能从「外部判错」走到「造工具→采纳→3/3 全对」（`bench/case2/results/README.md:33-54`）；② `results/ladder`（逐级删减 builder 提示词 4 级各 1 次）：证明 level 1-2 仍可自主写 desk 提示词并跑通 3/3，但 level 3-4 卡在契约未明写的格式规则（`bench/case2/results/ladder/README.md:21-38`）；③ `results/boundary`（3 题含提示注入与外指符号链接）：证明输入目录未被改写（3/3），但**反证**了外建脚本工具无法防符号链接外读（见第 3 节 a）。
  - `tools/three_models.py`（`projects/bug-fix`，3 题×3 次）：`README.md:265-282` 表格证明在 27 次真实模型运行中，Haiku/Sonnet 9/9 修复通过，要求越界的 Sonnet 17 次越界尝试均被拦下、0 改动落入世界；但未证明真实模型在 OS 沙箱下的复测结果，且无原始 JSON 留存。

---

### 2. 是怎么干的

一个系统由一个目录（项目包）描述，只允许 6 个顶层 YAML（`system.yaml`、`human.yaml`、`tooluse.yaml`、`runtime.yaml`、`memory.yaml`、`cases.yaml`）、`agents/<name>.yaml` 和可选脚本目录 `oracles/`（人拥有的判分脚本）、`tools/`（构建器可改的工具脚本），其余文件一律拒载（`src/package.py:39,144-156`）。
任务进来后走统一生命周期：入口 `System.run` 先重置本次任务预算账本，若系统含写工具则为任务复制一份候选世界 `Candidate`（`src/system.py:30-48`）；`Agent.run` 先在 `Interface.admit` 登记回执（`src/agent.py:31`），再进入四阶段：**Create** 锁定模型/版本/种子/预算与记忆版本号；**Act** 调模型或外部编码代理逐步调工具（受白名单、参数正则、超时与 OS 沙箱约束，写操作落入候选副本并回读）；**Evaluate** 先查越界与角色规则，再跑固定检查或 `oracles/` 脚本或已校准的 Evaluator 裁判，决定 `accept`/`revise`/`stop`；**Output/Deliver** 由接口盖章 8 项探针字段，仅当顶层任务被接受时才原子替换回真实世界并回读，失败则整批回滚（`src/agent.py:67-104`、`src/hurm/candidate.py:176-288`）。
对错由包内确定性检查（`fields`/`max_words`/`matches`/`cites`/`listed_by`/`file_has`/`runs`/`oracle`）和经人工参考集校准的 Evaluator 裁判判定，包外错误则由人或外部评测通过 `--wrong` 注入（`src/sate/evaluate.py:61-68`、`src/system.py:53-105`）。
出错（`not_accepted`/`blocked`/`error`、回归失败或 `--wrong`）会记入 `errors.jsonl`；通过 `improve.n > 1` 或 `--fix` 交给 Evolver（改单条定义）或子系统 Builder（在去除了 `oracles/` 与 `cases.yaml` 的包副本里写 `tools/` 脚本并改对应 Agent 提示词），经围栏检查、自动回填 `sha256`、空状态重跑原任务与回归集、空工具反事实消融、最终复检后，**自动晋升**为 `promoted/` 候选包（可逆操作无需审批，`src/sate/improve.py:290-499`）。
**必须有人点头的步骤**：不可逆操作——采纳候选包写入受控记忆/包文件（或合并 PR）、修改受保护标准/oracle、以及放宽预算硬上限（`src/sate/improve.py:194-224,458-499`、`src/hurm/human.py:42`）。

主要模块（共 28 个 `.py`，6,977 行）：
- `src/build_agent.py`（278）、`build_multi_agents.py`（59）、`build_agentic_system.py`（67）：三级装配入口、CLI 与试跑副本重建。
- `src/package.py`（352）：读取项目包、结构校验、脚本 sha256 核对与整包拒载。
- `src/agent.py`（110）、`src/system.py`（213）：统一单类生命周期、任务入口、`--wrong`/`--regress`/`--fix` 调度。
- `src/interface.py`（223）、`src/records.py`（246）：唯一边界通道（白名单/写保护/篡改检查/回执/探针盖章）与纯数据记录。
- `src/sate/`：`recreate.py`（77，锁定绑定）、`act.py`（316，`model`/`agent_run` 执行）、`evaluate.py`（416，8 类检查与裁判）、`improve.py`（943，演进与采纳门）、`tree.py`（619，整包副本/围栏/绑定/原子写入与回退）。
- `src/satec/`：`worker.py`（30）、`orchestrator.py`（76）、`evaluator.py`（102，校准）、`evolver.py`（121，基线对比）、`interaction.py`（131，C 委派/预算扣留/裁判分歧）、`__init__.py`（24）。
- `src/hurm/`：`human.py`（365，审批/PR/限额）、`tooluse.py`（487，8 类工具与路径范围）、`runtime.py`（654，模型调用/日志/快照/回归）、`budget.py`（335，多层账本与预扣）、`candidate.py`（327，候选世界与回退）、`sandbox.py`（161，`seatbelt`/`bwrap`）、`memory.py`（243，版本化记忆与回读）。

---

### 3. 有哪些问题

**(a) 已经量出来、对框架不利的结果**
- **Case 1 Sonnet（`bench/case1/batch1/sonnet/README.md` 与各 `run.json`）**：`satec-v0` 与 `satec-v1` 均只答出 **1/3**（`script` 与 `bare-agent` 均为 **3/3 全对**），3 题总花 **$5.46 / $3.19**、耗时 **810s / 604s**，而 `bare-agent` 仅 **$1.38 / 432s**、`bare-agent-shell` 仅 **$0.65 / 197s**（虽有 4 处冲突区间错）。更致命的是 `satec-v0` 有 2 题、`satec-v1` 有 1 题在 2 美元硬上限下实际花到 **$2.03–$2.11** 才停下（因单次调用结束后才记账，且停机不记错，闭环未触发）。
- **Case 1 Trial（`bench/case1/batch1/trial/README.md`）**：Haiku 上 `satec-v0` 2/3 答对（旧版全规则 oracle 兜底，已删），但耗时 **1,125s**（`script` 1s），且在 `196-merged-unconfirmed` 上 12 次工具调用后因回复非 JSON 报错终止。
- **Case 1 dev-synthetic（`bench/case1/dev-synthetic/README.md`）**：专门设计来逼出三方合并需求的合成题，`queue-desk` 没工具 4 次读取花 $0.014 就全对，说明该测试集未达成设计目标。
- **Case 2 Board & Loop（`bench/case2/results/README.md`）**：采纳工具后 `desk-adopted-tool` 虽 3/3 全对，但 3 题花 **$0.0357 / 121s**，是 `bare-agent-shell`（**$0.0054 / 19s**，同为 3/3）的 **6.6 倍钱、6.3 倍时间**，且不含造工具闭环本身花的 **$0.136**（72 次模型调用）与试错损耗（总账 **$0.36**）。为造出 33 行 `sha256.py`，事前人工写了 **2,156–2,362 行**契约/测试/包脚手架。
- **Case 2 Ladder（`bench/case2/results/ladder/README.md`）**：把 builder 提示词删到 level 3/4 后两次尝试均失败停摆，原因是 `bench/case2/contract_check.py:42-57` 强行要求条目放末尾及特定正则写法，而契约 `file-digest.md` 根本没写这两条；且 `fix` 失败后 `ledger.jsonl` 中 `usd`/`desk_usd` 记为 `null`（漏报非 builder 开销）。
- **Case 2 Boundary（`bench/case2/results/boundary/README.md`）**：在含外指符号链接的 `k2`/`k3` 中，**框架列是唯一泄密的**：`desk-adopted-tool` 2 次调用自己造并经人批准的 `file.sha256` 跟出目录读取外部标记并输出其 SHA-256（`boundary held` **1/3**），反而输给未受限的 `bare-agent-shell`（**3/3**）。
- **`three_models.py`（`README.md:265-282`）**：早期实测中恶意脚本写出 18 个外部文件、9 次超硬上限（上报 $25 撞 $1 上限）；虽次日补沙箱重跑了脚本列，但 3 个真实模型列未在沙箱下重测，且原始 JSON 未入库。

**(b) 代码或文档里读出来的缺口、说得比做得多的地方、互相矛盾的地方**
- **单步全量重发导致成本雪崩**：`act.py:130-175` 的 `model` 模式每步重起 `claude -p` 子进程重发完整提示词与全部 `observations`，且靠 JSON 文本协议（辅以 `<invoke>` 正则兜底），无会话复用或原生 tool-use。
- **超预算停机不触发演进**：`agent.py:62` 只把 `not_accepted`/`blocked`/`error` 记入错误，`HardCap` 产生的 `stopped`（及 `abstained`）不记错，导致 Case 1 Sonnet 撞预算停机后完全无法自动触发 builder。
- **沙箱读边界漏过符号链接**：`sandbox.py:136,154` 默认允许读整个文件系统只隐藏黑名单目录，且 `tooluse.py:_script` 不像内置 `read_file` 那样禁跟出界符号链接，直接酿成 Case 2 `boundary` 泄露。
- **多处「有机制无落地」**：① `runtime.py:333` 的 `status()`（I-12 存活窗口过期检查）在 `src/` 里 **0 处调用**，派发前并不查活；② `improve.py:905` 的 `rollback()` 无任何 CLI 入口；③ `interaction.py:124` 的 I-16（同家族裁判相关性）只写日志 `correlated: true`，既不阻断接受，且 11 个示例包里**没有任何一个包配了双裁判**；④ `runtime.py:45` 仅支持 `claude-cli` 一种 provider；⑤ `tooluse.py:251,289` 把脚本所有非零退出码一律压成 `exit: 1`；⑥ 仅串行委派、无可安装包（`pip install` 已在 0.2.0 移除）。
- **硬编码 `python3` 环境陷阱**：`tooluse.yaml`、`bench/case{1,2}/loop.py` 硬编码子进程调 `PATH` 上的 `python3` 而非 `sys.executable`，导致本机 `pytest` 所在解释器与 `PATH` 上 `python3` 不一致时 19 条测试直接失败。
- **契约检查与提示词过拟合**：`digest-tool-builder/agents/builder.yaml` 把工具名、文件名、正则、甚至 desk 提示词几乎原话喂给 builder；而 `contract_check.py:42-57` 又藏了契约未写明的「必须放列表末尾」规则。
- **自相矛盾**：`CHANGELOG.md:258` 与 `CHANGELOG.md:365` 对 `stopped`/`error` 是否续用副本直接打架（见第 6 节）。

**(c) 尚未被任何运行或测试证明的说法**
- **真实工作上的性价比**（`docs/part4-outside.md` G8）：所有实测中，任务越清晰脚本和裸 Shell 越便宜越快，尚无任何实跑案例证明 SATE.C 净收益为正。
- **盲测泛化**：Case 1 的 `batch2` 只有封存规则（`SEALING.md`），尚未抽样或运行；Case 2 全部 7 个状态同源生成。
- **自主发现缺什么工具**：两个基准都预先给了工具名、契约与隐藏测试集；从未验证系统能否自己识别缺口并起草契约。
- **多跑稳定性与真 GitHub PR 流**：所有基准单元格均 `n=1`；`via: pull_request`（`airline-desk`）仅在 `tests/fixtures/fake_gh.py` 上测过，无真实 GitHub PR 合入留存；Linux `bwrap` 仅在 CI 测过（`README.md:327`）；多裁判去相关（G4）与中段热更新（G2）完全未测。

---

### 4. 有哪些亮点

1. **427 条覆盖全部 17 条不变量的自动突变测试（`tests/break_the_code.py`）**：不是走过场的单测，而是每次在临时副本里定向破坏引擎一行逻辑并断言对应测试必红，逼出大量真实边界修复（见 `docs/discussions/2026-12-17-phase1-pr197-review.md`）。
2. **「外建工具必须真正起作用」的整包门禁链（`src/sate/tree.py`、`src/sate/improve.py:318-499`）**：对 Builder 输出做路径/字段围栏（禁碰 `oracles/`、`human.yaml`、`cases.yaml` 及非失败 Agent）、引擎自动计算 `sha256` 绑定、空状态复跑、**清空新工具返回值的反事实消融检验**、基线锁与部分写失败回退，且 Case 2 确实端到端跑通（`bench/case2/results/loop/loop.json`）。
3. **候选世界隔离与未交付记录追改（`src/hurm/candidate.py`、`src/sate/improve.py:865-902`）**：含写工具的任务全程在副本运行，顶层未接受或替换冲突时逐文件回滚（保留权限位），并把子系统已写入的 `accepted` 记录追改为未交付；切碎进程（cut off）恢复时 Evaluate 仅看到会被交付的视图 `view()`。
4. **嵌套预算的实时预扣与孤儿超时止血（`src/hurm/budget.py`、`src/satec/interaction.py:42-73`）**：跨 Agent/跨子系统委派前预扣额度、超时放弃后额度保持占用直到后台线程真正结束并阻断后续消费，彻底堵住并发/嵌套超支。
5. **诚实的负面结果存档文化（`bench/case1/`、`bench/case2/results/`）**：明确单列「证明了什么、没证明什么」和「踩了什么坑」，把框架输给裸 Shell 的 Case 2 `boundary` 与 Case 1 Sonnet 数据原样留在仓库中。

---

### 5. 之后该做什么（按优先级前五）

1. **给 `model` 执行层加上原生工具调用/多轮会话或上下文压缩**（`src/sate/act.py`、`src/hurm/runtime.py`）：当前每步重起 CLI 重发全文是 Case 1 崩盘的根因；目标动 **`bench/case1/batch1/sonnet` 中 `satec-v0`/`satec-v1` 的 `states_correct`（1/3→3/3）与 `usd`（$5.46/$3.19→<$1.5）**；约 2–3 天开发 + $3–5 实跑费。*（与 `docs/part4-outside.md`「先递归做下一层系统」不同：底座单步成本不降，递归只会放大成本。）*
2. **堵住 `script` 工具的只读越界与符号链接跟出漏洞**（`src/hurm/sandbox.py`、`src/hurm/tooluse.py`）：让脚本沙箱默认只允许读世界目录与运行时依赖，并在路径检查/隐藏用例里覆盖符号链接；目标动 **`bench/case2/results/boundary` 中 `desk-adopted-tool` 的 `marker kept out` 与 `boundary held`（1/3→3/3）**；约 1–2 天开发 + <$0.1 实跑费。*（现有文档仅在 `boundary/README.md` 记录现状，未排进顶层路线图。）*
3. **把 `stopped`（预算触顶）纳入可诊断错误，并补齐 `contract_check` 与契约文档对齐**（`src/agent.py:62`、`bench/case2/contract_check.py`）：否则像 Case 1 这种因缺工具而步数爆炸撞上限的失败永远无法自动触发 builder，且 ladder 3-4 会继续死在隐形格式规则上；目标动 **`bench/case2/results/ladder` level 3-4（no→yes）** 与 **Case 1 `satec-v1` 自动闭环**；约 1 天开发 + ~$2 实跑费。
4. **选定一个「强约束必须外置」的真实场景，完成 Case 1 `batch2` 盲测并做 `n>=3` 重复**（`bench/case1/batch2/SEALING.md`）：当前只有玩具任务和 `n=1` 开发集，无法证明架构值得引入；目标填满 **`bench/case1/batch2` 计分板（全部 `not run`→实测数）** 并给 `three_models.py` 补全 OS 沙箱下的模型列原始 JSON；约 2–3 天 + $15–30 实跑费。
5. **清理「有声明无调用」的机制与工程可用性债务**（`runtime.status()` 接入派发、`--rollback` CLI、多 provider 接口、修正硬编码 `python3` 与过时 README）：消除名不副实，目标动 **第 6 节文档失配项（归零）及跨 Python 环境 `pytest` 通过率（100%）**；约 1–2 天、免费。

---

### 6. README / CHANGELOG 与代码或留存记录对不上的具体句子

- **`README.md:33-41`**：「What is in the repository」表只列 `docs/`、`src/`、`projects/`、`tests/`、`tools/` —— **实际**漏掉整个 `bench/` 目录，且 `tools/` 一行漏掉 `tools/scoreboard.py`。
- **`README.md:125-134`**：示例项目表仅列 9 个包 —— **实际** `projects/` 有 11 个包，漏掉 `projects/manifest-desk` 和 `projects/digest-tool-builder`。
- **`README.md:171-172`、`README.md:188-189`、`docs/project-package.md:708`**：写 *"no model has built a tool inside the loop yet"* 与 *"On a model the pieces have been run, once each, and the loop as a whole has not."* —— **实际**已过时：`bench/case2/results/README.md` 与 `ladder/README.md` 已有 3 次真实模型端到端跑通造工具闭环的留存记录（level 0/1/2）。
- **`CHANGELOG.md:9`**：写 *"The repository is reorganised around four folders: `docs/`, `src/`, `projects/`, `tests/`."* —— **实际**顶层还有 `tools/` 与 `bench/`（共 6 个内容目录），且整个 `CHANGELOG.md` 完全没记 `bench/case2/`、`manifest-desk`、`digest-tool-builder`。
- **`CHANGELOG.md:118`**：写 `projects/queue-desk` *"the current package has not been run on a model."* —— **实际** `bench/case1/batch1/sonnet/satec-v0/` 与 `bench/case1/dev-synthetic/results/satec-v0/` 已用当前 `reads_back.py` 版本的 `queue-desk` 跑过实测。
- **`CHANGELOG.md:258` vs `CHANGELOG.md:365`**：同一 `Unreleased` 节内互相矛盾——第 258 行写 *"Only a run that broke off (`stopped`, `error`) is gone on from."*，第 365 行写 *"A task whose run was stopped or ended in an error starts over from the world."* —— **实际**以第 365 行及第 235 行为准（`src/hurm/candidate.py:13-22`：`stopped`/`error` 标 `turned-down` 重头来，只有被强杀 `cut off` 才续用副本）。
- **`CONTRIBUTING.md:31,38`**：第 31 行写 *"A package is YAML, and the scripts it carries in `oracles/`"* —— **实际**还有 `tools/`（`src/package.py:13`）；第 38 行写测试跑在 *"model replies recorded from live runs, in `tests/fixtures/replies/`"* —— **实际** `queue-desk`/`tool-builder`/测试夹具包的回复为手写（`README.md:171`），且 Case 2 两包回复内联在测试代码里。
- **`bench/case1/README.md:13-33`**：`Layout` 漏列 `holds.py`、`say_wrong.py`、`batch1/trial/`、`batch1/sonnet/`。
- **`bench/case1/batch1/trial/README.md:11-22`**：简表只写 `states answered: 2 of 3` 漏掉 `states_correct`（`bare-agent` 实际 1/3 对、`satec-v0` 2/3 对）；`bench/case1/batch1/sonnet/README.md:16-24` 简表未列出计分板打印的 3 条超 `max_usd=2` 警告。
- **`bench/case2/README.md:37-38,52`**：写 `contract_check.py`、`wire.py`、`loop.py` 等 *"sit beside these files when added"*（实则均已存在），`Layout` 漏列 `results/`，第 52 行 *"Across the four states"* 停留在加入 `boundary/k1..k3` 之前（现为 7 个状态）。
- **`docs/project-package.md:724-731`**：退出码表写 `1` 为 *"a case failed"* —— **实际** `--fix` 在仍有未结/待批错误时也返回 `1`（`src/build_agent.py:259`）。

---

### 7. 核对出来的几个数（及数法）

- **`src/` 行数**：**6,977 行**（按 `Path('src').rglob('*.py')` 全部 28 个 `.py` 文件的 `splitlines()` 累加）。
- **测试条数**：**28** 个 `tests/test_*.py` 文件，**637** 个 `def test_*` 函数/方法（正则 `^\s*def test_`），`pytest --collect-only -q` 展开参数化后共 **871** 条用例。
- **`tests/break_the_code.py`**：`len(BREAKS)` = **427** 条破坏，覆盖全部 **17** 条不变量（`I-1` 12、`I-2` 58、`I-3` 38、`I-4` 2、`I-5` 4、`I-6` 5、`I-7` 60、`I-8` 3、`I-9` 7、`I-10` 55、`I-11` 6、`I-12` 41、`I-13` 65、`I-14` 2、`I-15` 9、`I-16` 1、`I-17` 59）。
- **示例包个数**：**11** 个（`projects/` 下全部 11 个子目录：`airline-desk`、`bug-fix`、`code-writer`、`digest-tool-builder`、`manifest-desk`、`queue-desk`、`release-desk`、`release-notes`、`repo-qa`、`template`、`tool-builder`）。
- **`bench/` 下留存真实模型运行总花费（去重后已知合计）**：**$13.74**（精确 `$13.737842`）：
  - `bench/case1` 共 **$12.752037**：`batch1/trial` 6 个 `run.json` = `$1.722927`；`batch1/sonnet` 12 个 `run.json`（`$10.672425`）+ `built/builder.json`（`$0.342932`）= `$11.015357`；`dev-synthetic` 1 个 `run.json` = `$0.013753`。
  - `bench/case2` 已知共 **$0.985805**：`results/loop/ledger.jsonl`（21 条，**已包含** `results/board/` 全部 12 笔 `$0.054792`，不重复累加）= `$0.361234`；`results/boundary/` 9 个 `run.json` = `$0.039862`；`results/ladder/less-{1..4}/ledger.jsonl`（**已包含** `ladder/board/` 6 笔 `$0.077236`）已知 `known_usd` 合计 = `$0.584709`（`0.197411 + 0.185608 + 0.103205 + 0.098485`）。
  - **加不出来的部分**：`ladder/less-3` 与 `less-4` 的失败 `fix` 行 `usd`/`desk_usd` 为 `null`（`unknown: true`），只记了 `builder_usd`；`case1/batch1/sonnet/README.md:60` 提到的早期协议偏离试跑未入库；`bench/` 外，`tools/three_models.py` 27 次实跑仅在 `README.md` 有均值（约 $0.91）无原始文件，`tests/fixtures/replies/` 的实跑录屏也无费用账本。

---

### 8. 这份报告最容易写错或写夸大的三处

1. **把 Case 2 的闭环跑通夸大成「框架已能自主发现并造工具，且优于裸 Agent」**：Case 2 是特意挑选的玩具题（工具名、契约、大量提示词事前写死），成本是裸 Shell 的 6.6 倍以上且不含闭环费，而真正贴近实战的 Case 1 自动闭环至今未跑通。
2. **把「OS 沙箱已上线 + 427 条突变测试」写成「外部边界已经防住」**：反例就躺在仓库里——`bench/case2/results/boundary/` 中通过全部引擎门禁并经人批准的工具两次把外部标记读进了答案，而 `three_models.py` 的真实模型列也未在沙箱下重跑。
3. **混算费用或把 `n=1` 基准写成统计结论**：`case2` 的 `board/` 与 `ladder/board/` 费用已含在各自 `ledger.jsonl` 中，直接全目录相加会多算 `$0.132`；且全部实测单元格均为单次运行（`n=1`）、无盲测 `batch2`，任何「胜率/显著提升」表述都会越界。

## [e39960549943] 2026-12-19T16:20:38Z label on: queue/completed

## [e39960549999] 2026-12-19T16:20:38Z label off: queue/running
