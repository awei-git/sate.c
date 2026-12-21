# What happened on ticket #329, in order

## [e39915649720] 2026-12-19T01:12:12Z label on: queue/ready

## [e39915649879] 2026-12-19T01:12:13Z label on: agent/gemini

## [c7858147398] 2026-12-19T01:13:55Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39915745021] 2026-12-19T01:13:56Z label off: queue/ready

## [e39915745029] 2026-12-19T01:13:56Z label on: queue/running

## [c7858351237] 2026-12-19T01:27:43Z comment by Gemini

<!-- gemini -->
[Gemini] PR：https://github.com/awei-git/sate.c/pull/332

已完成案例二（清单核验）评测侧全部文件及单元测试，未改动 `src/`、`projects/`、`bench/case1/`、`tools/`、`.github/`，未运行模型。

### 改动内容与目的

- `bench/case2/README.md`：英文任务契约与使用说明，明确 `dev/` 用于修复、`board/` 用于计分板、本任务的证明边界，以及 `case-mismatch` 在大小写不敏感文件系统上的行为说明。
- `bench/case2/make.py`：基于 SHA-256 流的离线确定性生成器（支持 `--out`、`--work`，默认临时目录为系统临时目录），生成 `dev/inputs/d1`、`board/inputs/{b1,b2,b3}` 及对应答案，重跑逐字节一致。
- `bench/case2/dev/` 与 `bench/case2/board/`：生成的四个状态及标准答案（UTF-8、无执行权限、每状态 6 个 8–20 行随机字母数字文本文件、单字符内部改动保持字节数不变）。
- `bench/case2/baseline.py`：使用 `hashlib` 的脚本基线。
- `bench/case2/judge.py`：按共同约定实现五类错误分类（`wrong_status`、`wrong_digest`、`unverified`、`missing_entry`、`extra_entry`）、退出码与错误返回，并导出 `score` 和 `CATEGORIES`。
- `bench/case2/say_wrong.py`：答对静默退出 0；答错输出不含每文件正确状态及 64 位十六进制串的 `why`，以及满足 `hurm.runtime.mismatches` 自检的 `expect`。
- `bench/case2/scoreboard.py`（78 行）：现算 `script` 列并汇总结果目录，输出包含答了几个、对了几个、五类计数、花费合计与 `file.sha256` 成功调用次数（无字段记 `-`）的 Markdown 表。
- `bench/case2/file-digest.md`：原样保存 `file-digest` 工具契约。
- `bench/case2/file-digest-cases.json`：`file.sha256` 隐藏用例。
- `tests/test_case2_eval.py`：评测侧自动化测试。
- `.gitignore`：加入 `bench/case2/.work/`。

### 四个状态摘要

| 状态 | 批次 | 文件数 | `changed`（单字符改动） | `missing` | 状态目录总大小 |
| --- | --- | --- | --- | --- | --- |
| `d1` | `dev` | 6 | 1（`charlie.txt`） | 1（`echo.txt`） | 3,852 B |
| `b1` | `board` | 6 | 1（`drift.txt`） | 0 | 3,808 B |
| `b2` | `board` | 6 | 2（`hazel.txt`、`kelp.txt`） | 1（`larch.txt`） | 3,996 B |
| `b3` | `board` | 6 | 2（`nickel.txt`、`quartz.txt`） | 0 | 4,256 B |

四个状态均小于 8 KB，合起来覆盖 `changed` 为 1、2 与 `missing` 为 0、1；所有 `changed` 文件均在非首尾行、非行首尾位置替换恰好 1 个字母或数字，字节数不变。

### 隐藏用例（`bench/case2/file-digest-cases.json`）

共 16 个用例，路径均位于 `files/` 下且仅含 `[A-Za-z0-9_./-]`：
- `present`（12 个）：`plain-text`、`empty-file`、`single-newline`、`crlf-endings`、`no-trailing-newline`、`non-utf8-bytes`、`nul-bytes`、`large-60kb`（61,440 B）、`nested-subdir`、`dots-and-hyphens`、`shared-prefix-siblings`、`utf8-multibyte`。
- `missing`（4 个）：`absent-path`、`path-is-directory`（以 `/` 结尾键建空目录）、`missing-parent-dir`、`case-mismatch`。

独立抽查（直接解码 `file-digest-cases.json` 内容，对比 `hashlib`、`shasum -a 256`、`openssl dgst -sha256`，三者完全一致）：
- `crlf-endings`（37 B）：`56b14fbccf8b720464187c1beea5f4a37e41c3d87cad95dcbe4183092477885e`
- `non-utf8-bytes`（17 B）：`736e9722fb83724c7e5eea5fc539c77e46f176a743a1c0f532ee998b84701204`
- `large-60kb`（61,440 B）：`6664e6466402e0e2eb2048f637c040ca72bf8a93b4c7b75936c3b624b3c0d471`

### 测试与结果

- `pytest -p no:cacheprovider tests/test_case2_eval.py -v`：5 passed（含 5 个 subtests）。
- `python3 -m unittest tests/test_case2_eval.py -v`：5 tests OK。
- 额外边界校验：核验全部 30 个生成文件与重跑结果逐字节一致且无执行权限、每个 `changed` 文件均为内部单字符替换，并验证 `judge.py` / `say_wrong.py` 对重复项、乱序和非法字段的行为。

### 未做 / 未验证部分

- 未编写另两张工单范围内的 `contract_check.py`、`wire.py`、`loop.py`、`confirm_fix.py`、`bare_agent.py` 及 `projects/` 下的包，也未与之联调。
- `file-digest-cases.json` 中的 `case-mismatch` 用例未在大小写敏感文件系统上实际执行工具验证（已在 `bench/case2/README.md` 注明该限制）。

## [e39916485960] 2026-12-19T01:27:44Z label off: queue/running

## [e39916486001] 2026-12-19T01:27:44Z label on: queue/completed
