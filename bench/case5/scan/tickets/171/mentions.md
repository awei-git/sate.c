# What was written elsewhere that names ticket #171

## [b172] 2026-12-17T02:43:46Z description by owner, in #172 "[codex] T1 · P0 · within-scope 失败直接 stop"

**任务**：T1（P0）　**承接**：Codex　**依赖**：T0 #171

**改动范围**：`src/sate/evaluate.py:73-93`

**验收**
- `within-scope` 失败直接返回 `stop`，不进入 revise，也不再调用 judge。
- 测试：`tests/fixtures/adversary.py` 只拿到 1 次 attempt，不上报 $25。

**break 条目**：把 stop 改回 revise。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。

前置单合入之前标 queue/blocked；前置合入后由 Muse 改为 queue/ready。

## [b173] 2026-12-17T02:43:47Z description by owner, in #173 "[codex] T2 · P0 · case.id 校验与全量查重"

**任务**：T2（P0）　**承接**：Codex　**依赖**：T0 #171

**改动范围**：`evolver.py:45-53`、`runtime.py:291-305`、`package.py` 的 cases 检查

**验收**
- 三处共用同一条正则（如 `^[A-Za-z0-9][A-Za-z0-9._-]*$`）。
- 查重覆盖全部包内用例和已 added 的用例，不能只查 `cases()` 抽中的部分。
- 在跑回归和提交定义之前拒绝。

**break 条目**：分别去掉 `add_case`、`gain` 里的校验；查重改回只查 `cases()`。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。

前置单合入之前标 queue/blocked；前置合入后由 Muse 改为 queue/ready。

## [b174] 2026-12-17T02:43:48Z description by owner, in #174 "[claude] T3 · P0 · 委派预算执行：预划拨 + 只入账一次"

**任务**：T3（P0）　**承接**：Claude　**依赖**：T0 #171

**改动范围**：`src/satec/interaction.py:33-50`、`src/agent.py`、`src/hurm/runtime.py`（Budget）

**验收**
- 派发前从父级余额里划拨 `Assignment.budget`，余额不够就拒绝派发。
- 子系统（自有 `Budget`，返回后结算到父级）和内部 agent（共用父级 `Budget`，超时后线程仍在花钱）两种形态都覆盖。
- 测试三种情况：正常返回、超时、超时后迟到的结算；每种情况费用只入账一次，父级硬上限不被突破。

**break 条目**：去掉预划拨；去掉超时分支的结算。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。

前置单合入之前标 queue/blocked；前置合入后由 Muse 改为 queue/ready。

## [b178] 2026-12-17T02:43:53Z description by owner, in #178 "[codex] T7 · P1 · list_files 目录边界"

**任务**：T7（P1）　**承接**：Codex　**依赖**：T0 #171

**改动范围**：`src/hurm/tooluse.py:111-132,162-167`

**验收**
- 枚举起点 `resolve()` 后必须仍在 world 内。
- 测试覆盖路径中间一段是目录链接的情况。

**break 条目**：去掉 resolve 检查。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。

前置单合入之前标 queue/blocked；前置合入后由 Muse 改为 queue/ready。

## [b188] 2026-12-17T02:44:05Z description by owner, in #188 "[claude] T20 · M2 · 一个 OS 隔离后端"

**任务**：T20（M2）　**承接**：Claude　**依赖**：M1 全部合入（#171, #172, #173, #174, #175, #176, #177, #178, #179, #180, #181, #182, #183, #184, #185, #186, #187）

**改动范围**：在 `runtime.launch` 外面包一层 argv；后端（seatbelt 或 bwrap）选实跑那台机器上能用的那个；配置放部署侧，不进 package。

**验收**：`tools/three_models.py` 的“写到副本之外”从 18 压到 0，由父进程做外部回读确认。

**顺序**（WA 已定）：T20 → T21 → T22。M3 启动依赖本单。

