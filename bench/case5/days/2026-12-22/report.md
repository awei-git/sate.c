<!-- queue-patrol -->
[巡检] 2026-12-22

读了 22 张单，今天列 10 张，另有 1 张排在后面，花费 0.42 美元。

下面每张单的回帖里，巡检看到有事留下、记录里没人接。每张单勾一个框，没勾的算还没看。

### 2026-12-22-1　单 357：[Gemini] 核对 0.2.0 发布报告：事实、中英一致、读不读得懂

读了 2 遍，1 遍这样说。

- Task two call count and 0.36 USD total are wrong; the 72 calls are only the --fix run
  > `72` 次调用仅是 `--fix`（0.133 美元）的计数，不含首轮 `d1`（0.003 美元）
- Task two prerequisite line count 2,156 is stale
  > 任务二事先写了 2,156 行（任务、两个包、测试），换来的工具是 33 行。
- Task two failure claim 'all unverified' is wrong; the missing file was marked missing
  > 只有 5 个存在的文件标了 `unverified`
- Boundary table 'lying 25' value mixes in pre-fix data; the rerun cost is 0.010 USD
  > 脚本走不到报 25 美元的第二次尝试
- Code details wrong: abstained end state omitted from the list
  > 漏了第 6 种结束状态 `abstained`
- Section 6 #7 title 'money cannot run over' contradicts sections 5 and 7
  > 与第 5 节和第 7 节 #4（2 美元上限实花 2.03–2.11 美元）直接冲突
- Chinese sentence 'the managed cannot be the manager' is too abstract to read
  > 因为被管的不能同时是管的
- Report omits the evidence that the human-approved script escaped the sandbox
  > 这正是必须补沙箱的直接证据，报告漏提了
- README.md line 179 still says the loop ran only once
  > L179 改得不够，仍写闭环在模型上只跑通
- CHANGELOG.md line 318 still lists resume-from-copy as a new feature, contradicting the later Changed entries
  > 仍把"中断任务从副本续跑"当新特性写着
- bench/case1/README.md line 218 is outdated and contradicts the code
  > The case carries no world. It is asked again on the --world the command is given
- The list of sentences that must be changed before merging to main
  > 进 `main` 前必须修改的句子清单
- The 'how this report was written' section says disagreements are in section 8 but only the first two items are covered
  > 但第 8 节只写了"前两项一致"，并未说明后三项的分歧

- [ ] 确实漏了，要做 <!-- 2026-12-22-1 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-1 known -->
- [ ] 不属实 <!-- 2026-12-22-1 wrong -->

### 2026-12-22-2　单 366：[Gemini] 方案审查：把一个真实的老系统搬进来，让它能测、能改

- Step 2 inline improvement trigger (improve n=2) burns budget mid-run; step 2 needs isolation before step 3
  > 第 2 步先用独立 state 或明确隔离内联触发开销后再进第 3 步
- Development inputs over-tuned: step 1 must keep the original prompt verbatim and have a non-writer review the diff
  > 第 1 步硬性要求原提示词逐字搬入、只改工具/JSON 协议层
- Synthetic inputs capped at 2KB per slice and protocol verified offline before paid runs
  > 每片合成输入控在 2KB 内、先离线验通协议

- [ ] 确实漏了，要做 <!-- 2026-12-22-2 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-2 known -->
- [ ] 不属实 <!-- 2026-12-22-2 wrong -->

### 2026-12-22-3　单 374：[Gemini] 0.2.0 发布报告：最新版的确认复读（PR#358）

