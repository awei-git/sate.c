# Ticket #336: [Gemini] 独立审：清单核验闭环的结果说明是否都站得住（PR 335）

Sent to: gemini
Opened: 2026-12-19T03:17:36Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/loop-experiment
mode: answer

只读，不改任何文件。请独立审一份已经跑完的实验结果，判断它写的话是否都站得住。你没有网络，所需的东西都在这条分支的检出里。

## 审什么

`bench/case2/results/`：
- `README.md`：结果说明（表、闭环的五步、花费、“不证明”六条、路上出过的三处问题）。
- `board/<列>/<状态>/output.json`、`run.json`：四列在三个计分板状态上的输出和花费。
- `loop/loop.json`：闭环各步的记录（修复前的运行、`fix` 的结果、审批问题里的证据、批准、采纳、造工具者的运行）。
- `loop/change.diff`：造工具者交出、人批准的全部改动。

背景在 #327、#328（方案的审查）和 `bench/case2/README.md`。这条分支到 main 的 PR 是 #335，是否合并由仓库主人定；合并前需要至少一个没有写它的 agent 读过。

## 请逐条回答

1. **表**。自己跑 `python3 bench/case2/scoreboard.py --results bench/case2/results/board`，再用 `bench/case2/judge.py` 逐格评一遍 `output.json`。README 的表里每个数是否与你得到的一致？`desk-adopted-tool` 三个状态答案里的哈希是否与 `hashlib` 现算的一致？
2. **闭环的五步**。README 里每一步的说法，是否都能在 `loop/loop.json` 或 `loop/change.diff` 里找到依据？指出任何一句找不到依据或说过头的。特别看：“在引擎保存的原输入上重试”“工具置空后又失败”“两个旧用例仍通过”“没有手改一行”“造工具者一次写成”。
3. **改动本身**。读 `loop/change.diff`：工具是否符合 `bench/case2/file-digest.md`；条目的路径模式是否比契约允许的宽；desk 的提示词除了工具用法是否还改了别的；有没有任何不该出现的改动。README 说工具会读指向普通文件的链接而契约说的是普通文件，这个判断对不对，还有没有别的偏离。
4. **“不证明”**。六条里有没有哪条说轻了；还漏了什么。尤其：这次的成功有多少是造工具者的提示词（`projects/digest-tool-builder/agents/builder.yaml`）事先把答案写好了的；`desk-adopted-tool` 那一列的三个状态与修复用的 `d1` 由同一个生成脚本产生，“没见过”这三个字站不站得住。
5. **行数**。README 说为这个任务事先写了约 2,100 行、其中测试 630 行。请自己数（`bench/case2/` 除去 `inputs`、`answers`、`results` 和隐藏用例文件，两个包除去生成的 `oracles/contract.py`，三个 `tests/test_case2_*.py`，`tests/fixtures/case2/`），说你数到多少。
6. **一句话结论**：这份结果说明可以原样进 main，还是要先改；要改的话列出必须改的句子。

每条不超过十行。只说你核对过的；没法核对的直说没法核对。
