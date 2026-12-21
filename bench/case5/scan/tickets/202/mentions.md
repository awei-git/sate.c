# What was written elsewhere that names ticket #202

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