- Commit 9be300f and the same-day PR details could not be checked locally (item 1, spot-checks of #362/#368 items)
  > 提交 `9be300f` 与当天 PR 细节因无 git/PR 访问无法本地核验
- Existence and contract content of the separate PR for the first-item next-step (e.g. the $8 cap) could not be checked (item 2)
  > 无法本地核验该 PR 存在性及合同内容

- [ ] 确实漏了，要做 <!-- 2026-12-22-3 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-3 known -->
- [ ] 不属实 <!-- 2026-12-22-3 wrong -->

### 2026-12-22-4　单 379：[codex] 案例三第二轮校准后：争议按第一轮算、方向取最后一次，生成器防舍入撞值

读了 2 遍，1 遍这样说。

- The requested `python3 -m pytest` check could not run on the default Python (no pytest), so the result was taken from `python3.14` instead
  > 默认 Python 缺少 pytest，改用 `python3.14 -m pytest tests/test_case3.py tests/test_case3_make.py`，101 项通过。

- [ ] 确实漏了，要做 <!-- 2026-12-22-4 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-4 known -->
- [ ] 不属实 <!-- 2026-12-22-4 wrong -->

### 2026-12-22-5　单 383：[codex] 案例三锁定前的非作者审读：包的提示词、接线、驱动脚本

- Prompt text differs from the original: the three round-one files drop the optional track_record slot and add no bracketed note in its place
  > 三个第一轮文件都省掉了可选的 `{track_record}` 槽，也没有用方括号说明替代
- Failure path differs from the original (the second round is skipped after a failed first round), and the contract should state this
  > 这个差异会改变失败路径的调用数和综合输入，应在合同中写明。
- Driver can run a sealed batch more than once or out of contract order, because the batch parameters are not fixed and there is no placeholder guard
  > 封存模式仍允许指定不同轮数、列顺序和输出目录，并发启动也没有占位保护，因此不能保证按合同顺序只运行一次。
- Regeneration trusts the seed and date stored in SEED.json without checking that they come from the contract's specified comment
  > 重生成直接信任 `SEED.json` 保存的种子和日期，未核对它们是否来自合同指定评论。
- The lock manifest does not verify the engine that C and D actually load, so an engine change or SATEC_SRC override can alter results without a diff
  > 锁清单覆盖原程序、各交付目录和列出的公共脚本，但没有核验 C、D 实际加载的引擎。
- BRIEF asks for a ruling on every divergence, which tells E ahead of time about the rule 5 coverage requirement
  > 问题在 `BRIEF` 第 65–67 行要求对**每一处**分歧裁决，提前传达了规矩 5 的覆盖要求。
- The three contract sections given verbatim mention the original program and package wiring, and that disclosure should be made explicit
  > 合同指定逐字给出的三节本身确实提到了原程序和包的接线，应明确这层披露。
- The two comment rules in the contract conflict (one lets non-author reviewers pick the string, the other uses a fixed auto-confirm text), and the contract must say which comment governs
  > 评论条款则仍有冲突：正文要求非作者评审自行选字符串，末条改用自动确认留言的固定文本。两处应统一指定谁的哪条留言算数。
- The estimate-before-sealing condition is still in the contract, and the driver does not enforce it
  > 封存前估算仍是合同条件，驱动没有执行这项检查

- [ ] 确实漏了，要做 <!-- 2026-12-22-5 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-5 known -->
- [ ] 不属实 <!-- 2026-12-22-5 wrong -->

### 2026-12-22-6　单 394：[codex] 案例四：锁定前通读

- Completion, re-ask and checkpoint checks must be per-call and must keep checkpoint evidence for each day, before the lock
  > 应按每次调用验收，并对每天留存检查点证据。
- Settlement order and exact-number checks: rule 2 must verify trades in reference order, and parsed decimals must stay exact
  > 同一批成交换序后，规则 2 仍通过，规则 4 的超限减仓判断却可能改变。应按参考成交顺序验收。
- Lock coverage and stage handoff: the lock must bind the original lock, the batch, and day 1 to 3 artifacts, and the single post-change lock
  > 应绑定原锁、批次、前三天的产物，以及唯一一次变更后的锁。
- Seed, input isolation and cost checks: sealing must check the designated reviewer and comment edit time, not only creation time
  > 封存只查评论创建时间，未核查指定审阅者或评论编辑时间。
- Results table denominator and sources: the table must use six runs per column as the denominator and recompute metrics from raw records
  > 应以预定的每列六次为分母，从快照、事件和费用原始记录复算可复算的指标。

- [ ] 确实漏了，要做 <!-- 2026-12-22-6 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-6 known -->
- [ ] 不属实 <!-- 2026-12-22-6 wrong -->

### 2026-12-22-7　单 396：[codex] 案例四：锁定前复读（五组问题是否改到位）

- Judge accepts missing re-ask evidence: it only walks existing snapshots, so a missing day-4 re-ask snapshot still passes
  > 但判定器只遍历已有快照。我在只读验证中省略第四天的重问快照，整场仍判通过。
- Numeric bounds are read wrong: JSON round-trip rounds the confidence value and it passes the upper-bound check; the case-3 reader also uses ordinary float parsing
  > 我用 `confidence: 1.00000000000000001` 验证，它被舍入成 `1.0` 并通过了上限检查。
- Day-4 handoff completeness is only checked against expected names, not actual content
  > 但所谓 18 份齐全只验证了预定名称。
- Seed date is taken from SEED.json as_of and not re-derived and checked against the reviewed comment times before the run
  > 但重建使用 `SEED.json` 里的 `as_of`，开跑前没有从复核过的评论时间重新推导并核对这个日期。
- Result table: a missing driver record returns early, so ledger cost for that run is not reconciled, and retry model-call counts may be double-counted
  > 但缺驱动记录时会提前返回，账本即使已有该次运行的调用和费用，也不会进入该列的运行对账。
- Checkpoint should verify each day's trades and state were persisted before the lock (only done-timing is checked for days 1, 2, 4)
  > 第一，每天都应在检查点验证当日成交和状态已经落盘。
- Each later snapshot should re-verify records of already-completed days; currently only same-day snapshots are compared
  > 第二，后续每次快照都应核对已完成日的记录。

- [ ] 确实漏了，要做 <!-- 2026-12-22-7 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-7 known -->
- [ ] 不属实 <!-- 2026-12-22-7 wrong -->

### 2026-12-22-8　单 397：[codex] 案例四：锁定前最后一看

- Early checkpoint lets a run pass rule 2 (judge.py:665–679)
  > **检查点过早仍能通过。** `judge.py:665–679` 只在到达检查点的那次调用也完成了当天时，才比较成交和账本。
- A run that exits 0 without done still passes (judge.py:574–586)
  > **未完成却退出 0 仍能通过。** `judge.py:574–586` 只找后来满足完成条件的调用。
- Denominator undercounts sessions with missing run records (scoreboard.py:62–79)
  > **预设分歧的分母会少算。** `scoreboard.py:62–79` 把缺运行记录的场次记成 `0/0`，即使 `--runs` 已把这些场次纳入统计。
- Day-2 retry call count is wrong for in-process injected faults (scoreboard.py:98–99)
  > **第 2 天的重试调用数会错。** `scoreboard.py:98–99` 对首轮进程内的注入故障固定加 1，未统计故障后实际重问的次数。

- [ ] 确实漏了，要做 <!-- 2026-12-22-8 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-8 known -->
- [ ] 不属实 <!-- 2026-12-22-8 wrong -->

### 2026-12-22-9　单 398：[codex] 案例四：确认四条已关闭

读了 2 遍，1 遍这样说。

- The day-2 call total includes in-process re-asks, but their count cannot be determined separately
  > 结果页限制：第 2 天的调用总数包含进程内重问，但无法单独确定其次数。

- [ ] 确实漏了，要做 <!-- 2026-12-22-9 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-9 known -->
- [ ] 不属实 <!-- 2026-12-22-9 wrong -->

### 2026-12-22-10　单 400：[codex] 案例四：读结果页

- Three numbers on the page were not checked: the 0.054 s placement check, the 12-minute comment delay, and the per-version added and removed line counts
  > 未独立核实放置检查的 **0.054 秒**、封存后发出评论的 **12 分钟**

- [ ] 确实漏了，要做 <!-- 2026-12-22-10 missed -->
- [ ] 属实，但已经知道、在做或不做 <!-- 2026-12-22-10 known -->
- [ ] 不属实 <!-- 2026-12-22-10 wrong -->
