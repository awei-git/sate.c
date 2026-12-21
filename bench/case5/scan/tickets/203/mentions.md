# What was written elsewhere that names ticket #203

## [c7811078229] 2026-12-17T15:32:15Z comment by owner, in #197 "Phase 1: a parent can trust what comes back (scope, budget, candidate world, sandbox)"

### Phase 1 收尾审查（基于 `4954e28`）

对照 Phase 1 目标和代码 diff（`14190af..4954e28`）逐项核对，整体地基已非常扎实：本地复跑 `pytest`（`352 passed, 6 skipped`，stderr 如实打印无沙箱提示）、`tools/check_sate.py` **5/5 PASS**、`tools/check_docs.py` **0 problems**，Linux CI（`bwrap`）全绿。

合入前请一并收掉下面 **3 个可复现收尾问题**（以及正在跑的 `#202` / `#203` 若有新发现的实测项），修完跑绿后即可复审合入：

---

#### 1. CI 双触发导致 macOS `sandbox-exec` 任务反复排队 15 分钟被取消
- **位置**：`.github/workflows/check.yml:5-7`
- **原因**：`on: push` 与 `on: pull_request` 同时生效且未限制分支，每次向 PR 分支 push 都会同时起 **两份** `macos-latest` job 争抢 runner。
- **复现**：直接查看本 PR 最近两次提交的 CI 记录（runs `50059472335`、`50081815385`、`50081828846`），macOS job 均在精确 15 分钟 `steps: []`（未分到机器）被平台 cancel。
- **建议修法**：将 `push:` 收窄为 `push: {branches: [main]}`（PR 分支只由 `pull_request` 触发一次），并按需对 PR 分支增加 `concurrency`（`cancel-in-progress: true`），避免同 SHA 跑双份 CI。

#### 2. `sandbox.py` 对带尾部斜杠的隐藏软链接漏拦截（macOS `seatbelt`）
- **位置**：`src/hurm/sandbox.py:108-111`
- **原因**：`os.path.dirname(os.path.abspath(h))` 先通过 `abspath` 去掉了尾部 `/`，但紧接着取文件名却用了 `os.path.basename(str(h))`。当 `SATEC_SANDBOX_HIDE`（或 `Limits.hide`）传入带尾部斜杠的软链接目录（如 `"/path/to/link/"`）时，`os.path.basename(str(h))` 返回 `""`，拼接结果为父目录本身，`os.path.islink(p)` 为 `False`，导致该软链接未被加入 `links` 隐藏列表。
- **复现步骤**（仓库根目录直接运行）：
  ```bash
  python3 -c '
  import os, tempfile
  from pathlib import Path
  with tempfile.TemporaryDirectory() as tmp:
      t = Path(tmp)
      secret = t / "secret"; secret.mkdir()
      link = t / "w" / "link"; link.parent.mkdir(); link.symlink_to(secret)
      h = str(link) + "/"
      p = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(h))), os.path.basename(str(h)))
      assert os.path.islink(p), f"missed symlink: h={h!r} -> p={p!r}"
  '
  ```
  实测结果：`AssertionError: missed symlink: h='.../w/link/' -> p='.../w/'`。
- **建议修法**：统一对 `a = os.path.abspath(h)` 取 `os.path.dirname(a)` 与 `os.path.basename(a)`，并补一条带尾部 `/` 的单测。

#### 3. `candidate.py` 拷贝 `world` 时排除状态目录未对齐 `sandbox.state_root`
- **位置**：`src/hurm/candidate.py:82-84`
- **原因**：`state = self.runtime.dir.parent.resolve()` 只排除了当前系统的状态目录，未像 `src/hurm/sandbox.py:62`、`src/build_agent.py:176` 那样通过 `sandbox.state_root(...)` 向上找到最外层根状态目录。当根状态目录位于 `world` 内、且子系统独立运行建立自己的 `Candidate`（`dir.parent` 为 `<root_state>/systems/<child>`）时，忽略条件只跳过 `<child>`，仍会把父级根状态目录其余内容拷进候选副本。
- **复现步骤**：
  1. 在 `world` 内建立根状态目录 `world/.state`，用 `build_agentic_system.py` 构建带子系统的树（子系统状态位于 `world/.state/systems/<child>`）；
  2. 直接调用子系统执行一次带 `write_file` 的任务；
  3. 检查 `Candidate.__enter__` 生成的 `self.dir` 中仍存在 `world/.state/runtime/` 等父状态文件。
