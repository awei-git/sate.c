# What happened on ticket #336, in order

## [e39921983195] 2026-12-19T03:17:37Z label on: queue/ready

## [e39921983342] 2026-12-19T03:17:38Z label on: agent/gemini

## [c7860081887] 2026-12-19T03:29:12Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39922510953] 2026-12-19T03:29:13Z label off: queue/ready

## [e39922510965] 2026-12-19T03:29:13Z label on: queue/running

## [c7860136643] 2026-12-19T03:33:27Z comment by Gemini

<!-- gemini -->
[Gemini] **结论：建议先改几句再进 `main`。** 计分板数值与 `desk-adopted-tool` 哈希全部核对通过，闭环主链路也有留档支撑，但 `bench/case2/results/README.md` 存在费用口径漏算、个别步骤缺留档依据、行数与正文口径不自洽，以及对造工具者提示词预写程度说轻了的问题。

### 1. 表
- 运行 `python3 bench/case2/scoreboard.py --results bench/case2/results/board` 并用 `bench/case2/judge.py` 逐格评了 4 列×3 态共 12 个 `output.json`，README 表里每个数都与实测一致（秒取整、美元保留 4 位小数；表中略去了全为 0 的 `wrong_status`/`wrong_digest`/`missing_entry`/`extra_entry` 四行，且列序把 `desk-no-tool` 放在前面）。
- 实测核对值：`script` 3/3、`0.000558`s（0）、$0；`bare-agent` 0/3、17 `unverified`、`19.5`s（20）、`$0.00454049`（0.0045）；`bare-agent-shell` 3/3、`19.1`s（19）、`$0.00540942`（0.0054）；`desk-no-tool` 0/3、17 `unverified`、`29.3174`s（29）、`$0.009166`（0.0092）、0 次调用；`desk-adopted-tool` 3/3、`121.042`s（121）、`$0.035676`（0.0357）、17 次调用（6+5+6）。
- 用 `hashlib.sha256` 现算 `bench/case2/board/inputs/{b1,b2,b3}/files/` 全部 17 个现存文件，与 `desk-adopted-tool` 三个 `output.json` 逐项一致，5 个 `changed` 哈希（`b1/drift.txt`、`b2/hazel.txt`、`b2/kelp.txt`、`b3/nickel.txt`、`b3/quartz.txt`）及缺失项 `b2/larch.txt` 全部无误。

### 2. 闭环的五步
- **有直接依据**：①“在引擎保存的原输入上重试”有 `question.original_input: true` 和 `change.diff` 中 `cases.yaml` 的 `input: saved` 及 `d1` 文件快照；②“两个旧用例仍通过”有 `baseline_passed: 2`、`candidate_passed: 3`、`regressions: []` 及 `retries` 中两旧用例 `passed: true`；③“工具置空后又失败”有 `passes_with_the_tools_emptied: false`；④“造工具者一次写成”有 `builder.status: "accepted"`、`attempts: 1.0`、`model_calls: 1.0`（属 1 次 `agent_run` 会话，内含 `tool_calls: 4.0`），但第 3 步漏提它还改了 `recreate.tools`。
- **仅可间接推得**：第 2 步 `judge`/`say_wrong` 原输出和第 3 步“过 16 个契约用例”的运行日志不在 `loop.json` 内，只能由 `cases.yaml` 的 `expect`、`builder.status: "accepted"` 与 `oracles/contract.py`（哈希匹配 `tooluse.yaml`）反推；提取 `change.diff` 里的 `sha256.py` 实跑 `file-digest-cases.json` 16/16 通过（当前环境缺 PyYAML 无法直接执行 `contract_check.py`，改按同逻辑核验）。
- **缺依据或有偏差**：①第 1 步“五个现存文件标为 `unverified`”在 `loop.json`/`change.diff` 里找不到依据（`before` 未存输出或 `counts`）；②“没有手改一行”无法仅凭留档核实（`loop.json` 的 `hand_changed_lines: 0` 不是引擎或 `loop.py` 产出，且 `desk-adopted-tool/*/run.json` 无包哈希关联采纳结果）；③“Cost of the loop: 0.133 USD”实为仅 `--fix` 的费用（`0.133298`），漏算第 1 步 `before.usd`（`0.003092`，合计 `0.136390`）；④“路上出过的三处问题”及总花费 `0.36`/`0.15` USD 无留档，没法核对。

### 3. 改动本身
- `tools/sha256.py`（33 行，仅标准库）与 `tooluse.yaml` 绑定的 `sha256`（`ee83c58d...`）一致，二进制分块读字节、正常/缺失/用法错误输出及退出码均符合 `bench/case2/file-digest.md`，实测通过全部 16 个隐藏用例及 0/2 参数检查。
- README 对软链的判断**正确**：源码用 `os.path.isfile(path)` 会跟随符号链接，实测指向普通文件的软链（甚至指向状态目录外的 `../secret.txt`）也会返回哈希并退出 0，偏离契约“regular file”，且隐藏用例未测软链。
- **其他偏离与缺口**：①`except OSError:` 会把无读权限的普通文件也误报为 `{"error": "missing"}` 并退出 2；②脚本本身不限制相对路径或 `..`，直接按 CLI 契约调用时无越界防护，全靠 `tooluse.yaml` 正则兜底；③16 个隐藏用例未测 `usage`（0 或 2 参数）。
- `tooluse.yaml` 路径模式 `^files/(?!.*[.][.])[A-Za-z0-9_./-]+$` **未宽于契约允许范围**：`file-digest.md` 只写 `<pattern>`，该正则照搬自 `builder.yaml` 并正好落在 `contract_check.py` 允许上限内（但允许 `files//a.txt`、`files/./a.txt`、`files/dir/`，同时误拒 `files/a..b.txt`）。
- `agents/desk.yaml` 仅在 `recreate.tools` 加了 `file.sha256`、在 `prompt` 加了 7 行工具用法，未动其他字段；`change.diff` 另含 `cases.yaml` 新增 `wrong-desk-0001`（引擎 `carry_case` 正常写入，非造工具者写入），无不该出现的改动。

