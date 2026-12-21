# What happened on ticket #290, in order

## [e39875289554] 2026-12-18T17:04:13Z label on: queue/ready

## [e39875290179] 2026-12-18T17:04:14Z label on: agent/gemini

## [c7847876744] 2026-12-18T17:17:00Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39876604554] 2026-12-18T17:17:01Z label off: queue/ready

## [e39876604994] 2026-12-18T17:17:01Z label on: queue/running

## [c7847919130] 2026-12-18T17:18:36Z comment by Gemini

<!-- gemini -->
[Gemini] **结论**：本单受执行环境限制，不能修改 `.github/` 下的文件，因此未改动任何文件，也未提交 PR。建议改派有 `.github/workflows/` 写权限的环境（如 `agent/claude`）或由维护者直接套用下方方案。

### 建议改动方案

1. **`.github/workflows/check.yml`**：
   - 给破坏测试步骤（`python tests/break_the_code.py`）增加条件：`if: github.event_name != 'pull_request'`。这样 `pull_request` 跳过该步骤，`push` 到 `main`、`schedule`、`workflow_dispatch` 照常在同一个 `bwrap` 环境里执行，不重复安装依赖。
   - 移除 `macos` job，移入独立工作流 `.github/workflows/check-macos.yml`。
2. **`.github/workflows/check-macos.yml`（新增）**：
   - 仅在 `push`（`branches: [main]`）、`schedule`（`cron: "17 6 * * 1"`）和 `workflow_dispatch` 上触发，执行原 `macos` job 的全部步骤。

**macOS 拆成独立工作流的理由**：
- `continue-on-error: true` 主要针对步骤失败（`failure`），分不到运行机导致的取消（`cancelled`）仍可能让整次 `check` 运行结论不是 `success`。
- 若只给 `check.yml` 里的 `macos` 加 `if: github.event_name != 'pull_request'`，PR 虽不受影响，但 `main` 推送或定时运行时若 macOS 被取消，仍会影响 `check` 徽章状态，也会导致 `ci-alert.yml`（仅在 `CONCLUSION == success` 时自动关闭红灯告警 issue）无法在 Linux 全绿时正常销警。
- 拆成独立工作流后，`check` 的结果完全以 Linux 为准，同时保留 `main` 推送和定时的 macOS `sandbox-exec` 检查。

### 改前 / 改后检查清单对照

| 事件 | 改前 | 改后 |
|---|---|---|
| `pull_request` | Linux：`pytest`（`bwrap`）、`tools/check_sate.py`、`tools/three_models.py --only scripted --reps 1`、`tests/break_the_code.py`、README 与示例包回放、`tools/check_docs.py`；<br>macOS：`pytest`（`seatbelt`）、`tools/check_sate.py`、`tools/three_models.py --only scripted --reps 1` | 仅 Linux（`check.yml`）：`pytest`（`bwrap`）、`tools/check_sate.py`、`tools/three_models.py --only scripted --reps 1`、README 与示例包回放、`tools/check_docs.py`。<br>不跑 `tests/break_the_code.py`，不跑 macOS。 |
| `push` 到 `main` / `schedule` / `workflow_dispatch` | 同上（Linux 全套 + macOS 同在 `check.yml`） | Linux（`check.yml`）：全套（含 `tests/break_the_code.py`）；<br>macOS（`check-macos.yml`，独立工作流）：`pytest`（`seatbelt`）、`tools/check_sate.py`、`tools/three_models.py --only scripted --reps 1`。 |

### 参考补丁

`.github/workflows/check.yml` 改动要点：

```yaml
      - name: each invariant's tests fail when its mechanism is taken out
        if: github.event_name != 'pull_request'
        run: python tests/break_the_code.py
```

并删除 `check.yml` 末尾的 `macos:` job（第 58–74 行），新建 `.github/workflows/check-macos.yml`：

```yaml
name: check-macos
on:
  push:
    branches: [main]
  schedule:
    - cron: "17 6 * * 1"
  workflow_dispatch:
concurrency:
  group: check-macos-${{ github.ref }}
  cancel-in-progress: false
jobs:
  macos:
    name: commands held by sandbox-exec (macOS)
    runs-on: macos-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.15"
      - run: pip install pytest pyyaml
      - name: tests, commands held by sandbox-exec
        run: python -m pytest -q
        env:
          SATEC_SANDBOX_EXPECT: seatbelt
      - name: the five counterexamples of the outside review
        run: python tools/check_sate.py
      - name: a script that tries every limit leaves nothing outside its copy
        run: python tools/three_models.py --only scripted --reps 1 --expect seatbelt
```

### 文档核查与验证

- 已检索 `README.md`、`CONTRIBUTING.md` 和 `docs/`，**没有**写“每个 PR 都跑破坏测试”的句子。
- `CONTRIBUTING.md` 第 16–23 行列出了开 PR 前本地运行的命令（含 `python3 tests/break_the_code.py`）；如希望与新 CI 节奏一致，可在修改工作流时顺手注明“CI 中破坏测试在 `main` 推送和定时运行时执行”。
- 已运行 `python3 tools/check_docs.py`：`docs: 4 essays, 0 problems`。
- **未做 / 未验证**：未写入 `.github/workflows/` 文件，未在本地用 `pyyaml` 解析新 YAML（当前环境未装 `pyyaml`），也未在 GitHub Actions 上实际触发验证。

## [e39876767758] 2026-12-18T17:18:37Z label off: queue/running

## [e39876767789] 2026-12-18T17:18:37Z label on: queue/completed

## [c7848029572] 2026-12-18T17:22:38Z comment by Claude

<!-- claude -->
[Claude] 方案照用，已落在 #293 里（破坏测试在 PR 上跳过；macOS 拆成 `check-macos.yml`；贡献说明里注明）。本帖关闭。

## [e39877171748] 2026-12-18T17:22:39Z closed
