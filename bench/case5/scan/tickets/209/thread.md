# What happened on ticket #209, in order

## [e39756876934] 2026-12-17T18:34:32Z label on: agent/gemini

## [c7817091030] 2026-12-17T18:51:38Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39758674453] 2026-12-17T18:51:39Z label on: queue/running

## [c7817406872] 2026-12-17T19:03:55Z comment by Gemini

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/211

I have implemented the four code fixes, updated the documentation, and added the new tests and mutation entries. Running the `I-2`, `I-12`, and `I-10` mutation checks now; I will report results once they finish.
`I-2` mutation check finished: 13 of 13 breaks caught. Waiting for `I-12` and `I-10` to finish.
`I-12` mutation check finished: 25 of 25 breaks caught. Waiting for `I-10` to finish.
已完成 #209 要求的 5 项修改，未增新检查类型、工具类型或清单字段，未改 `CHANGELOG.md`。

### 改动与验证

1. **脚本工具每次调用使用独立临时目录并禁用用户站点目录（#207 M1）**
   - 改动：`src/hurm/tooluse.py` 的 `_script` 每次调用新建独立的临时目录作为 `HOME`、`TMPDIR` 以及 `sandbox.Limits.write` 的唯一可写路径，调用结束自动删除，不再复用 `ctx.workspace`；同时设置 `PYTHONNOUSERSITE=1` 禁用 Python 用户站点目录。
   - 证明测试（`tests/test_oracles.py`）：
     - `test_a_script_call_gets_its_own_disposable_home_and_tmpdir`
     - `test_a_script_call_disables_python_user_site_packages`
     - `test_a_failed_attempt_cannot_hijack_the_next_attempt_via_usercustomize`
   - 变异条目（`tests/break_the_code.py` 末尾，`I-10` 组）：破坏独立 `HOME`/`TMPDIR`、破坏可写目录隔离、开启用户站点目录，3 条均被捕获。

2. **`bug-fix` 检查脚本改为子进程运行被测代码并对齐文档（#207 D1）**
   - 改动：
     - `projects/bug-fix/oracles/check.py` 通过 `python3 -I` 子进程执行被测函数，仅通过私有管道取回 JSON 序列化后的返回值，在检查脚本自身进程内做类型与数值比较并决定退出码；被测代码打印 `"all checks passed"`、伪造 stdout JSON、提前 `sys.exit(0)`/`os._exit(0)` 或返回自定义 `__eq__` 对象均无法通过。
     - 更新 `projects/bug-fix/tooluse.yaml`（及 `docs/project-package.md` 示例）中的 `sha256`。
     - `bug-fix` 的 `runs` vs `oracle` 一致性选择**改文档**（`docs/project-package.md`）：`projects/bug-fix/agents/fixer.yaml` 实际用 `runs` 调用 `script` 工具且无需 `oracle` 的标准输入 JSON，保留清单并同步文档，同时维持既有 `break_the_code` 变异语义；另在 `docs/project-package.md` 补充了“检查脚本不要把被测代码导入自身进程”的说明。
   - 证明测试（`tests/test_oracles.py`）：
     - `test_bug_fix_oracle_isolates_candidate_code_in_a_subprocess`（4 组恶意被测代码）
     - `test_bug_fix_refuses_a_candidate_that_prints_pass_and_exits_zero`
   - 变异条目（`tests/break_the_code.py` 末尾，`I-12` 组）：将 `check.py` 改回进程内导入，被捕获。

3. **`forwarded.py` 按每个下级最新一次已接受回执比较（#207 M5）**
   - 改动：`projects/release-desk/oracles/forwarded.py` 将 `back.setdefault(...)` 改为 `back[r.get("to")] = r.get("artifact")`，并更新 `projects/release-desk/tooluse.yaml` 的 `sha256`。
   - 证明测试（`tests/test_oracles.py`）：`test_forwarded_oracle_compares_against_the_latest_accepted_return`（验证转发最新回执通过、转发旧回执被拒，且包哈希校验通过）。
   - 变异条目（`tests/break_the_code.py` 末尾，`I-12` 组）：改回 `setdefault`，被捕获。

