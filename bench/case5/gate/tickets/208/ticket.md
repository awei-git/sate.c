# Ticket #208: [codex] 修复 #205：往包里写的路都关上，碰到就停下并问人

Sent to: codex
Opened: 2026-12-17T18:34:29Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/codex, queue/completed

## What was asked

base: claude/204-phase2

这是一张**改代码**的单：在 #205 的分支 `claude/204-phase2` 上修复评审（#206、#207）和验收实测找到的一部分问题，开一个指向 `claude/204-phase2` 的 PR，不合并。另外两部分由别人同时在修，所以**只动下面列出的文件**，别的文件即使看到问题也只在 PR 说明里写出来。

## 规则

- 每一条先写一个会失败的测试，再改代码让它通过；测试只用录制回复和替身脚本，不调用付费模型。
- 每个新机制在 `tests/break_the_code.py` 的列表**末尾**加一条变异条目（把那行改坏，对应的测试必须失败），并实际跑过对应的不变量组确认被抓住。
- 不加新的 YAML 检查类型、新的工具类型、新的清单字段。
- 不改 `CHANGELOG.md`（合并时统一写）。
- 这是公开仓库：代码、测试、PR 说明里不出现任何绝对路径、用户名、机器名；提到文件只写相对仓库根目录的路径。
- PR 说明里逐条写：改了什么、哪条测试证明、有什么没做。

## 你的部分：往包里写的每一条路都关上，碰到就当场停下并问人

只动：`src/interface.py`、`src/hurm/candidate.py`、`src/sate/act.py`、`src/hurm/human.py`，新测试文件 `tests/test_protected.py`，以及 `tests/break_the_code.py` 末尾。

1. **`protected()` 能被绕过（#207 的 M2，已复现）。** `src/interface.py` 的 `protected()` 只拿调用方写的原始路径去比包的位置：
   - world 里有一个指向包的链接 `alias -> pkg` 时，`protected(runtime, "alias/oracles/check.py")` 是 `False`，写工具的 `paths` 又放行，任务被接受后这次写会交付进真正的包。
   - 包目录名含重音字符时，换一种 Unicode 写法（NFC / NFD）同样绕过。
   - `src/sate/act.py` 里整段代理运行带回的改动用的是同一个判断，有同样的问题。
   要求：按路径实际通到的位置和同一种 Unicode 写法来判断；`Candidate._put` 在交付前再判一次，属于包的文件一律不交付并在 Output 里说明。
2. **工具往包里写被拒之后，任务还在继续（#206 第 2 条、#207 的 D2）。** 现在抛的是 `BadCall`，Act 会把它当成普通的工具错误，模型可以接着调用。要求：和“检查脚本在磁盘上被改过”那条路一样，当场停下（`HumanStop`），Output 是 `stopped`。
3. **`Human.freeze()` 只记了一行日志，没有人能答的问题（#206 第 2 条、#207 文档不一致第 2 条）。** 要求：冻结时在 `human/` 下留下一个可以回答的问题文件，和别的判断点的问题一样的形式；提问的日限已满时退回到现在的记录方式。`tests/test_gate.py` 里把 `held` 日志也算成提问的那个辅助函数不在你的范围内，但请在 PR 说明里注明新行为，方便那边改。
4. **Act 阶段能直接调用评它的检查脚本（#207 的 M4）。** `Act.reserved()` 只保留了裁判和 Evolver。要求：某个代理的 `oracle` 检查用到的工具，在它自己的 Act 阶段不可见、不可调用；Evaluate 照常能用。
5. 顺手：`src/interface.py` 里 `tampered()` 连着调用了两次，改成一次。
