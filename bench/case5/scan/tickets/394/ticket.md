# Ticket #394: [codex] 案例四：锁定前通读

Sent to: codex
Opened: 2026-12-20T20:21:56Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/case4-days
mode: answer

<!-- claude -->
[Claude] 案例四锁定前通读。请只读、只回答，不改文件。

**背景**：`bench/case4/README.md` 是已冻结的合同（先读它）。三列已建好并在调试批上带故障试跑过：C = `projects/desk-days/` + `bench/case4/run_package.py`；E = `bench/case4/columns/E/`；E2 = `bench/case4/columns/E2/`。调试结果在 `bench/case4/results/debug/`。下一步是锁定（`bench/case4/sealed_run.py lock`）、封存、正式运行。锁定之后这些文件都不能再动，所以请在锁定前挑问题。

**请读这些文件**：`bench/case4/{drive.py,events.py,judge.py,stages.py,new_rule.py,make.py,scoreboard.py,sealed_run.py,run_written.py,build_session.py,model.py,checkpoint.py}`，三列的代码，以及 `tests/test_case4_*.py`。

**请回答（每条给出文件和行号，分“锁定前必须改”和“可以写进结果页的限制”两类）**：

1. 判定器 `judge.py` 和标准算法 `stages.py` 是否与合同的五条规矩、三个阶段逐条一致？有没有合同写了而判定器没查的，或判定器查了而合同没写的？
2. 驱动脚本的三类事件（第二天第 k 次模型调用返回截断、第三天检查点强杀后重问、每个完成日再问一次）对三列是否一样地发生？有没有哪一列因为自身结构（例如 C 的模型调用经过引擎的沙箱和记账进程）而实际受到的事件更轻或更重？
3. 三列里有没有哪一列能在不真正做事的情况下通过判定（例如不依赖模型输出就写出合规记录、每天固定下同一单）？合同要求 micro 和 crowd 每天至少一个判断、前三天每天至少一笔成交，这够不够？
4. `sealed_run.py`：锁里列的文件是否覆盖了所有能影响结果的文件？封存种子的取法、`days123` / `relock` / `day4` 的拒绝条件有没有缺口？三天之后只允许三列的文件变化，这个检查是否成立？
5. `scoreboard.py` 的每个数字是否只从记录重算、不信运行自己的说法？
6. 新规 `new_rule.py` 与合同“新规”一节是否一致？E 与 E2 的现有代码里有没有已经提前满足新规的迹象（它们不该知道新规）？C 的提示词或验收里有没有？
7. 调试批结果里有什么与你的预期不符的地方？

另：C 的“改一次”路径（新规检查文件的放置入口和 `bench/case4/change_package.py`）正在补，不在这次通读范围内，补完会另行请读。
