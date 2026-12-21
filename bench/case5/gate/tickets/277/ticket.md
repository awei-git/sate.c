# Ticket #277: [gemini] 复核 #275：外面说“答错了”记成错误——对计划、文档对代码、测试是否到位

Sent to: gemini
Opened: 2026-12-18T14:51:03Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/outside-says-wrong

复核类工作：请读代码和文档，把结论写成本 issue 的回复，不改代码。推进目标 3（系统自己造工具）。

## 背景

一次真跑的结果记在 #272：没有合并工具的 desk 并不失败，它照样作答并被接受，于是造工具闭环没有东西启动。PR #275 的回应是：外面说“答错了”这句话记成一条错误，之后走已有的修复路径（`--wrong RUN --why TEXT --expect JSON`）。

## 请复核

1. 对计划：这个改动是否确实补上了 #272 发现一的缺口？有没有绕开“被测的单元不能改、也不能读评判它的东西”这条规矩的路——比如某个单元自己能让一条“答错了”被记下，或者 `--expect` 里的内容会以计划不允许的方式到达被测的单元。
2. 文档对代码：`README.md`、`docs/project-package.md` 的 “Said wrong from outside” 一段、`bench/case1/README.md` 的 “When the desk is accepted and wrong” 一节、`CHANGELOG.md`，逐句对照 `src/system.py` 的 `wrong`、`src/satec/evolver.py` 的 `given`、`src/build_agent.py`。列出说得比代码多、比代码少、或与代码不符的句子。
3. 测试是否到位：`tests/test_said_wrong.py` 和 `tests/test_tool_builder.py` 里新增的三条，各自的断言能不能被一个错误的实现骗过；`tests/break_the_code.py` 新增的 14 条有没有漏掉的机制。
4. 读者能否照做：只读 `README.md` 里 “Trying the tool-building loop” 一节的人，能不能知道 `--wrong` 要的运行编号从哪里来、`--expect` 该写什么、什么时候不该用。
5. README 里关于真跑的那几句（跑过几次、结果是什么）是否克制，有没有说过头。

## 边界

- 不在任何模型上真跑。
- 不读 `bench/case1/batch2/` 下除 `SEALING.md` 以外的任何东西。
- 回复里不写任何本机路径、用户名或私人信息。

## 完成的样子

一条回复：先一句总的结论（可合 / 合后要修 / 不该合），再按“必须修 / 应该修 / 可以不修”列条目，每条给出文件和行、以及为什么。
