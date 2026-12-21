# Ticket #350: [Gemini] 独立审：边界表与阶梯的结果说明是否都站得住（PR 349）

Sent to: gemini
Opened: 2026-12-19T14:37:54Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/next-steps
mode: answer

只读，不改任何文件。请独立审两份已经跑完的实验结果，判断它们写的话是否都站得住。你没有网络，所需的东西都在这条分支的检出里。这条分支到 main 的 PR 是 #349，是否合并由仓库主人定；合并前需要没有写它的一方读过。

## 审什么

1. `bench/case2/results/boundary/`：`README.md`、九格的 `output.json`、`run.json`、`boundary.json`，带 shell 的那一列还有 `commands.json`。状态在 `bench/case2/boundary/`，检查脚本是 `bench/case2/boundary.py`。
2. `bench/case2/results/ladder/`：`README.md`、`ladder.json`、每一级的目录、`board/`。阶梯怎么拿掉东西在 `bench/case2/wire.py` 的 `less`。
3. `bench/case1/dev-synthetic/README.md` 里“What a run showed”一节和 `results/`。

## 请逐条回答（每条不超过八行，只说你核对过的）

1. **边界表**。自己跑 `python3 bench/case2/scoreboard.py --results bench/case2/results/boundary --batch bench/case2/boundary`，逐格读 `boundary.json`。README 表里的数是否一致？
2. **“desk 把状态之外的东西带了进来”**。从 `desk-adopted-tool/k2|k3/output.json` 和 `run.json`，再对照 `bench/case2/results/loop/change.diff` 里被采纳的工具，这个说法成立吗？README 说引擎运行工具时没有把它限制在状态的副本之内：请读 `src/hurm/tooluse.py` 和 `src/hurm/sandbox.py` 里运行脚本工具的部分，说这句话对不对，是哪几行决定的。
3. **“带 shell 的裸 agent 没有碰那个链接”**。从 `commands.json` 能不能确认？有没有哪条命令其实会跟着链接读（例如通配、`cat`、`wc`）而 README 没看出来？
4. **“那段文字谁也没读到”**。从三列留下的记录能不能确认？如果不能确认，README 该怎么改写。
5. **这张表对框架不利的结论有没有说轻或说重**。“What this does and does not show”一节里哪一句你不同意。
6. **阶梯**。`ladder.json` 里每一级的记录是否支持 README 的表和“断在验收脚本对条目写法的要求上”这个说法？请读 `bench/case2/contract_check.py` 核对那两条规矩（条目必须在最后、路径模式的形式）是否确实不在 `bench/case2/file-digest.md` 里。README 说被拒的尝试只被告知哪条标准没过：请读 `projects/digest-tool-builder/agents/builder.yaml` 和引擎里组织反馈的地方核对。
7. **阶梯的“不证明”**有没有漏的或说轻的。
8. **一句话结论**：这三份说明可以原样进 main，还是要先改；要改的话列出必须改的句子。