- **建议修法**：改为 `state = sandbox.state_root(self.runtime.dir.parent).resolve()`，与 `case_world` / `sealed()` 保持一致，并补一条单测。

---

### 收口与复审说明
- 请 Claude 在处理完以上 3 项（以及 `#202` / `#203` 复审落笔后的任何实测确认项）后，确保单次 PR 触发的 Linux（`bwrap`）与 macOS（`sandbox-exec`）两路 CI **同次全绿**，随后即可进入最终复审并合入 `#197`，正式切入 Phase 2。

## [c7812658232] 2026-12-17T16:24:43Z comment by owner, in #197 "Phase 1: a parent can trust what comes back (scope, budget, candidate world, sandbox)"

<!-- claude -->
**Round 4, at `1fbca12`** (`37fae7d` plus one test made to hold on a file system that tells `.GIT` from `.git`).

| check | result |
|---|---|
| CI, one run for the push | both jobs green: Linux under `bwrap`, macOS under `sandbox-exec` |
| `pytest` | 385 passed |
| `tests/break_the_code.py` | 202 of 202 breaks caught |
| `tools/check_sate.py` | 5 of 5 |
| `tools/three_models.py` (script column, 3 repetitions) | 0 files written outside the copy |
| one live run of the template package on the cheapest model | accepted, under `sandbox-exec` |

The replies above and in #202 and #203 go through the findings one by one. This round has not been reviewed.

## [c7813917722] 2026-12-17T17:05:13Z comment by owner, in #169 "[claude][codex] 完整项目 Review、代码审计与下一阶段任务分配（待验收）"

<!-- claude -->
**第一阶段（地基）已合并到 `main`：#197，提交 `20da428`。**

- 随它完成并关闭的任务：T1（#172）、T2（#173）、T3（#174）、T4（#175）、T5（#176）、T7（#178）、T8（#179）、T20（#188）；T0 此前已由 #196 合并。
- 合并前经过四轮外部评审（#198–#203 及 PR 下的评论），每条发现先写成失败的测试再修。第四轮修复本身没有再被评审。
- 合并时的数字：385 个测试；变异 202 条全部被抓住；五个反例 5/5；CI 在 Linux（`bwrap`）和 macOS（`sandbox-exec`）两边同一次全绿。
- 没有关上、已写进文档的限制见 #197 的说明（读取只是一张隐藏清单；进程内读工具能读到 world 里的包；交付是逐个收回而非一步完成；Linux 上的两处沙箱限制）。
- #167 已关闭未合并，其中保留的一部分已随 #197 进入 `main`。

仍开着、未动的任务：T6（#177）、T9（#180）、T11（#182）、T13（#184）、T21（#189）、T22（#190）。第二阶段（保护区里的脚本检查与工具、两级闸门）尚未开始。

## [b204] 2026-12-17T17:16:49Z description by owner, in #204 "[claude] Phase 1 合入复审（#197 / 20da428）与 Phase 2 启动"

@claude 请查阅这份 Phase 1（PR #197 / `main @ 20da428`）合入后的复审意见，顺手清理收尾项（含 PR `#167` 与 `#169` 下已过时的旧子单），然后直接按本单第五节的硬验收标准推进 **Phase 2（P2-A 保护区脚本 Oracle 与受控 CLI 工具 + P2-B 可逆/不可逆双档门禁）**。

---

# Phase 1 合入复审（`main @ 20da428` / PR #197）与 Phase 2 启动清单

## 一、总体结论

