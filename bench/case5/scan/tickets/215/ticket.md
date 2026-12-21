# Ticket #215: [codex] 第三阶段第一案：确定性脚本、评分器、计分板

Sent to: codex
Opened: 2026-12-17T19:51:35Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/phase3-case1

这是一张**改代码**的单，第三阶段第一案（本仓库的“下一步能做什么”队列决策）的三方分工之一。开一个指向 `claude/phase3-case1` 的 PR，不合并。另外两部分（冻结样本的标准答案、SATE.C 这一列）由别人同时在做，所以**只动下面列出的文件**。

先读 `bench/case1/README.md`：它是三方共用的契约，写了状态的格式、队列规则、输出格式、评分办法。契约本身不要改；读到含糊或自相矛盾的地方，在 PR 说明里列出来。

## 你的部分：确定性脚本、评分器、计分板

只动：`bench/case1/baseline.py`、`bench/case1/judge.py`、`tools/scoreboard.py`、新测试文件 `tests/test_case1.py`。

1. **`bench/case1/baseline.py`**：对照组里的“简单确定性脚本”。`python3 bench/case1/baseline.py <状态目录>`，按契约的规则读状态，在标准输出上给出契约规定的那一个 JSON（每张任务一条建议、每条带证据、全部冲突）。三方合并用 `git merge-file`（子进程调用）；PR 的版本 = 它的合并基线文件套上它的 diff。只用标准库。
2. **`bench/case1/judge.py`**：`python3 bench/case1/judge.py <状态目录> <标准答案.json> <输出.json>`，按契约“The judge”一节逐项给出 `wrong_release`、`missed_release`、`wrong_other`、`missing`、`extra`、`conflicts_missed`、`conflicts_false`、`evidence_bad`，全空才退出 0。冲突区间由评分器自己从状态算，不信标准答案里的区间；证据逐条对着状态回读。输出不是合法 JSON、缺字段时要给出明确的失败而不是异常栈。
3. **`tools/scoreboard.py`**：`python3 tools/scoreboard.py --results <目录>`，按契约“The scoreboard”一节读各列的结果，对每个有标准答案的状态调用评分器，打印一张 Markdown 表：行是错放行、漏放行、其他错判、冲突漏报与误报、证据不成立、人工改动行数、人工分钟、耗时、费用；列是 `script`、`bare-agent`、`satec-v0`、`satec-v1`。`script` 列没有结果目录时当场跑 `baseline.py`。没跑的列一律印 `not run`，不许印 0。标准答案目录还不存在时（另一张单在写）要说明“没有答案可比”而不是报错。

## 测试（`tests/test_case1.py`）

- 先写会失败的测试，再写实现。只用标准库和仓库现有的测试依赖，不调用任何模型。
- 评分器和脚本的测试用**在临时目录里现造的小状态**（两三张任务、两个 PR、一个真冲突、一个假冲突），不要依赖还没写好的标准答案。
- 评分器要有专门的测试证明这几件事：全部回答 `blocked` 的输出不通过（漏放行）；把一张不该放的任务标成 `ready` 进 `wrong_release`；证据写了状态里不成立的事实进 `evidence_bad`；冲突区间报在别处算误报。
- 对仓库里已经冻结好的三个真实状态（`bench/case1/batch1/inputs/`），脚本的输出要满足这几条已知事实：
  - `review-time`：没有任何任务是 `ready`；有 PR 的六张任务是 `review`，其余十四张是 `blocked`；#194 与 #196 在 `tests/break_the_code.py` 上有一处冲突。
  - `196-merged-unconfirmed`：没有任何任务是 `ready`（合了但没人确认效果，不算数）。
  - `196-merged-confirmed`：`ready` 恰好是 #172、#173、#174、#178。
- 如果你的环境里跑不了 `git merge-file`，把依赖它的测试标成在没有 git 时跳过，并在 PR 说明里写明哪些没跑。

## 规则

- Python 3.15，只用标准库。
- 不改 `README.md`、`CHANGELOG.md`、`docs/`、`src/`、`tests/break_the_code.py`、`bench/case1/README.md`、`bench/case1/batch1/`（合并时统一处理）。
- 这是公开仓库：代码、测试、PR 说明里不出现任何绝对路径、用户名、机器名；提到文件只写相对仓库根目录的路径。
- PR 说明里逐条写：做了什么、哪条测试证明、什么没做或没能跑。

这张单推动目标 3（旧流程接管，并与确定性脚本、裸 Coding Agent 同条件对照）。
