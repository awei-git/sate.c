# Ticket #363: [Codex] 0.2.0 发布报告：核对两个改写系统的八条说法

Sent to: codex
Opened: 2026-12-19T20:25:15Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/release-0.2.0
mode: answer

只读，不改任何文件。只看 `projects/code-writer`、`projects/airline-desk` 两个文件夹，以及 `tests/fixtures/replies/code-writer.yaml`、`tests/fixtures/replies/airline-desk.yaml`、`tests/test_run.py` 里提到这两个包的测试。不用读别处。

下面八条说法出自发布报告。请逐条判：对、部分对、不对，各给一行依据（文件和行）。

1. `projects/code-writer` 是开源项目 gpt-engineer 的改写，包里全是 YAML，共 237 行。
2. `projects/airline-desk` 是开源项目 swarm 里航空客服示例的改写，包里全是 YAML，共 543 行。
3. code-writer 的回归题是 gpt-engineer 小基准里文件工具做得了的 5 题。
4. airline-desk 的回归题是 swarm 自带的 8 道分流题。
5. 原项目 gpt-engineer 只在跑基准时事后检查输出；改写后每次运行当场验收。
6. 原项目 swarm 让一个没校准的模型当裁判；改写后裁判要先在人判过的样题上达标，它的意见才算数。
7. 两个包的回归题都在真实模型上跑过，回复存在上面两个 yaml 里，测试每次重放。
8. 两个包都接好了出错后的改进（各有一个改进者 agent）；airline-desk 设成改动以拉取请求提交；这两个文件里没有改进者的任何一次录下的回复。

最后一句话：哪几条要改，怎么改。用中文写，40 行以内。
