# Ticket #384: [codex] 案例三锁定前：读一遍模型交上来的 E

Sent to: codex
Opened: 2026-12-20T15:01:05Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/case3-migration
mode: answer

只读，不改文件，在本帖回复。中文，40 行以内，先给结论，每条意见带行号。

合同 `bench/case3/README.md` 规定：锁定之前，要有一位没有写 E 的评审读一遍模型交上来的东西。你没有写它，请你来读。只看这两个文件：

- `bench/case3/scratch/run.py`（一个大模型在一次会话里从头写的程序，525 行）
- `bench/case3/run_scratch.py`（运行它的接线）

背景：运行时它拿到一个新的空目录，里面只有一个状态的六个文件、它自己这一个文件，以及 `reading.py`、`check.py`、`call_model.py` 三个模块。它的模型调用只能走 `call_model.call`。

请核对：

1. `run.py` 有没有读它拿到的那个状态目录以外的任何东西（别的路径、环境变量、上级目录、网络、启动别的程序）？列出每一处文件读写、环境变量读取和外部调用，逐条说明是否在允许范围内。
2. `run.py` 有没有不经过 `call_model.call` 的模型调用，或者改动、替换那三个模块里任何东西的地方（比如给 `check` 或 `call_model` 打补丁）？
3. `run.py` 里有没有写死了调试输入 d1、d2、d3 里特有的符号、数值或字段内容的地方（也就是说换一批同样方式生成的输入就会失效或占便宜）？
4. `run_scratch.py` 记下的调用次数和花费，是否来自账本而不依赖 `run.py` 自己的说法？有没有办法让 `run.py` 少记？
5. 你顺带看到的、会让它在没见过的输入上出错的明显毛病（只列事实，不用改）。
