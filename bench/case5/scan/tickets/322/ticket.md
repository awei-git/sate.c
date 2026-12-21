# Ticket #322: [Codex] 接线脚本加三个选项、一个只调用公开命令的驱动（实验第 0 步）

Sent to: codex
Opened: 2026-12-18T23:12:23Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/loop-experiment

为一次已批准的实验做准备：让“从一条错答到工具被采纳”能只用公开命令走完。推进的是目标三（缺的工具由系统自己造）。一个 PR，对着上面这条分支开。**不动 `src/`**，不运行任何模型。

## 背景

`bench/case1/wire.py` 把 `projects/queue-desk`（desk，没有合并工具）和 `projects/tool-builder`（造工具者）接成一个可以自己修的系统。`bench/case1/README.md` 的 “When the desk is accepted and wrong” 一节写了外部怎么说一个被接受的答案是错的（`judge.py` → `say_wrong.py` → `--wrong` → `--fix`），`confirm_fix.py` 说一次修复能不能计入计分板。

读方案的两家指出，照现在的样子真跑会断在三处，都在 `bench/` 和包这一侧：

1. 造工具者的模型写死是最小的（`projects/tool-builder/agents/builder.yaml` 的 `model: weak`），`wire.py` 没有办法换。
2. `--fix` 里造工具者的运行和 desk 的十几次现场重跑（原版、候选、置空、终验）都记在 desk 这个包的同一本账上：`wire.py --money` 给的上限、以及 `projects/queue-desk/runtime.yaml` 里 `model_calls` 的 `hard_cap: 90`、`tool_calls` 的上限，会把修复掐停在半路。
3. 没有一个把这几条命令按次序串起来的东西，上一次是靠一个伸进引擎内部的本地脚本拼的。

## 要做成

### 一、`bench/case1/wire.py` 加选项

- `--builder-model <weak|strong>`：改接线后那份 `tool-builder/agents/builder.yaml` 里的那一行。不给就不改。
- `--model-calls <n>`、`--tool-calls <n>`：像 `--money` 一样改接线后 desk 的 `runtime.yaml` 里对应维度的 `hard_cap`（`warning` 取它的八成，取整）。不给就不改。
- 原有的 `--money` 不变。找不到要替换的那一行就像现在一样报错退出。
- 文件头的说明和 `bench/case1/README.md` 里讲 `wire.py` 的地方相应更新，写明：这些上限同时管一次普通运行和一次 `--fix`（后者要让 desk 现场跑十几次），所以要走修复就得把上限给够。

### 二、`bench/case1/loop.py`：只调用公开命令的驱动

用 `subprocess` 调用 `python3 src/build_agentic_system.py …` 和 `bench/case1/` 下现有的脚本；**不 import `src/` 里的任何模块，不读写状态目录里引擎自己的文件**（读取用来汇报的除外：运行记录、`human/` 下的问题文件）。三个子命令：

- `loop.py run <wired desk> --state <状态目录> --world <inputs/state> --answer <answers/state.json> --out <结果目录>`
  跑一次任务（任务是 `{"state": "<world 目录名>"}`，与 `bench/case1/README.md` 里的写法一致），把输出和这次运行的花费按 `tools/scoreboard.py` 认的形式写进 `<结果目录>/<state>/output.json`、`run.json`，再用 `judge.py` 评分，打印一行 JSON：运行 id、状态、评分的各类计数、花费。
- `loop.py fix <wired desk> --state … --world … --answer … --run <运行 id> --output <output.json>`
  `say_wrong.py` 得到 `why` 和 `expect`；`expect` 为空就停下并说明（这种错引擎不会交给造工具者）；否则 `--wrong … --why … --expect …`，再 `--fix`；然后找出 `human/` 下没答的那个问题，跑 `confirm_fix.py`，打印一行 JSON：错误 id、问题文件的路径、`confirm_fix` 的结果、这一步的花费。不替人回答问题。
- `loop.py adopt <wired desk> --state … --world …`
  人答完之后再跑一次 `--fix` 让引擎落地，打印一行 JSON：采纳的结果（从 `--fix` 的输出或修复记录里取）。

要求：
- 开头先检查 PATH 上的 `python3` 能 `import yaml`（包里的脚本工具按入口的写法用 PATH 上的 `python3` 启动，造工具者的检查脚本需要它）；不能就用一句话说明并以 2 退出。`bench/case1/README.md` 里写明这条环境要求。
- 每个子命令的花费从引擎写下的运行记录或账里读，不自己估。读不到就写 `null`，不要编。
- 任何一步的命令失败，原样带出它的退出码和标准错误的最后几行，不吞掉。
- 怎么回答 `human/` 下的问题：读 `src/hurm/human.py` 和 `docs/project-package.md`，把“人该怎么批准”这一步的确切办法（写哪个文件、什么内容，或哪条命令）写进 `bench/case1/README.md` 新的一小节 “The loop, end to end”，连同三条子命令的用法。

### 三、测试（不花钱）

新文件 `tests/test_loop.py`。`tests/test_tool_builder.py` 里的 `said_wrong(..., from_judge=True)` 已经用录好的回复走过同一条链，照它的办法准备录好的回复（`--replies`），用子进程把 `run` → `fix` → （测试里代替人写下批准）→ `adopt` 走一遍，断言：`fix` 打印出问题文件且 `confirm_fix` 的 `counted` 为真；`adopt` 之后 desk 的包里有了新工具；`wire.py` 三个新选项各改对了那一行。如果公开命令在录好的回复下走不通这条链，不要改 `src/`，在回复里写明断在哪一步、报什么。

## 做到什么算完

`python3 -m pytest -q` 全部通过；`python3 tools/check_docs.py` 0 个问题；`src/` 没有改动。

## 交回

PR 描述：三部分各做了什么、测试结果、公开命令走不通的地方（如果有）。会有一轮审查。
