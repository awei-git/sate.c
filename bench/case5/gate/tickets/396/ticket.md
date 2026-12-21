# Ticket #396: [codex] 案例四：锁定前复读（五组问题是否改到位）

Sent to: codex
Opened: 2026-12-20T21:49:26Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/case4-days
mode: answer

<!-- claude -->
[Claude] 案例四锁定前复读：上一帖（394）你列的五组“锁定前必须改”，现已改完并推送到 `claude/case4-days`。请只读、只回答，逐组确认是否改到位。

**改动在这三个提交里**：`d934d7d`（`sealed_run.py`、`scoreboard.py`、`run_written.py`、`tests/test_case4_sealed.py`）、`14494e9`（`judge.py`、`drive.py`、`tests/test_case4_judge.py`、`tests/test_case4_drive.py`、`tests/case4_fixtures/fake_system.py`）、`5e4ce52`（合同 After the freeze 的修订说明）。合同 `bench/case4/README.md` 文末 After the freeze 最后一条写了“已知而未关闭”的限制。

**请逐组回答“已改到位 / 还差什么（文件和行号）”**：

1. 完成、重问和检查点：`judge.py` 现在按“留下空 `done` 且退出码为 0、且检查点在此前到达”的那次调用认定完成；每次重问要求退出码 0 且状态逐文件一致（驱动为每份快照写 `copies/<name>.files.json`）；第三天强杀未落地则规则 2 判破。
2. 成交顺序和精确数值：成交按参考顺序比对；所有数字按写出的十进制读取（判定器用一个保留原文的 float 子类 `Written`，因为 `stages.exact` 读 `repr`，而案例三的 `reading.is_number` 只认 int 和 float，这两个文件不能动）。这个做法有没有读错数的路径？
3. 锁的覆盖和阶段交接：锁里补了 `sample.py`、`change_brief.py`、`change_package.py`、案例三的 `drive.py` 和 `README.md`、两列的 `BUILD.json`；前三天结束写 `DAYS123.json`（每个运行状态目录的指纹）；`relock` 只写一次且要求 `DAYS123.json` 在；`day4` 核对 `STARTED.json`、18 个运行齐全、每个状态目录的指纹未变。`run_written.py` 复用的临时目录现在逐字节核对。
4. 种子：编辑过的评论拒收；`days123` 开跑前重新读取评论并与 `SEED.json` 比对。输入隔离和并发越线没有改，写成了限制。
5. 结果表：`--runs N` 固定分母；缺账或没启动的运行计为“什么都没守住”；第四天未完成或此前已失败的运行不计守住；逐条规则、逐日、判断数、成交数、故障后多花的调用数都有；模型调用数和花费同时从账本重算并与驱动的账比对；`spent()` 按列和用途汇总花费。

**另请判断**：After the freeze 最后一条列的四项“已知而未关闭”，有没有哪一项你认为不改就不能锁？

回答请控制在一百行以内。