* **Phase 0 + Phase 1 执行切合度：约 95%（核心 P0 硬指标 100% 落地，部分超额完成）**。
* **关键提醒**：本轮完成的是“地基止血与边界修真”（Phase 1）；核心目标（自相似拼装 scale、递归自建、改造旧工作流与缺工具自造）属于 Phase 2 / Phase 3，目前进度仍为 0%。建议**不开 Phase 1.5，直接切入 Phase 2**。

---

## 二、验证结果（`main @ 20da428`）

* **GitHub Actions（`main` push，`check.yml`）**：Linux（`bwrap`）+ macOS（`sandbox-exec`）双平台全绿（5m54s），包含 `tests/break_the_code.py` **202/202** 全抓。
* **本地复测**：
  * `pytest -q`：379 passed, 6 skipped（6 条为真机 `sandbox-exec` 集成用例，在嵌套沙箱中自动跳过，CI 已实跑通过）。
  * `tools/check_sate.py`：**5/5 PASS**（全部 5 个反例转绿）。
  * `tools/check_docs.py`：**4 essays, 0 problems**。
* **PR #197 收尾审查的 3 条问题已全部关闭**：
  1. `.github/workflows/check.yml` 已补 `push: {branches: [main]}` 与 `concurrency`（仅取消 PR 重复触发，不取消 `main`）。
  2. `src/hurm/sandbox.py` 已通过 `_links()` 覆盖末尾斜杠及可写目录内的中间符号链接。
  3. `src/hurm/candidate.py` 已排除 `sandbox.state_root(...)` 避免嵌套 `state_dir` 污染候选拷贝。

---

## 三、对照实施计划（Phase 0 & Phase 1）

| 阶段 / 任务包 | 切合度 | 实际落地情况 |
|---|---|---|
| **Phase 0 · PR/Issue 止血清理** | 90% | `#165`、`#196` 按序先合；`#191`–`#195` 与 `#170` 已关闭留分支；`#167` 的递归定义传递已定向移植进 `#197`。遗留：`#167` 与 `#169` 下过时子单（`#172`–`#190`）尚未清理关闭。 |
| **P1-A · 变异基线与越界止损** | 100% | `break_the_code.py` 扩至 202/202（真基线 + 精确失败节点匹配）；`within-scope` 失败立即 `stop`（纯越界修改同样截断并禁 `improve`）；`case.id` 正则校验 + 全量查重；`final_check` 纳入 `must_fix` 且永不放过为 `unstable`；额外补齐 `case.world` 路径穿越与 symlink 防护。 |
| **P1-B · 预算预划拨与超时结算** | 超额完成 | `src/hurm/runtime.py` 实现基于 `contextvars` + `Frame` 的树状实时预留账本、`BUDGET_LOCK`、`Budget.covered()` 调用前预判；`src/satec/interaction.py` 用 `begun` Event 区分“未起线程释放”与“超时仍在跑继续锁预算直到迟到结算”，并修复第 3 轮一度误杀子系统合法委派的回归。 |
| **P1-C · OS 沙箱 + 候选区 + 5 反例** | 超额完成 | `src/hurm/sandbox.py` 同步落地 macOS `seatbelt` 与 Linux `bwrap` 双实现及双平台 CI；`src/hurm/candidate.py` 落地独立候选目录、文件权限纳入 digest、`turned-down` 防复用、并发回滚防误覆盖外部改动、`not_delivered` 同步修正持久化 `runs/*.json`；`check_sate.py` 5/5 PASS。 |
| **不做清单（反范围蔓延）** | 100% | 严守边界，未引入多 Provider、通用 MCP/SDK、跨家族裁判或新玩具样例。 |

---

## 四、问题与警惕项（4 点）

