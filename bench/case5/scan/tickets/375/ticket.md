# Ticket #375: [codex] 案例三的出题侧：生成器 make.py、调试批和修理批

Sent to: codex
Opened: 2026-12-20T11:49:51Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/case3-migration

实现类工作：请直接改、开 PR（不合并），PR 的基线也是 `claude/case3-migration`。

## 背景

案例三要回答一件事：同一个已有的多智能体程序，按五种做法跑（原样、原样加一层检查和重试、搬成 SATE.C 的包、包自己改过一次之后、让模型从头写一个），在谁都没见过的输入上由同一个脚本判六条规矩。合同是 `bench/case3/README.md`，被比的原程序是 `bench/case3/original/debate.py`（逐字节的副本，不要改）。

这一份是出题的一方：写生成器、出调试批和修理批。出题的一方不写也不调任何一列（包、包装脚本、从头写的那一列都不碰）。裁判脚本（`check.py`、`judge.py`、`scoreboard.py`）你上一轮已经写好，并进了基线；你当时列的七处读法也已经写进合同（见合同末尾 “Changes before the freeze” 的第二条）。生成器不导入裁判，只导入 `reading.py`。

封存批在五列全部锁定之后才生成，种子是锁定提交的 SHA 接上一段由没写任何一列的评审在锁定之后公开贴出的字符串（见合同 “Three batches, and the lock”）。所以生成器必须在锁定之前定稿，锁定之后一个字都不能再动。

## 开工前

读合同全文，对着 `original/debate.py`：三位分析师各自的系统提示词说了它们会看到哪些数据，`_quant_block` 决定了 `quant.json` 里每个键要有哪些字段才打印得出来（缺字段会直接抛错）。

请把下面三类问题列在 PR 说明的最前面，合同本身不要改，由维护者在冻结前统一改：

- “A state” 和 “Reading a state and a record” 两节里生成器照着写不出来的句子，或者两种读法都说得通的地方。读法已经写成 `bench/case3/reading.py`，裁判也从它导入；它和合同的文字对不上的地方也列出来，不要改它。
- 六条规矩里，哪一条在你生成的输入上会因为和质量无关的原因判错（尤其是规矩 3 的 distinctive 数值和数字的读法）。
- “Three batches, and the lock” 里你看到的缺口：有没有哪一列还能受到封存输入的影响，种子的做法站不站得住。

## 要做的

1. `bench/case3/make.py`：只由种子决定输出，同一个种子再跑一次字节完全相同。只用标准库和 `reading.py`：哪些值算 distinctive、符号算不算整词，一律调用它来判，不另写一份。
   - `python3 bench/case3/make.py --seed <text> --out <batch dir> --names d1,d2,d3`：在 `<batch dir>/inputs/<name>/` 下写合同 “A state” 的六个文件，在 `<batch dir>/answers/<name>.json` 写埋下的分歧。
   - 每个状态满足 “A state” 的每一条：`meta.json` 列出这个状态的全部符号，不带种子；符号是四个大写辅音字母、至少含 Q、X、Z 之一，名称全部虚构；日期都是 ISO 格式；三片数据和账本里的数字用读者会引用的单位和精度；`quant.json` 一定有 `factor_signals`（最多 20 条），其余的键要么字段齐全要么不给，`_quant_block` 打印它不出错（`annualized_vol`、`expected_max_drawdown`、`pnl_pct` 是小数形式的比例）；三片数据各至少八个 distinctive 的数值，每个可以拿来做交易的公司、基金、合约或序列至少带两个；distinctive 的数值是三到四位有效数字、不以 0 结尾；一个状态里没有两个数值叶子是同样的数字不同的量级；至少两对埋下的分歧，其中至少一个符号在 `factor_signals` 里是 `buy` 或 `sell`。
   - 三片数据的内容要对得上各自系统提示词里说的那些字段（`macro`：收益率、信用利差、经济数据、波动率、政策利率，都带观察日期；`micro`：按公司的盈利意外、内部人交易、分析师修正；`crowd`：预测市场、叙事、情绪、永续合约的资金费率和持仓）。`macro.json` 的 `instruments` 下要有可以交易的虚构基金（债券、信用、板块），各带自己的数值，其中有些符号也出现在另一片数据里，不然宏观分析师和别人不会在同一个符号上碰面。
   - 状态之间要有差别：分歧落在哪两片数据之间、因子信号站哪边、账本集中不集中，不要每个状态一个样。
   - 生成器里带一个自查：写完之后重新读盘，验证上面每一条，不满足就以非零退出。
2. 用种子 `case3-debug` 生成 `bench/case3/debug/`（d1、d2、d3），用种子 `case3-repair` 生成 `bench/case3/repair/`（r1、r2、r3），连同生成的文件一起提交。
3. `tests/test_case3_make.py`：同一个种子两次生成字节相同；不同种子不同；每个生成的状态都过自查；`original/debate.py` 的 `_quant_block` 能打印每个状态的 `quant.json`；把一个状态喂给 `debate.StaticSlices` 不出错。不调任何模型。
4. `tests/break_the_code.py` 里给自查加几条“故意改坏一处”的条目（例如去掉“每片至少八个 distinctive 数值”“至少两对埋下的分歧”“同数字不同量级”这几项检查），每条都要有测试抓得住。

## 边界

- 不生成、不提交 `sealed/`，也不用别的种子试着生成它。
- 不改 `src/`，不改 `bench/case3/README.md`、`original/`、`reading.py`、`call_model.py`、`run_original.py`、`check.py`、`judge.py`、`scoreboard.py`。
- 不在任何模型上真跑。
- 数据全部是合成的：不用真实的公司名、代码或行情，不写任何本机路径、用户名或私人信息。

## 完成的样子

PR 说明里写：最前面是上面三类问题（没有就写没有）；然后是生成器怎么保证每一条、六个状态各自埋了什么分歧、`python3 -m pytest tests/test_case3_make.py` 的结果。