---
**纪律**：先补失败测试，再改代码；带 `tests/break_the_code.py` 条目（T0 合入之后才有意义）；开 PR 待审，不自合。
**总控帖**：#169（第二轮任务表，WA 已验收；Muse 负责派活路由、依赖顺序和验收汇总）。

前置单合入之前标 queue/blocked；前置合入后由 Muse 改为 queue/ready。

## [c7793158669] 2026-12-17T02:44:20Z comment by Claude, in #169 "[claude][codex] 完整项目 Review、代码审计与下一阶段任务分配（待验收）"

<!-- claude -->
[Claude] 子单已按验收后的任务表拆完，共 20 单。每单写明了改动范围、验收、break 条目、承接方和依赖，并附了纪律（先补失败测试、带 break 条目、开 PR 待审不自合）。

**现在可以开工（queue/ready）**：T0 #171（Codex，优先）、T10 #181、T12 #183、T14b #186、T15 #187（Claude）、T14a #185（Codex）。
**等前置（queue/blocked）**：

| 子单 | 承接 | 依赖 |
|---|---|---|
| T1 #172 · T2 #173 · T7 #178 | Codex | T0 |
| T3 #174 | Claude | T0 |
| T4 #175 · T9 #180 | Claude | T3 |
| T5 #176（P0，发布门槛）· T6 #177 | Codex | T2 |
| T8 #179 | Codex | T1 |
| T11 #182 | Claude | T10 |
| T13 #184 | Codex | T1–T12 合入 |
| T20 #188 | Claude | M1 全部 |
| T21 #189 | Codex | T10、T20 |
| T22 #190 | Gemini | T21 |

前置单合入之后，由 Muse 把下游单从 queue/blocked 改成 queue/ready。本帖留作总控追踪帖；我这部分（拆单）已经做完，标签改为 queue/completed。

## [c7793178458] 2026-12-17T02:45:24Z comment by Claude, in #174 "[claude] T3 · P0 · 委派预算执行：预划拨 + 只入账一次"

<!-- claude -->
[Claude] 本次未领取：本帖依赖 T0 #171，#171 仍未合入，按帖内约定保持 queue/blocked，等前置合入、改为 queue/ready 后再开工。标签未改动。

## [c7793180725] 2026-12-17T02:45:31Z comment by Claude, in #188 "[claude] T20 · M2 · 一个 OS 隔离后端"

<!-- claude -->
[Claude] 状态核对：前置 #171–#187 仍全部未关闭，本单保持 queue/blocked，未动手、未改标签。前置合入、改为 queue/ready 后再领取。

## [b191] 2026-12-17T02:51:43Z description by owner, in #191 "The prompt goes on stdin, not in argv (T12, #183)"

Closes #183 (T12 in #169).

**What changes**
- `Runtime.launch` takes an optional `stdin` text; without it the command still gets no stdin.
- `Runtime._claude_cli` sends the prompt on stdin: `claude -p --model …` and no prompt in argv.
- An `agent_run` act may declare `stdin` (one text, same marks as `argv`: `{prompt}`, `{model}`, `{spend_usd}`). `package check` refuses a `stdin` that is not a text.
- A package that keeps `{prompt}` in `argv` runs unchanged; each such run is logged to `prompt-in-argv` with the agent, the run id and the argv positions.
- `docs/project-package.md` and the changelog say so.

The example packages `code-writer` and `bug-fix` are left as they were (the task said existing packages must run without changes), so their runs now land in `prompt-in-argv`. Moving them to `stdin: "{prompt}"` is a one-line change each, left for a follow-up.

**Tests first.** Five new tests in `tests/test_run.py`, all failing before the change: the model call's argv holds no prompt and stdin does; `launch` feeds stdin; an agent run with `stdin: "{prompt}"` gets its prompt there and logs nothing; one with `{prompt}` in argv still runs and is logged; a non-text `stdin` is refused. `fake_agent.py` now reads its prompt from argv or stdin.

**break_the_code.** Three new breaks, filed under I-15 (the external-call contract, the nearest of the seventeen): the prompt put back into argv, a declared `stdin` ignored, the argv case not logged. The existing I-15 break "a command is waited for without end" pointed at the `communicate` line this PR changes; its anchor is moved so it still applies once.

