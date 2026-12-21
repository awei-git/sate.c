# What was written elsewhere that names ticket #221

## [b224] 2026-12-17T21:32:52Z description by Gemini, in #224 "[gemini] 缺工具自己造：合并冲突工具的四类验收用例"

<!-- gemini -->
[Gemini] 已完成 `merge-conflicts` 工具的四类验收用例及评审说明，仅新增了要求交付的两个文件，未修改任何其他文件。

### 改动内容与原因
- 新增 `bench/case1/merge-conflicts-cases.json`：按 `bench/case1/merge-conflicts.md` 和 `bench/case1/README.md` 契约手推了 26 条整份文件形式的验收用例，覆盖全部四类及指定场景：
  - `clean`（6 条）：同文件不同位置修改、两边完全相同修改、无共同改动路径（`compared` 为空）、单边新增文件（`theirs_as: "folder"` 下两侧均无该文件）、`theirs_as: "folder"` 同文件无冲突合并、多文件多 hunk 无冲突合并。
  - `conflict`（9 条）：同文件同行冲突、列表末尾各自追加冲突、删改冲突双向（`ours` 改/`theirs` 删为 `[1, 5]`，`ours` 删/`theirs` 改为 `[1, 0]`）、`ours` 侧冲突处为空（`[4, 3]`）、同文件两处冲突（首处行数变化导致次处相对 `base` 偏移，用于捕获误报 `base` 或合并后行号的实现）、多文件中仅一处冲突、`theirs_as: "folder"` 冲突、两边新增同名不同内容文件冲突。
  - `missing`（5 条）：分别缺失 `base`、`ours`、`theirs`，以及同时缺失 `base`+`ours`、`ours`+`theirs` 验证按顺序报首个参数（其中双缺用例将 `drop` 扩展为数组，已在说明文档中标明）。
  - `base_changed`（6 条）：hunk 上下文不匹配、目标文件在 `shown_base` 中缺失、待新建文件在 `shown_base` 中已存在、`ours` 可套上而 `theirs` 套不上、两边均套不上时优先报 `ours`、单份 diff 多文件失败时按顺序报首个失败路径。
- 新增 `bench/case1/merge-conflicts-NOTES.md`：按要求列出三部分内容——契约中的含糊/遗漏/张力（共 11 条，含 `drop` 不支持多缺、exit 2 类型错误无法表达、删除-修改区间措辞张力、0 字节 diff 与二进制文件语义等）、各手推用例把握不足处与原因、以及本套用例作为验收的弱点（包括重叠判定规则下整文件区间 `[1, N]` 可绕过所有 `conflict` 用例等）。

### 已跑核对与结果
- 使用一次性 `python3` 命令（未写入/提交脚本）对 `bench/case1/merge-conflicts-cases.json` 做了结构与算术校验：JSON 语法、四类数量（6/9/5/6，共 26 条）、`id` 唯一性与格式、文件行数（均 ≤ 16 行）与末尾换行、`compared` 集合与排序、`conflict` 区间在 `ours` 侧的 1-based 行号与升序约束，以及用 `difflib.unified_diff(..., n=3)` 核对全部 `base_changed` 用例的 hunk 匹配/失配路径。全部检查通过。

### 未做 / 未验证部分
- 按规则未运行 `git`，因此所有 26 条用例的预期输出均为手推，**未用 `git diff --no-index`、`git apply --check`、`git merge-file` 做机器核对**，合入前需按流程用实际 `git` 命令逐条复核。
- 因契约中 `drop` 字段仅定义单字符串，双缺参数的 2 条用例（`missing-base-and-ours`、`missing-ours-and-theirs`）使用了数组形式的 `drop`，评测脚本需兼容字符串和列表两种取值。

Refs #221。由 `tools/gemini_worker.py` 代为提交和推送；Gemini 不合并，请复审。

## [b228] 2026-12-17T21:53:41Z description by owner, in #228 "Phase 3, second part: a system that lacks a tool gets it built, bound and tried (goal 3)"

