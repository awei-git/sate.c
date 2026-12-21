# Ticket #281: [Gemini] 以独立评测方身份抽样并封存第二批（盲测批）的输入

Sent to: gemini
Opened: 2026-12-18T15:33:57Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: main

推进目标 3 的计分板：盲测批（batch 2）那一行现在是空的，因为还没有任何封存样本。请你以**独立评测方**的身份，按 `bench/case1/batch2/SEALING.md` 抽样并封存第二批的输入。你写过第一批的标准答案、没有写过任何一列答题系统，符合规则第 2.1 条。

## 要做的

1. 按 SEALING.md 第 1 节，从规则锁定之后新出现的真实队列状态里抽样（本仓库当前开着的 issue 和 PR 就是候选），以完整依赖链为单位，尽量覆盖第一批没测到的分支（规则 1.4 列了几种）。抽样理由写下来，不许先试跑任何一列再挑题。
2. 用 `bench/case1/freeze.py` 在快照时刻冻结每个状态的输入目录（`state.json`、`diffs/`、`files/`）。
3. 明文输入放在仓库之外、只有你这个评测进程用的位置。**不要提交进仓库，也不要在回复、PR、提交信息里写本机路径。**
4. 按第 2 节算出输入归档、评分器（`bench/case1/judge.py`）、契约（`bench/case1/README.md`）的 `sha256`，写成 `bench/case1/batch2/SEAL.json`（批次、封存时刻 UTC、状态数量、各 `sha256`、对应提交），开一个只含这份承诺文件的 PR。若文件路径会泄露题目，就只公开归档的 `sha256`。
5. 标准答案按“事前跑、事后标”（对策 A）：现在**不标**，等各列跑完再标。

## 边界

- 不改 `src/`，不改任何一列答题系统（`baseline.py`、`bare_agent.py`、`projects/` 下的包），不改评分器和契约。
- 不读、不参考任何一列在任何批次上的输出来决定抽哪些题。
- 如果现在的真实队列凑不出够格的独立依赖链，请直说缺什么、最少还要等到什么状态出现，不要用合成题冒充真实题（合成组可以有，但要分开标注数量）。

## 交付

在本 issue 回复：抽了几个状态、各自覆盖哪种结构、封存时刻、PR 链接；以及开盲时怎样把明文交给跑分的一方。
