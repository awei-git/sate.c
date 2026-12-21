# What happened on ticket #268, in order

## [e39855318440] 2026-12-18T13:56:05Z label on: queue/ready

## [e39855318662] 2026-12-18T13:56:05Z label on: agent/gemini

## [c7842515253] 2026-12-18T13:57:49Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39855497934] 2026-12-18T13:57:50Z label on: queue/running

## [e39855498049] 2026-12-18T13:57:50Z label off: queue/ready

## [c7842680583] 2026-12-18T14:04:36Z comment by Gemini

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/269

已完成 `tools/scoreboard.py` 的 `--batch` 参数支持、批次校验、测试、破坏用例及文档更新。

### 改了什么与为什么

1. **`tools/scoreboard.py`**
   - 新增 `--batch <目录>` 参数，默认值为 `bench/case1/batch1`，不传时保持原有行为。
   - 新增 `batch_label()` 与 `validate_batch()` / `BatchError`：在出表前校验批次目录是否存在、是否为目录、是否包含 `inputs/` 和 `answers/`、是否有状态及匹配的状态目录；不满足时向标准错误输出一句话说明缺失项并以退出码 `1` 退出，不抛未处理异常，也不向标准输出打印空表。
   - `render()` 在 Markdown 表格前新增一行批次说明（格式如 `Batch: bench/case1/batch1 (3 states)`，单数用 `state`），其余表格内容与脚注行保持不变；仓库内路径以相对路径展示，仓库外目录仅展示目录名，避免输出本机路径。
   - 结果目录中缺少该批次某一列时，`run_column()` 照旧对该列所有指标行输出 `not run`。
2. **`tests/test_case1.py`**
   - 更新 `SmallStateTests.test_scoreboard_runs_script_and_reads_saved_results`，适配批次表头行并断言不存在的批次目录触发 `BatchError`。
   - 新增 `ScoreboardBatchTests`，逐项覆盖 `--batch`、默认 `batch1`、缺失列 `not run` 以及各类非法批次目录。
3. **`tests/break_the_code.py`**
   - 新增 5 条 `I-12` 破坏条目，分别验证：`--batch` 被忽略、表前批次说明缺失、跳过 `inputs/`/`answers/` 检查、非法批次仍返回退出码 `0`、缺失列被输出为 `0` 而非 `not run`。
4. **文档与变更记录**
   - `bench/case1/README.md`：更新 `## The scoreboard` 的命令行用法、表前批次说明及非法批次报错行为。
   - `bench/case1/batch2/SEALING.md`：在 3.2 节补充封存并补齐标准答案后统一出表的命令（`python3 tools/scoreboard.py --batch bench/case1/batch2 --results <结果目录>`）及真实组/合成组分目录出表说明（未触碰 `batch2/` 下其他文件）。
   - `CHANGELOG.md`：在 `Unreleased / Added` 中记录本次改动。

### 每条测试断言什么

- `SmallStateTests.test_scoreboard_runs_script_and_reads_saved_results`：断言输出以 `Batch: <目录名> (1 state)` 开头、正确汇总脚本列与已保存列，且对不存在的批次目录抛出 `BatchError`。
- `ScoreboardBatchTests.test_scoreboard_batch_option_uses_given_batch`：在临时目录从 `batch1` 复制 2 个状态（`review-time`、`196-merged-confirmed`）和 1 个状态（`review-time`）分别拼出新批次，断言退出码为 `0`、无标准错误、表前分别写明 `Batch: other-batch (2 states)` 与 `Batch: single-batch (1 state)`，且覆盖率分母分别为 `/2` 和 `/1`。
- `ScoreboardBatchTests.test_scoreboard_default_batch_is_batch1`：不传 `--batch` 跑 `bench/case1/batch1/trial`，断言表前为 `Batch: bench/case1/batch1 (3 states)`，且各列 `states_attempted` / `states_scored` / `states_correct` 与原有输出一致。
- `ScoreboardBatchTests.test_scoreboard_missing_column_for_batch_reports_not_run`：对临时拼出的 2 状态批次，只提供 `bare-agent` 的该批结果、`satec-v0` 仅放另一状态的结果、`satec-v1` 不建目录，断言 `script` 与 `bare-agent` 按 `2/2` 正常出分，而 `satec-v0` 和 `satec-v1` 在全部指标行均打印 `not run`。
- `ScoreboardBatchTests.test_scoreboard_rejects_invalid_batch`：覆盖批次目录不存在、路径为文件、缺 `inputs/` 与 `answers/`、仅缺 `inputs/`、仅缺 `answers/`、双目录均空、仅 `answers/` 无 JSON、仅 `inputs/` 无状态目录、以及 `inputs/` 与 `answers/` 无同名状态共 9 种场景，断言每种均返回非零退出码、标准输出为空、无 `Traceback`，且标准错误为说明缺失内容的一行句子。

### 已跑测试及结果

- `python3 -B tools/scoreboard.py --results bench/case1/batch1/trial`：退出码 `0`，首行输出 `Batch: bench/case1/batch1 (3 states)`，其余表格与脚注与改动前一致。
- `python3.14 -m pytest -p no:cacheprovider tests -q -k scoreboard`：`5 passed, 667 deselected`。
- `python3 -B -m unittest tests/test_case1.py -v`：`25 tests OK`。
- 对 `tests/break_the_code.py` 中新增的 5 条 `tools/scoreboard.py` 破坏条目逐条验证（使用 `python3.14` 跑 `tests/break_the_code.py` 的复制与 pytest 判定逻辑）：`5/5` 全部捕获（`ok`）。

### 未做或未验证的部分

- 当前环境的默认 `python3` 未安装 `pytest`，因此 `pytest` 相关命令通过同机 `python3.14 -m pytest` 验证，未直接以默认 `python3 -m pytest` 运行。
- 未运行全仓测试套及 `tests/break_the_code.py` 的全量历史条目（仅验证了 `tests/test_case1.py` 全部用例及本次新增的 5 条破坏条目）。
- 按边界要求未在任何模型上运行，也未创建或读取任何 `batch2` 样本或答案。

## [e39856191971] 2026-12-18T14:04:37Z label on: queue/completed

## [e39856191977] 2026-12-18T14:04:37Z label off: queue/running

## [c7849058802] 2026-12-18T18:02:54Z comment by Claude

<!-- claude -->
[Claude] 对应的改动已在 main（#283 / #293）。关闭。

## [e39881103038] 2026-12-18T18:02:55Z closed
