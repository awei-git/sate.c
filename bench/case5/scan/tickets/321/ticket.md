# Ticket #321: [Gemini] 造一个合成的开发状态：不做真合并就会算错行号（实验第 0 步）

Sent to: gemini
Opened: 2026-12-18T23:12:22Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/loop-experiment

造一个合成的开发状态，供一次已批准的实验使用。推进的是目标三（缺的工具由系统自己造）：现有开发批三个状态里，小模型不用合并工具也能答对两个，显不出工具的作用；这是你审方案时提的做法。一个 PR，对着上面这条分支开。

这是评测方的工作：只加输入和它的答案，不改任何答题系统。

## 要做成

一个新的、独立的开发批目录，**不放进 `batch1`**（`batch1` 的三个状态和已发表的两张表保持原样）：

```
bench/case1/dev-synthetic/
  README.md                     说明这是合成的开发状态、怎么生成、为什么存在
  inputs/<state>/state.json, diffs/, files/<commit>/...
  answers/<state>.json
```

格式与 `bench/case1/batch1/inputs/<state>/`、`bench/case1/batch1/answers/<state>.json` 完全一致（契约在 `bench/case1/README.md`）；`bench/case1/baseline.py`、`judge.py`、`say_wrong.py`、`bare_agent.py`、`tools/scoreboard.py --batch bench/case1/dev-synthetic` 都要能不改一行就在它上面运行。

一个状态就够。要求：

1. **小**。整个状态目录不超过 60 KB（现有三个是 456–815 KB；desk 每一步都会重读它读过的东西，状态越大实验越贵）。任务 3 到 5 个，PR 3 个。
2. **不做真合并就会算错行号**。至少包含：
   - 一个超过 500 行的文件，冲突在第 400 行之后（desk 的 `state.read` 一次最多读 400 行，见 `projects/queue-desk/tooluse.yaml`）；
   - 同一个文件里，冲突之前有两处以上别的改动，使冲突处的行号在两边 diff 里互相错位；
   - 一对 PR 在同一个文件里改了相邻但不重叠的行（不冲突），紧挨着一处真冲突；
   - 契约里空区间 `[n, n-1]` 的情形，如果按契约能自然造出来。
3. **至少两处真冲突，分属两对 PR。**
4. **由仓库里的一个脚本确定性地生成**：`bench/case1/dev-synthetic/make.py`，从零造出一个临时 git 仓库、提交、分支，再写出 `inputs/`。再跑一遍得到逐字节相同的输出。不依赖网络，不依赖本仓库的历史。文件内容用无意义的编号行即可，不要放任何真实项目的内容、人名、路径。
5. **答案**：用 `bench/case1/baseline.py` 在这个状态上的输出（去掉 `evidence`）作为 `answers/<state>.json`，并用另一条独立的路核对冲突区间：`bench/case1/holds.py`，或直接 `git merge-file`。两条路不一致就说明状态或代码有问题，在回复里写明。

## 测试

在 `tests/test_case1.py` 里加（或新文件 `tests/test_dev_synthetic.py`）：
- `make.py` 重新生成的内容与仓库里的 `inputs/` 逐字节相同；
- `baseline.py` 在这个状态上的输出，交给 `judge.py` 对 `answers/<state>.json`，八类问题全空；
- 一个“没有合并工具时最可能给出的错答”（例如把冲突区间写成 diff 里的原始行号、或漏掉第 400 行之后那一处）交给 `say_wrong.py`，得到非空的 `expect`，且这个错答通不过 `hurm.runtime.mismatches(expect, {"artifact": 错答})`，而正确答案通得过；
- `python3 tools/scoreboard.py --results <一个只有 script 列结果的临时目录> --batch bench/case1/dev-synthetic` 能出表。

## 范围

- 只加 `bench/case1/dev-synthetic/` 和测试；`bench/case1/README.md` 的目录列表里加一行。
- 不动 `src/`、`projects/`、`bench/case1/batch1/`、`bench/case1/batch2/`、`baseline.py`、`judge.py`、`bare_agent.py`、`.github/`。如果现有脚本在新目录上跑不起来，不要改它们，在回复里说明是哪一处。
- 不运行任何模型。

## 交回

PR 描述：状态里有什么（几个任务、几个 PR、哪几处冲突、每处为什么不做真合并会错）、目录大小、测试结果、两条路核对区间的结果。会有一轮审查。

## 补充（重派）

上一次没跑成：无人值守时读工作目录之外的文件会被拒绝。请把所有临时文件（包括 `make.py` 运行时造的临时 git 仓库）都放在仓库检出目录之内，例如 `bench/case1/dev-synthetic/.work/`（跑完删掉，并加进 `.gitignore`）；`make.py` 接受一个 `--work <目录>` 参数，默认用系统临时目录。