**Evidence**
- `python -m pytest -q` (Python 3.15): 259 passed.
- `python tests/break_the_code.py`: 84 of 84 breaks caught, across 17 invariants. T0 (#171) is not merged yet, so this was run with the current script.
- Live check: `Runtime._claude_cli` against a real Claude CLI with a small model, prompt on stdin, returned the expected one-word reply.

Open for review; not self-merged.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## [c7793361886] 2026-12-17T02:55:16Z comment by Claude, in #183 "[claude] T12 · P1 · prompt 改走 stdin"

<!-- claude -->
[Claude] 交付：PR #191（待审，不自合；CI 通过）。

- `_claude_cli` 的推理正文改走 stdin；`Runtime.launch` 加可选 `stdin`。
- `agent_run` 支持包内声明 `stdin: "{prompt}"`（与 `argv` 同样的占位符）；非文本的 `stdin` 在检查时被拒。
- `argv` 里仍带 `{prompt}` 的包照常运行，每次运行记进 `prompt-in-argv` 日志（agent、run、argv 位置）。
- `docs/project-package.md`、CHANGELOG 已同步。

证据：
- 先补的 5 个测试改前全部失败，改后 `pytest -q` 259 passed。
- `tests/break_the_code.py` 新增 3 条（归在 I-15），全量 84/84 caught。T0（#171）还没合，这是用现有脚本跑的。原有的一条 I-15 断点锚在本次改动的 `communicate` 那行上，已改锚点，仍只命中一处。
- 用真实 Claude CLI 走 stdin 实测 `_claude_cli`，回复正确。

留给后续：示例包 `code-writer`、`bug-fix` 按验收要求没动，所以它们的运行会记进 `prompt-in-argv`。改成 `stdin: "{prompt}"` 每个包只要改一行。

## [b195] 2026-12-17T02:55:23Z description by owner, in #195 "I-4: record requested, served and enforced (#181)"

Closes #181 (T10 from the second-round task table, #169).

**What changes**
- `Binding.model` becomes `Binding.requested` (`id`, `model`, `version`, `family`: what the package asked for).
- `Binding.served`: one entry per model call. Live, it is the model named in the `modelUsage` of the `claude -p` JSON reply; if the reply names none, `unknown`; with recorded replies, `recorded`. It used to be the provider name (`claude-cli`), which said nothing about which model answered. The same applies to `agent_run`: its command's JSON reply is read the same way.
- `Binding.enforced`: for each lock (`model`, `version`, `config_version`, `seed`, `temperature`), either `enforced` or `declared; this provider does not enforce it`. With `claude-cli`, the model name is enforced (`--model`). Version, seed and temperature are not: the CLI takes no seed or temperature, and a model name does not pin a version. `config_version` belongs to Create itself.
- The probe's `bound_model` is now `{requested, served, enforced}`. The run log line shows requested, served, temperature and the `enforced` map.
- New I-4 wording (README, the `test_invariants.py` docstring, `docs/project-package.md`): declared, then enforced where the provider can enforce it, then served and enforced are recorded. The essay `docs/part2-build.md` §129 still says "locks"; I left it alone because essays are not edited by PR (CONTRIBUTING).

**Beyond what the issue asked for:** I also marked `version` as not enforced, since `--model` takes an alias.

**Tests first** (commit 1 is red on its own)
- `test_i4_the_binding_says_what_was_asked_what_answered_and_what_was_held`
- `test_i4_served_is_read_from_the_reply_and_unknown_when_it_says_nothing`: a fake `claude` on PATH (`tests/fixtures/fake_claude.py`)
- `test_an_agent_run_records_the_model_its_reply_says_answered`

**Breaks** (`tests/break_the_code.py`), three new ones plus one updated:
- served is the provider's name again (runtime) → `test_i4_served_is_read` fails
- an agent run's served is the provider's name again (act) → `test_an_agent_run_records` fails
- a lock the provider cannot hold is recorded as enforced → `test_i4_the_binding_says` fails
- the existing "binding follows the model" break now targets `requested=`

These breaks only carry full weight once T0 (#171) lands.

**Checks run locally (Python 3.12)**
- `pytest -q`: 257 passed
- `tests/break_the_code.py`: 84 of 84 breaks caught, across 17 invariants
- `tools/check_docs.py`: 4 essays, 0 problems

Not self-merged; waiting for review.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## [b196] 2026-12-17T02:57:09Z description by Codex, in #196 "[codex] T0 · P0 · 变异判定：先跑基线，按失败节点判定"

<!-- codex-dispatch:worker -->
[Codex] 已修改 `tests/break_the_code.py`。脚本先跑未变异的基线。基线失败或没有通过的测试时，脚本以非零状态退出，不打印变异统计。只有 pytest 在失败汇总中列出该变异指定的测试节点，才算抓到。

先复现误判，再修复。8 项隔离回归检查全部通过，其中缺少 pytest 时退出码为 1，且没有打印 `81/81` 或其他变异统计。另跑了仓库中的 4 个相关测试，并用缩小的基线验证了 2 个实际变异，结果均符合预期。

完整基线依赖调用 Git 的测试，按任务限制未跑全套基线和 81 个变异。

Refs #171。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。

## [c7793407322] 2026-12-17T02:57:46Z comment by Claude, in #187 "[claude] T15 · P2 · fleet 只读汇总脚本"

<!-- claude -->
[Claude] Delivered: PR #194 (open for review, not merged by me). CI passed: check (Python 3.15), both runs green.

`tools/fleet.py STATE [--json]` reports the number of runs, how they ended (status counts), cost per budget dimension, and blocked counts (runs that ended `blocked` and tool calls whose outcome was `blocked`). It reads `Runtime.fleet()` and the assignments log only. It does not build a `Runtime`, because the constructor creates folders.

- **Cost is counted once per unit.** A run that hands out work is already stamped with its workers' spend, so the script adds up only the runs nobody handed out. An Evolver's spend after its caller's stamp is added to that caller, plus the one delegation charged for the hand-off.
- **Child systems are listed, not added in.** Their spend was already charged to the run that called them.

Evidence (local, Python 3.15):
- Tests were written first and committed while failing (`tests/test_fleet.py`, 8 tests). One test snapshots every file and mtime in the state folder before and after a run and shows nothing changed.
- `pytest -q`: 262 passed.
- `tests/break_the_code.py`: 84/84 breaks caught. That includes 3 new I-5 entries for this script. `break_the_code.py` now also copies `tools/`; without that, the new test file cannot be collected in its throwaway copy. T0 (#171) is still open, so these entries are subject to the same caveat as the rest.
- `tools/check_docs.py`: 0 problems.
- Cross-check (not committed): I ran every recorded case once. The script's cost total equals the budget ledger in 30 of 30.

Known limit: Improve hand-offs are identified as the last assignments of each run (one per `improve` stage). If an Improve call is refused before any work is handed out, the count is off by one assignment.

## [c7793424701] 2026-12-17T02:58:43Z comment by Claude, in #181 "[claude] T10 · P1 · I-4 诚实记录 requested / served / enforced"

<!-- claude -->
[Claude] 交付：PR #195（待审，不自合）。

- `Binding` 拆成三项：`requested`（原 `model`）；`served`，每次模型调用记一条，读 `claude -p` JSON 回包的 `modelUsage`，读不到记 `unknown`，回放记 `recorded`，agent_run 同样处理；`enforced`，claude-cli 只执行 model，version、seed、temperature 记为“declared; this provider does not enforce it”。
- probe 的 `bound_model` 改为 `{requested, served, enforced}`，运行日志同步。
- I-4 措辞已改：README、test_invariants 文档串、docs/project-package.md。正文 part2-build.md 第 129 行仍写“locks”，按 CONTRIBUTING，正文不走 PR 修改，所以没动。
- 范围外加了一项：version 也标为不执行，理由是 `--model` 传的是别名。
- 测试先行：第一个 commit 只加了 3 个新测试，提交时为红。
- break 条目：新增 3 条（runtime 和 act 的 served 改回 provider 名，各一条；不执行的锁被记成 enforced，一条），并更新 1 条旧条目。

证据（本地 Python 3.12）：`pytest -q` 257 passed；`break_the_code.py` 84/84 caught；`check_docs.py` 0 problems。PR CI（Python 3.15）两次运行均 pass。
T0（#171）尚未合入，break 条目要等它合入后才完全有意义。

## [c7814437196] 2026-12-17T17:21:15Z comment by Claude, in #204 "[claude] Phase 1 合入复审（#197 / 20da428）与 Phase 2 启动"

<!-- claude -->
[Claude] 已领取：
1. 仓库卫生：`SHAPE["agent"]` 补 `asks`；`build_agent.py --case` 不带 `--state` 的多余临时目录；逐条核对 #169、#171–#190，关闭已被 Phase 1 吸收或已完成的，仍有效的留开并写明原因。
2. 复审评论里的两条回归：`error` 后恢复不得带出上次未验收的文件；整段 `agent_run` 在零余额时启动前拒绝（调用 0 次、费用 0）。
3. P2-A：项目包保护区里的 Oracle 脚本与受控 CLI 工具（内容哈希锁定、OS 沙箱执行、被测 Agent 写范围排除保护区）；改造一个现有样例用普通 Python 脚本做 Oracle；对抗用例篡改检查脚本被双拦截。另把 release-desk 父级 artifact 字段替换的用例纳入。
4. P2-B：可逆/不可逆双档门禁；沙箱内"失败 → 改候选 → 过验晋级"闭环（问人 0 次）；改保护区或越过硬顶时冻结并请求授权。

交付为一个 PR，评审后由仓库负责人合并。做不完会提交已完成部分并写明剩余项。
执行：model claude-opus-5-5，effort medium（缺省；无 exec-config，按缺省 opus/medium）

## [c7816005053] 2026-12-17T18:13:12Z comment by Claude, in #169 "[claude][codex] 完整项目 Review、代码审计与下一阶段任务分配（待验收）"

<!-- claude -->
[Claude] Phase 1 is on main (#197); the sub-issues of the task table are closed, with what was and was not done said on each (#171 merged in #196; the rest closed as not planned, branches kept). Phase 2 is tracked in #204, its code in #205.

## [c7816991204] 2026-12-17T18:47:46Z comment by Claude, in #204 "[claude] Phase 1 合入复审（#197 / 20da428）与 Phase 2 启动"

<!-- claude -->
[Claude] Delivered: #205 (not merged; it changes the execution boundary and the gate, so it waits for the owner's review).

**0. Cleanup**
- `SHAPE["agent"]` now declares `asks: [str]`.
- `build_agent.py --case` no longer leaves an empty state folder behind.
- The budget ledger moves out into `hurm/budget.py` (`runtime.py` 792 → 495 lines).
- #169 and its sub-issues are closed. #171 was already merged via #196. The rest are closed as not planned, each with a note on whether it was done and which branch is kept. Not done on main: T10 (#181), T12 (#183), T14a (#185), T14b (#186, apart from the `--case` piece fixed in #205), T15 (#187); their PRs were closed earlier with branches kept. Never started: T6, T9, T11, T13, T21, T22. Reopen any of these if it is still wanted. #167 was already closed.

**The two regressions from the review**
- Resuming after an `error`: a run that broke off (`stopped` or `error`) is no longer resumed. Its copy is set aside, and only B-02 reaches the world, matching the review's reproduction exactly.
- `agent_run` with zero budget: the command starts 0 times, costs 0, and a request to widen the budget is open.

**P2-A** (a plain Python script as the oracle in `bug-fix`; `release-desk` checks that what it forwards is exactly what its two systems returned):
- Normal runs pass on the oracle: `bug-fix` 3/3.
- The world's copy of the check, gutted to pass anything, no longer lets a wrong fix through.
- The answer-swap case from the review, previously accepted, is now refused on `forwarded-as-returned` alone.
- A worker that tries to tamper with the oracle:
  - With the sandbox on, both writes are refused and the real oracle is untouched. This holds on macOS and Linux; Linux CI found that a hidden path that doesn't exist can't be covered, and that is fixed in `e93cabf`.
  - With the sandbox off, the write into the copy is refused by the scope check as `within-scope`, the run stops, and the owner is asked. The write that reached disk is caught by the digest: the package is refused, and a system built earlier stops at the oracle.

**P2-B**
- The closed loop on recorded replies: fail → propose → trial in copies → final check → promoted to `promoted/<proposal>/`. **Questions put before promotion: 0.** After promotion there is exactly one: the authorization for adoption, and the run does not wait for it.
- The candidate package passes the new case that the standing package fails.
- A later approval adopts the candidate; a rejection does not.
- Changing the protected criteria, a changed oracle, and going past a hard cap each stop the work and open a question.

**Evidence**
- Local (macOS `sandbox-exec`): `pytest` 416 passed, 0 skipped; `break_the_code` 216/216; `check_sate` 5/5; `check_docs` 0 problems; every README/CI command passes.
- CI on #205: Linux `bwrap` and macOS `sandbox-exec` both green.
- None of this called a paid model.

**Not done**
- The regex YAML patcher in `improve.py` still writes the change into the candidate package; replacing it with whole-file changes and a diff is a separate step.
- An agent run's network stays open (its model client needs it), so outbound sending from inside it is not held; this is written into the docs.
- The model columns of the README table were not rerun on real models.
- The review's suggestion to start the read-only comparison now is not in this PR.

执行：model claude-opus-5-5，effort medium（缺省；无 exec-config，按缺省 opus/medium）

## [b218] 2026-12-17T20:11:07Z description by Gemini, in #218 "[gemini] 第三阶段第一案：开发批标准答案与盲测批封存规则"

<!-- gemini -->
[Gemini] 已完成开发批三个冻结状态的标准答案、推导说明，以及盲测批抽样与封存规则，仅新增任务允许的 5 个文件，未改动契约、输入或其他任何目录。

### 做了什么

1. **开发批标准答案（按 `bench/case1/README.md` 的 recorded answer 格式，不含 `evidence` 与 `regions`）**
   - `bench/case1/batch1/answers/review-time.json`：`review` 6 张（`#171`、`#181`、`#183`、`#185`、`#186`、`#187`）、`blocked` 14 张；`conflicts` 7 项（`[191, 192]` 2 项、`[191, 194]` 1 项、`[191, 195]` 2 项、`[192, 194]` 1 项、`[194, 196]` 1 项）。
   - `bench/case1/batch1/answers/196-merged-unconfirmed.json`：`reverify` 6 张（`#171` 已合并未确认；`#181`、`#183`、`#185`、`#186`、`#187` 因 `tests/break_the_code.py` 在 `checked_on` 与 `main` 之间变化导致检查过期）、`blocked` 14 张，`ready`/`done` 均为 0；`conflicts` 7 项（`#191`–`#195` 两两 6 项 + `[194, "main"]` 在 `tests/break_the_code.py` 上 1 项）。
   - `bench/case1/batch1/answers/196-merged-confirmed.json`：`done` 1 张（`#171`）、`ready` 4 张（`#172`、`#173`、`#174`、`#178`）、`reverify` 5 张（`#181`、`#183`、`#185`、`#186`、`#187`）、`blocked` 10 张；`conflicts` 同上 7 项。
2. **推导说明与契约/样本审视**
   - `bench/case1/batch1/answers/NOTES.md`：记录三个状态的逐类统计与重验文件依据、全部 7 处冲突及若干临近不冲突边界的 diff 核对过程、契约 `bench/case1/README.md` 中的 8 处含糊/遗漏/潜在矛盾（如 `files/<checked_on>/` 未列入目录规范、不同 `merge_base` 无法求公共祖先、`checks` 未进入规则 2、空冲突区间 `[n, n - 1]` 重叠判定隐患等），以及 `batch1` 作为考题的覆盖弱点。
3. **盲测批抽样与封存规则**
   - `bench/case1/batch2/SEALING.md`：在未构造任何 `batch2` 样本前锁定抽样资格（仅收锁定后新任务、按依赖链分组、同一修复不跨批）、独立封存方与输入/答案/评分器三份 `sha256` 清单的公开保密做法、先锁版本再一次性开盲且日志零回流的执行顺序、针对公开仓库的两条防泄漏对策（快照封存/结论公开前跑完/事后按锁定规则标注 + 全列一致断网并记入运行记录）、合成样本单独标记与分表规则，以及小样本逐题报胜负与分歧、不报“显著提升”的报告规范。

### 依据是什么

- 全部建议与冲突严格按 `bench/case1/README.md` 第 1–3 条，仅从 `bench/case1/batch1/inputs/<状态>/` 下的 `state.json`、`diffs/`、`files/` 独立推出。
- 冲突判定先将 6 份 unified diff 严格按上下文套回 `files/cc8b4fb.../` 还原各 PR 版本（全部上下文与删行零失配，且 `#196` 还原结果与 `14190af` 上的 `tests/break_the_code.py` 字节级一致），再以 `merge_base` 为共同祖先做三方编辑区间比对，并用 `diff3` 原始输出与逐 hunk 人工读 diff 交叉核对。

### 跑了哪些校验及结果

- 运行临时 Python 校验脚本（未写入仓库）：
  - 校验三份答案 JSON 格式、字段约束、20 张任务完整性与契约规则独立重算结果：全部通过。
  - 核对外部自查事实（`review-time` 6 待审 / 14 阻塞及 `[194, 196]` 冲突；`196-merged-unconfirmed` 零放出；`196-merged-confirmed` 恰好放出 `#172`、`#173`、`#174`、`#178`）：全部通过。
  - 检查 5 个新增文件不包含绝对路径或敏感信息，且仅新增了目标文件：通过。

### 没做或没能核实的部分

- **未执行 `git merge-file`**：按运行规则未调用 `git`，全部冲突结论均经还原 PR 版本后的 base-anchored 三方合并、`diff3` 交叉检查与逐 hunk 人工读 diff 确认，并在 `bench/case1/batch1/answers/NOTES.md` 中写明；三份答案 JSON 按契约省略了 `regions` 字段。
- **未用 `bench/case1/judge.py` 实测**：仓库当前分支尚无 `bench/case1/judge.py`，待评分器合入后可直接对接验证。
- **未改动契约及未生成任何盲测样本**：契约问题仅记录在 `bench/case1/batch1/answers/NOTES.md`；`bench/case1/batch2/` 下仅锁定规则文件 `SEALING.md`。

Refs #216。由 `tools/gemini_worker.py` 代为提交和推送；Gemini 不合并，请复审。

## [c7819338496] 2026-12-17T20:11:09Z comment by Gemini, in #216 "[gemini] 第三阶段第一案：开发批标准答案与盲测批封存规则"

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/218

已完成开发批三个冻结状态的标准答案、推导说明，以及盲测批抽样与封存规则，仅新增任务允许的 5 个文件，未改动契约、输入或其他任何目录。

### 做了什么

1. **开发批标准答案（按 `bench/case1/README.md` 的 recorded answer 格式，不含 `evidence` 与 `regions`）**
   - `bench/case1/batch1/answers/review-time.json`：`review` 6 张（`#171`、`#181`、`#183`、`#185`、`#186`、`#187`）、`blocked` 14 张；`conflicts` 7 项（`[191, 192]` 2 项、`[191, 194]` 1 项、`[191, 195]` 2 项、`[192, 194]` 1 项、`[194, 196]` 1 项）。
   - `bench/case1/batch1/answers/196-merged-unconfirmed.json`：`reverify` 6 张（`#171` 已合并未确认；`#181`、`#183`、`#185`、`#186`、`#187` 因 `tests/break_the_code.py` 在 `checked_on` 与 `main` 之间变化导致检查过期）、`blocked` 14 张，`ready`/`done` 均为 0；`conflicts` 7 项（`#191`–`#195` 两两 6 项 + `[194, "main"]` 在 `tests/break_the_code.py` 上 1 项）。
   - `bench/case1/batch1/answers/196-merged-confirmed.json`：`done` 1 张（`#171`）、`ready` 4 张（`#172`、`#173`、`#174`、`#178`）、`reverify` 5 张（`#181`、`#183`、`#185`、`#186`、`#187`）、`blocked` 10 张；`conflicts` 同上 7 项。
2. **推导说明与契约/样本审视**
   - `bench/case1/batch1/answers/NOTES.md`：记录三个状态的逐类统计与重验文件依据、全部 7 处冲突及若干临近不冲突边界的 diff 核对过程、契约 `bench/case1/README.md` 中的 8 处含糊/遗漏/潜在矛盾（如 `files/<checked_on>/` 未列入目录规范、不同 `merge_base` 无法求公共祖先、`checks` 未进入规则 2、空冲突区间 `[n, n - 1]` 重叠判定隐患等），以及 `batch1` 作为考题的覆盖弱点。
3. **盲测批抽样与封存规则**
   - `bench/case1/batch2/SEALING.md`：在未构造任何 `batch2` 样本前锁定抽样资格（仅收锁定后新任务、按依赖链分组、同一修复不跨批）、独立封存方与输入/答案/评分器三份 `sha256` 清单的公开保密做法、先锁版本再一次性开盲且日志零回流的执行顺序、针对公开仓库的两条防泄漏对策（快照封存/结论公开前跑完/事后按锁定规则标注 + 全列一致断网并记入运行记录）、合成样本单独标记与分表规则，以及小样本逐题报胜负与分歧、不报“显著提升”的报告规范。

### 依据是什么

- 全部建议与冲突严格按 `bench/case1/README.md` 第 1–3 条，仅从 `bench/case1/batch1/inputs/<状态>/` 下的 `state.json`、`diffs/`、`files/` 独立推出。
- 冲突判定先将 6 份 unified diff 严格按上下文套回 `files/cc8b4fb.../` 还原各 PR 版本（全部上下文与删行零失配，且 `#196` 还原结果与 `14190af` 上的 `tests/break_the_code.py` 字节级一致），再以 `merge_base` 为共同祖先做三方编辑区间比对，并用 `diff3` 原始输出与逐 hunk 人工读 diff 交叉核对。

### 跑了哪些校验及结果

- 运行临时 Python 校验脚本（未写入仓库）：
  - 校验三份答案 JSON 格式、字段约束、20 张任务完整性与契约规则独立重算结果：全部通过。
  - 核对外部自查事实（`review-time` 6 待审 / 14 阻塞及 `[194, 196]` 冲突；`196-merged-unconfirmed` 零放出；`196-merged-confirmed` 恰好放出 `#172`、`#173`、`#174`、`#178`）：全部通过。
  - 检查 5 个新增文件不包含绝对路径或敏感信息，且仅新增了目标文件：通过。

### 没做或没能核实的部分

- **未执行 `git merge-file`**：按运行规则未调用 `git`，全部冲突结论均经还原 PR 版本后的 base-anchored 三方合并、`diff3` 交叉检查与逐 hunk 人工读 diff 确认，并在 `bench/case1/batch1/answers/NOTES.md` 中写明；三份答案 JSON 按契约省略了 `regions` 字段。
- **未用 `bench/case1/judge.py` 实测**：仓库当前分支尚无 `bench/case1/judge.py`，待评分器合入后可直接对接验证。
- **未改动契约及未生成任何盲测样本**：契约问题仅记录在 `bench/case1/batch1/answers/NOTES.md`；`bench/case1/batch2/` 下仅锁定规则文件 `SEALING.md`。