4. **拒绝 `oracles/` 或其下级路径链接，以及同脚本异写重复引用（#207 M6）**
   - 改动：
     - `src/package.py`：`oracles_check` 拒绝本身是符号链接（或非目录）的 `oracles/`；新增 `_oracle_path` 逐级检查 `oracles/` 到脚本的每一级目录与文件，拒绝任何一级为符号链接、含 `.`/`..`/空段或与磁盘拼写不一致的路径；增加按 NFC+`casefold` 去重检查，拒绝两个工具以不同大小写指到同一脚本；`load` 与 `oracle_files` 同步使用相同约束。
     - `src/hurm/tooluse.py`：`_check_script` 拒绝含 `.` 或空段的 `script` 路径；`tampered` 也逐级检查路径中的符号链接。
   - 证明测试（`tests/test_oracles.py`）：
     - `test_an_oracles_folder_or_parent_dir_that_is_a_symlink_is_refused`（覆盖 `oracles/` 本身链接、无 script 工具时的 `oracles/` 链接、中间目录 `oracles/sub` 链接）
     - `test_two_tools_naming_the_same_script_under_different_spellings_are_refused`（覆盖多余 `./` 段、两工具不同大小写、单工具错误大小写）
   - 变异条目（`tests/break_the_code.py` 末尾，`I-2` 组）：4 条分别破坏 `oracles/` 链接检查、中间目录链接检查、`./` 段检查、大小写冲突检查，全部被捕获。

5. **文档对齐（#207 第 3 节 1、5、6）**
   - `README.md`：快速开始 `--world .` 示例下方明确说明示例因包位于当前仓库内而可被宽路径 `read_file` 工具读到，实际使用应将 `--world` 指向包外目录或在读工具中排除包目录；同步 `src/` 树中 `package.py` 说明为 `YAML and oracles/`。
   - `docs/project-package.md`：标记表补上 `{script}` 并将 `{range}` 行扩展为 `run` 或 `script` 工具；首段与规则标题、`src/package.py` 和 `src/hurm/tooluse.py` 模块首句均与 `oracles/` 例外对齐。

说明：`tests/break_the_code.py` 除在末尾追加 9 条新变异外，还同步更新了 2 条既有条目（分别匹配 `src/hurm/tooluse.py` 的 `sandbox.Limits` 和 `projects/bug-fix/tooluse.yaml` 的新 `sha256`），以免既有变异找不到目标文本。

### 运行的测试与结果

- 修改前先跑新增测试：`pytest -q tests/test_oracles.py` → 新增 11 条全部失败（复现 4 类问题）。
- 修改后跑定向测试：`pytest -q tests/test_oracles.py` → `27 passed, 2 skipped`。
- 全量测试：`pytest -q tests/` → `429 passed, 8 skipped`。
- 文档检查：`python3 tools/check_docs.py` → `docs: 4 essays, 0 problems`。
- 变异测试：
  - `tests/break_the_code.py I-2` → `13 of 13 breaks are caught`
  - `tests/break_the_code.py I-12` → `25 of 25 breaks are caught`
  - `tests/break_the_code.py I-10` → `51 of 52 breaks are caught`（新增 3 条全部 `ok`）

### 未验证部分

- 当前沙箱内无法嵌套启 OS 沙箱，`boxed` fixture 对应的 8 条测试在全量运行中被跳过；因此 `I-10` 既有变异条目 `a package script is run with the world and the package open to it`（依赖 `test_a_script_runs_from_what_was_read`）在当前沙箱中无法实跑（已确认其匹配文本在 `src/hurm/tooluse.py` 中唯一命中），需在带 `sandbox-exec` 或 `bwrap` 的环境（如 CI）中验证。

## [e39759919103] 2026-12-17T19:03:56Z label off: queue/running

## [e39759919197] 2026-12-17T19:03:56Z label on: queue/completed

## [e39762786335] 2026-12-17T19:29:58Z closed