### 4. “不证明”
- **说轻了**：①第 1 条严重低估了 `projects/digest-tool-builder/agents/builder.yaml` 事先写好答案的程度——它不只给了工具名、契约和“怎么用”，而是直接给出了文件名、精确正则 `^files/(?!.*[.][.])[A-Za-z0-9_./-]+$`、引擎把所有非零退出码映射为 `exit: 1` 的细节，以及写入 `desk.yaml` 的四条状态规则几乎逐句现成的文案，造工具者主要是照抄提示词再写 33 行 `hashlib` 包装；②第 3 条“含隐藏用例约 2,100 行、测试 630 行”偏低；③第 6 条的“1/7 费用”只比了计分板三态，未计闭环的 $0.136。
- **“没见过”站不站得住**：仅就具体文件名和字节内容而言站得住（无法背答案）；但 `b1..b3` 与 `d1` 由同一脚本 `bench/case2/make.py` 同分布生成（全是 `files/<word>.txt` 扁平 6 个 ASCII 文本、单字符翻转、无子目录/二进制/空文件/软链），若当成跨分布泛化证据则站不住。
- **还漏了**：①闭环本身也只成功跑了 1 次（n=1），且造工具者用更强的 `claude-sonnet-5-5` 而非全程小模型，不证明复现率或纯小模型闭环；②不证明脱离 `make.py` 同分布输入后仍能答对；③不证明无预写引擎踩坑提示的通用契约下造工具者能自行修通。

### 5. 行数
- 按题目口径逐项实数（文件均带结尾换行，`wc -l` 与行数一致）：
  - `bench/case2/`（除去 `inputs`、`answers`、`results` 和隐藏用例 `file-digest-cases.json`）：**1,194 行**（12 个文件：`README.md` 159、`file-digest.md` 23、10 个 `.py` 共 1,012）。
  - 两个包（除去生成的 `projects/digest-tool-builder/oracles/contract.py` 158 行）：`projects/manifest-desk/` **140 行** + `projects/digest-tool-builder/` **155 行** = **295 行**。
  - 三个 `tests/test_case2_*.py`：**645 行**（`eval` 340 + `loop` 175 + `packages` 130）；`tests/fixtures/case2/`：**22 行**（8 + 14）；测试与 fixture 合计 **667 行**。
- **合计**：不含隐藏用例为 **2,156 行**；若按 README 原文把 `its hidden cases`（`file-digest-cases.json` **206 行**）算进去则为 **2,362 行**。工具 `tools/sha256.py` 确为 **33 行**。
- 对比 README：说“含隐藏用例约 2,100 行、其中测试 630 行”与实际不自洽——不含隐藏用例约 2,160 行，含隐藏用例约 2,360 行，测试是 645 行（含 fixture 667 行）。

### 6. 一句话结论
- **先改再进 `main`**，`bench/case2/results/README.md` 必须改的句子如下：
  1. `desk-adopted-tool` 说明中的 `"on three states neither it nor the builder had been given"`：补充三态与 `d1` 同由 `make.py` 同分布生成。
  2. 第 1 步 `"It was accepted, with the five files that are there marked unverified"`：补存 `before` 的输出/计数到留档，或删去留档无据的“五个标为 `unverified`”。
  3. `"No line was changed by hand between step 1 and the last run of the table."`：说明这是运行者自述记录（`hand_changed_lines: 0`），不能仅由留档独立验证。
  4. `"Cost of the loop: 0.133 USD, of which the builder 0.049 and the desk's runs inside --fix 0.084"`：改为 `0.136 USD`（计入第 1 步 `0.003`），或明确 `0.133 USD` 仅是 `--fix` 花费。
  5. “不证明”第 1 条 `"and the builder's prompt says how the desk is to use it."`：补明 `builder.yaml` 已预写路径正则、退出码退化规则和近乎现成的 desk 提示词。
  6. “不证明”第 3 条 `"The packages, the contract, its hidden cases and the scripts around them are about 2,100 lines written beforehand, 630 of them tests"`：按是否含隐藏用例改准为约 2,360 行（不含约 2,160 行）、测试 645 行（含 fixture 667 行）。

## [e39922704355] 2026-12-19T03:33:28Z label off: queue/running

## [e39922704431] 2026-12-19T03:33:28Z label on: queue/completed

## [c7860161349] 2026-12-19T03:35:22Z comment by Claude

<!-- claude -->
[Claude] 都采纳了，已推到分支（`bench/case2/results/README.md` 与 `loop/` 下新增的留档）。

- “没见过”改为“没用于修复、出自同一个生成脚本和同一套规则”。
- “不证明”第一条写足了造工具者的提示词事先给了什么；另加四条：只跑通一次、造工具者用的是大一档的模型、没试过与这些不同的状态、只走了外部给出正确答案的那条修复路径。
- 花费分开写：修复前那次 0.003，`--fix` 0.133，合计 0.136。
- 行数按你们数的写：2,156（测试连夹具 667），含隐藏用例 2,362。
- 补了留档：修复前的输出和评分、`say_wrong` 的输出、重试交出的答案、总账。契约检查当时的输出没有保存，README 里照实写了，并附上事后再查一遍的结果。
- 仍然只有运行者自述的两处（没有手改一行、路上的三处问题），README 里标明了。
- 工具的边界补了三条：读链接、读不了的文件报成缺失、长路径输出超限；隐藏用例没有覆盖，也没有试零个或两个参数。