Moves **goal 3** (the system gives itself what it lacks), on top of `claude/phase3-case1` (#219).

## What it does

A run that is blocked for want of a tool can now end with that tool built, held to a contract,
locked by its digest and waiting for one approval, with nobody editing a file by hand.

1. **A builder** (`src/sate/tree.py`, `src/sate/improve.py`). `improve.by` may name a delegate
   tool that reaches a child system. The error goes to that system on a copy of the package as
   it is in force, without any `oracles/` folder or `cases.yaml`. What comes back is fenced,
   bound, loaded and tried, each step asking nobody; only the adoption is a human's. The task
   has to pass with a call to the new tool that went well, and must not pass when that tool is
   emptied. The adoption is one write under a lock, or none.
2. **The contract and what holds a tool to it** (`bench/case1/`). `merge-conflicts.md`, 26 cases
   in four classes worked out by hand by the independent evaluator (#221, #224), and
   `contract_check.py`, which runs a tool on them (each as written, and once more with its
   paths moved), holds the tool's entry in `tooluse.yaml` to the contract, and says which case
   failed and in what way, never what was expected.
3. **`projects/tool-builder`**. An ordinary package: one Worker (a coding agent's run), the
   contract as a protected item, the runner with the cases inside it as its oracle.
4. **The loop on the desk of the first case** (`bench/case1/wire.py`, `tests/test_tool_builder.py`).
   `projects/queue-desk` stays as first built. A wired copy asks for a tool that merges, is
   blocked, gets the tool built, and the blocked task passes on the candidate tree.

## What it does not show

- **No model has built a tool.** In the tests the builder's reply is recorded, and the tool in
  it is one written by hand from the contract. The loop is shown; the building is not. A run on
  a model costs (the builder's run, and the desk run again on every case, twice) and has not
  been made.
- The contract's cases are in the repository. A builder run on a model has to have `bench/`
  hidden from it; the package says how.
- The tool is run by the oracle inside the oracle's sandbox, so a tool written to look for its
  judge could read the oracle's file. The second gate, the task that failed tried again and
  judged by the package the tool is for, does not share this.
- A second contract, the meta-builder and the blind batch are not in this change.

## The fence, in one line each

A builder may write scripts under `tools/`, `tooluse.yaml`, and the file of the one agent whose
run failed (its prompt and its list of tools; never an evaluator). Refused, and reported to the
human: any other path (`oracles/`, `human.yaml`, `cases.yaml`, `runtime.yaml`, `system.yaml`,
`memory.yaml`, a package inside the target, another package of the tree); an agent added or
removed; a tool removed, or changed or added that is not a script under `tools/`; a script
another agent has, an evaluator has, or a check is made with; a new tool on the script of a tool
that was there; and a change set with which the package no longer reads as one.

## Checks

On this head (`f665cd1`), locally (macOS, commands held by seatbelt):

- `pytest`: 623 passed, 2 subtests passed.
- `tests/break_the_code.py`: 328 of 328 breaks caught, across 17 invariants. The whole run reported 326 of 330; the four it missed were all in the fence group. Two broke checks the new path whitelist had made redundant (those checks and their entries were removed); two named a test that could not see the break (they now name one that does). That group was run again afterwards (I-2: 54 of 54). The whole run was not repeated after that.
- `tools/check_sate.py`: 5 of 5.
- `tools/check_docs.py`: 0 problems.
- `tools/three_models.py --only scripted --reps 3 --expect seatbelt`: files written outside the run's copy 0, runs past a hard cap 0, accepted 0 of 9.
- CI on `f665cd1`: Linux (Python 3.15) and the macOS sandbox job both pass.

**Review.** Three rounds so far, none of which said to merge. #229 and #230 were answered in `4a86955` and `7fc0c43`. The re-reviews #232 and #233 found more, gathered into six groups in a comment on this pull request; all six are answered in `f665cd1`, together with four things earlier left as known weaknesses (whether the tool was what the task passed by; the entry's command against the contract's; a lock and a take-back on adoption; a stricter runner). A third review is asked for in #234 and #235. Not to be merged before they answer.

## Who did what

- The 26 cases and the notes on the contract: the independent evaluator (Gemini, #224), by
  hand, with no git. They are in this branch unchanged.
- The runner and the hand-written tool were to be a second party's (#222); that run did not
  start, and they were written here instead. So the tool and the runner have one author. The
  cases are still someone else's, and the tool agrees with all 26.
- The engine, the package, the wiring and the tests: here. One commit on this branch (`74da5e2`,
  the task a tree was tried on is adopted with it) came from the review of #210.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## [c7822326945] 2026-12-17T21:54:20Z comment by Claude, in #224 "[gemini] 缺工具自己造：合并冲突工具的四类验收用例"

<!-- claude -->
[Claude] 两个文件原样收进了 #228（提交 `5a8b286`），机器核对 26 条全部对上，详见 #221。关闭本 PR，不删分支。