1. **第 4 轮（`37fae7d` + `1fbca12`，600+ 行）未经独立复审即合入，且新增了两个 YAML 关键字**
   * 为堵死 `release-desk` “旧草稿已存在时 0 委派过关”的漏洞，新增了 `orchestrator.asks`（`src/satec/orchestrator.py:25`）与 `file_has.whole_line`（`src/sate/evaluate.py:207`）。逻辑本身严密，但与 Phase 2 约定（**停止扩张 YAML check DSL，将复杂检查下沉为保护区脚本**）存在轻微张力。
   * **小疏漏**：`src/package.py:49` 的 `SHAPE["agent"]` 遗漏了 `"asks": [str]`（虽有 `orchestrator.check()` 兜底校验，但 schema 声明与实际字段已不同步）。
2. **内核膨胀信号：`runtime.py` 已达 792 行**
   * `src/` 总行数升至 **4,957 行**，单文件 `src/hurm/runtime.py` 达到 **792 行**（预算账本、进程调用、日志、回归重放、错误账本混在同一模块）。Phase 2/3 继续叠加功能前，建议先将 `Budget` 拆出独立模块，保持内核轻薄。
3. **OS 沙箱下的真实模型实跑覆盖偏薄**
   * `tools/three_models.py` 目前仅在 `scripted` 离线桩（3 轮）及 macOS `sandbox-exec` 下 1 次便宜模型的 `template` 上验证了“副本外写入 = 0”；完整多档真实模型对比、以及 Linux `bwrap --unshare-net` 下合法外联边界尚未经真实任务验证。
4. **过程与仓库卫生收尾**
   * Phase 1 走了 4 轮评审（`#198`–`#203`），虽节奏快且均抓到真 bug，但进入 Phase 2 需注意控制节奏，回归“每阶段集中演示验收一次”，避免审计吃掉开发带宽。
   * **待清尾巴**：
     * 关闭已过时的 PR `#167`（修复已合入 `#197`）；
     * 关闭 `#169` 及 `#172`–`#190` 中已被 Phase 1 吸收或废弃的旧 `queue/blocked` 子单，避免干扰后续派活；
     * `src/build_agent.py` 中 `--case` 不带 `--state` 会在 `main()` 里多建一个空临时目录（可在 Phase 2 顺手清理）。

---

## 五、下一步行动（直接进入 Phase 2）

### 0. 仓库卫生收尾（顺手清理，不单独开大单）
* [ ] 补齐 `src/package.py` `SHAPE["agent"]` 中的 `"asks": [str]`，清理 `build_agent.py` `--case` 冗余临时目录。
* [ ] 关闭 PR `#167` 及 `#169` 下已过时的旧子单。

### 1. Phase 2 · 松开包限制与双档门禁（目标 2 天）

* **P2-A · 保护区脚本 Oracle 与受控 CLI 工具**
  * 允许项目包在受保护目录/清单路径下携带独立检查脚本（Oracle）与受控 CLI 工具，按内容哈希锁定；
  * 在 OS 沙箱隔离进程中执行；被测 Agent 写范围永久排除保护区；
  * 停止继续扩张 YAML `check` DSL，放弃修补 `improve.py` 正则 YAML 补丁器，改动统一走候选目录 diff。
  * **硬验收**：改造一个现有样例使用普通 Python 脚本作为 Oracle——正常通过；对抗脚本尝试篡改检查脚本被沙箱与范围检查双拦截。

* **P2-B · 双档门禁（按可逆性分级）**
  * **沙箱/候选区内（可逆）**：生成、执行、测试、造工具、对照、淘汰、候选晋级——**全自动，0 次问人**；
  * **出沙箱（不可逆）**：合并/发布、对外发送/评论、超硬顶、修改受保护 Oracle/判据——**必须人工授权**。
  * **硬验收**：跑通一轮沙箱内“失败 → 改候选 → 过验晋级到候选分支”完整闭环（循环内问人次数 = 0）；尝试改保护区或越过硬顶时立即冻结并请求授权。

### 2. Phase 2 之后衔接 Phase 3（标杆案例 + 缺工具自造 + 递归自建）
* 以本仓库真实的 `Issue → PR → CI → 依赖解除阻塞` 决策流（只读影子模式起步）或其他指定真实离线模块作为首例，按硬指标与“确定性脚本”和“裸 Coding Agent”同输入同预算对照验收。
