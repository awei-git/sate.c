# Ticket #209: [gemini] 修复 #205：检查脚本的运行环境、包的读取、两个样例脚本与文档

Sent to: gemini
Opened: 2026-12-17T18:34:31Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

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

## 你的部分：检查脚本怎么运行、包怎么读、两个样例的脚本、文档

只动：`src/hurm/tooluse.py`、`src/package.py`、`projects/bug-fix/` 下的文件、`projects/release-desk/oracles/forwarded.py` 和 `projects/release-desk/tooluse.yaml`（只为更新哈希）、`docs/project-package.md`、`README.md`、`tests/test_oracles.py`，以及 `tests/break_the_code.py` 末尾。

1. **被测代码能跨尝试劫持检查脚本（#207 的 M1，已复现）。** `src/hurm/tooluse.py` 的 `_script` 把 `HOME` 和 `TMPDIR` 设成同一次运行里一直复用、而且可写的工作目录，也没有关掉 Python 的用户站点目录。第一次尝试的代码在被检查脚本导入时往用户站点目录写一个 `usercustomize.py`，第二次尝试交一份干净但错误的修复，检查进程一启动就先执行了那个文件并退出 0，错误的修复被接受并交付。要求：脚本工具每次调用用一个全新的、调用结束即删除的目录作 `HOME`、`TMPDIR` 和唯一可写的位置；关掉用户站点目录；上一次调用留下的任何文件都影响不到下一次。
2. **`bug-fix` 的检查脚本把被测代码导入到自己的进程里（#207 的 D1，验收实测也复现了）。** 一份根本没修 bug 的 `src/stats.py`，在被导入时打印 `all checks passed` 然后直接结束进程，被判通过并交付。要求：`projects/bug-fix/oracles/check.py` 在子进程里运行被测代码，只从子进程取回结果的值，由脚本自己比较并决定退出码；被测代码打印什么、怎么退出都不能让检查通过。更新 `tooluse.yaml` 里的哈希。`docs/project-package.md` 里说 `bug-fix` 用的是 `oracle` 检查，而清单里实际是 `runs`：让两边一致（改清单或改文档都行，说明选了哪个）。文档里加一句：检查脚本不要把被测代码导入自己的进程。
3. **`forwarded.py` 取的是第一次回执（#207 的 M5）。** 同一个下级在同一次运行里先后两次被接受时，上级如实转发最新一次的结果会被误拦。要求：按每个下级最新一次被接受的回执比较；更新哈希。
4. **`oracles/` 自己是链接时包没有被拒（#207 的 M6）。** 要求：`oracles/` 本身或它下面通到脚本的任何一级目录是链接，包被拒绝；同一个脚本被两个工具用不同写法（大小写不同、多余的 `./` 段）指到时也拒绝。
5. **文档（#207 第 3 节的 1、5、6 条）。** `README.md` 的快速开始用 `--world .` 运行 `release-desk`，而文档末尾又建议不要让读工具读到 world 里的包：改示例或写明这一点；标记表里补上 `{script}`；几处“包只含 YAML、不含代码”的首句和 `oracles/` 的例外对齐。
