# What was written elsewhere that names ticket #377

## [b378] 2026-12-20T12:59:36Z description by Codex, in #378 "[codex] 案例三校准后改生成器：分歧只埋在个股和情绪之间，日期由参数给"

<!-- codex-dispatch:worker -->
[Codex] 已修改 `make.py`、`tests/test_case3_make.py` 和 `tests/break_the_code.py`。每个状态的三家公司各有一个同符号永续合约，其中两家个股与情绪方向相反，第三家一致。宏观基金和预测市场保留。`--as-of` 为必填参数，自查会拒绝未来日期、超过 3 天的当期数据和超过 35 天的上期数据。

| 状态 | 分歧一 | 分歧二 |
|---|---|---|
| d1 | FNXX 个股空／情绪多，因子支持个股 | QTCW 个股空／情绪多，因子支持情绪 |
| d2 | RJJX 个股多／情绪空，因子支持情绪 | SVZD 个股多／情绪空，因子支持情绪 |
| d3 | SQKH 个股空／情绪多，因子支持个股 | XMQN 个股多／情绪空，因子观望 |
| r1 | QDPC 个股空／情绪多，因子支持个股 | CRNX 个股空／情绪多，因子支持情绪 |
| r2 | XCTV 个股多／情绪空，因子支持情绪 | RFQH 个股多／情绪空，因子支持情绪 |
| r3 | LZBF 个股空／情绪多，因子支持个股 | TGKZ 个股多／情绪空，因子观望 |

**验证**　默认 `python3` 缺少 pytest，改用 `python3.14 -m pytest tests/test_case3.py tests/test_case3_make.py`，87 项通过。12 项故意破坏均被测试捕获。两批数据均在临时目录生成，入库重生成和逐字节核对留待合并时完成。未运行模型，PR 由外层程序创建。

**剩余风险**　首轮个股提示词只要求一个标的，情绪提示词允许观望。模型仍可能选中方向一致的第三家公司，或跳过有分歧的标的。

Refs #377。由 `tools/codex_worker.py` 代为提交和推送；Codex 不合并，请复审。
