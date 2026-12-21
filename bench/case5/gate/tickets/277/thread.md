# What happened on ticket #277, in order

## [e39861329846] 2026-12-18T14:51:05Z label on: queue/ready

## [e39861330227] 2026-12-18T14:51:05Z label on: agent/gemini

## [c7844332230] 2026-12-18T15:05:24Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39862834472] 2026-12-18T15:05:25Z label off: queue/ready

## [e39862834497] 2026-12-18T15:05:25Z label on: queue/running

## [c7844469261] 2026-12-18T15:10:35Z comment by Gemini

<!-- gemini -->
[Gemini] **结论：不该合。**

本次改动在入口上补上了“运行被接受但外部判错 -> 记为错误 -> 交给 Evolver / builder”的闭环，且没有给被测单元提供直接调用 `wrong` 或篡改状态的新通道；但在隔离边界（`--expect` 原文泄漏给 builder）、已采纳用例缺少 `world` 导致后续回归必败、新增测试可被错误实现骗过以及文档自相矛盾四处存在硬伤，需修复后再合。

---

### 必须修

1. **`--expect` 的完整期望答案泄漏给 builder，绕开“建造者不读评判用例”的边界**
   - 位置：`src/system.py:85-88`、`src/sate/improve.py:311-314`（对照 `src/sate/tree.py:77,223-230`、`projects/tool-builder/agents/builder.yaml:19,62-63`）
   - 原因：`src/system.py:88` 把 `mismatches(expect, run)`（形如 `artifact.conflicts: expected <完整期望 JSON>, got []`）写进 `error["failed"][0]["observation"]["problems"]`。`src/sate/improve.py:311-314` 构造给 builder 的 `task` 和 `world/error.json` 时虽未放 `error["case"]`，却原样放入 `error["failed"]`。结果 builder 在 `error.json` 和 `{payload}` 中直接看到 `wrong-<run>` 的精确答案；由于 builder 可改 `tools/` 与被测 agent 的 `prompt`，它可以把答案写死进工具或提示词（例如写成“工具返回非空即输出硬编码结果”，甚至能绕过 emptied-tool 检查），违背 `tree.py` 隐藏 `cases.yaml` 的隔离原则。需在传给 builder 的 `failed` 中脱敏或剥离 `problems` 里的期望值原文（仅保留 `--why` 或失配字段路径）。

2. **`wrong-<run>` 用例未保存 `world`，采纳进 `cases.yaml` 后会破坏后续回归与修复**
   - 位置：`src/system.py:91`、`src/sate/tree.py:579-591`（对照 `README.md:213-214,218-220`）
   - 原因：`entry["case"]` 只有 `id`、`payload`、`to`、`expect`，不含运行时的 `world` 文件。对于像 `queue-desk` 这样通过 `--world bench/case1/batch1/inputs/<state>` 传输入目录的系统，一旦批准合入，`wrong-desk-0001` 会无 `world` 地写入 `cases.yaml`。之后执行 `README.md:213-214` 的 `--regress --live`（未传 `--world`）或针对另一状态执行 `--world <other> --fix`，该用例都会因找不到对应 `state.json` 或读到错误状态而必败，阻塞后续全部回归与修复；同一 `--state` 下先后对两个不同状态执行 `--wrong` 再 `--fix` 也会冲突。

3. **`tests/test_tool_builder.py` 的核心新测试未真正验证“基线被接受但被 `--expect` 判错”**
   - 位置：`tests/test_tool_builder.py:233,245-261,277-286`
   - 原因：`said_wrong()` 把 `again["wrong-desk-0001"]` 写成了 `[READ, ASK, {"when": TOLD, "reply": right}]`，未对 `ASK` 做条件触发。基线（无工具）重跑 `wrong-desk-0001` 时直接调用未在白名单的 `merge.conflicts` 被 `blocked`，而不是像测试注释描述那样返回 `missed`（`accepted`、`conflicts: []`）并因 `expect.artifact.conflicts` 失败。即便比较阶段忽略 `expect["artifact"]`、只校验 `status == "accepted"`，这两条测试仍会通过。应改为 `[READ, {"when": "merge.conflicts", "reply": ASK}, {"when": TOLD, "reply": right}, missed]`，并在采纳测试中验证脱离原 `--world` 跑回归的行为。

4. **多处文档与代码或与自身陈述直接矛盾**
   - `bench/case1/README.md:185`：写 `The judge compares by pair and path and takes any regions`，与同文件 `155-158` 行及 `bench/case1/judge.py:88-105` 直接不符——`judge.py` 要求真实区间与上报区间双向重叠，并非“接受任意区间”。
   - `bench/case1/README.md:186`：写 `What is expected becomes a case of the package, which a builder reads`，与 `src/sate/tree.py:77,223-230` 及 `docs/project-package.md:402-403` 不符——builder 的工作副本会剔除 `cases.yaml`（真正导致期望值进入 builder 的是第 1 条的 `error.json` 泄漏；而合入 `cases.yaml` 会把封存批答案写入包文件与 PR，且 Evolver 会读到 `error["case"]`）。
   - `README.md:133,171`、`docs/project-package.md:676`、`CHANGELOG.md:67`：仍写 `no model has built a tool yet`，与 `README.md:188-191`（最小模型单跑 builder 写出了通过全部契约用例的工具）直接冲突。需统一改为区分“端到端闭环尚未在模型上造出工具”与“单跑 builder 跑过一次”。

---

### 应该修

1. **只读 `README.md` 的 “Trying the tool-building loop” 无法照做 `--expect`，且使用边界说明不足**
   - 位置：`README.md:216-223`
   - 原因：
     - 运行编号：第 217 行说明在打印的 Output 里，建议直接点明 JSON 字段名 `run_id` 以及必须复用同一个 `--state`。
     - `--expect` 怎么写：第 220、223 行只给了 `{"artifact": {"conflicts": [...]}}`，未给出 `conflicts` 元素结构（`between`/`path`/`regions`），未说明列表按全等（含顺序与精确区间）比较，也未说明不给 `--expect` 会怎样；读者只看本节无法写出有效 JSON。
     - 何时不该用：第 217 行只写了 `Development states only`，未说明原因（防封存批答案泄漏）以及已失败/被拒运行、非精确判定场景不适用；另 `bench/case1/README.md:178-181` 拆分 `--wrong` 和 `--fix` 时也应提示 `--fix` 同样要带 `--world`。

2. **README 真跑表述整体克制，但有一处事实待核对并建议补一句边界**
   - 位置：`README.md:188-192`
   - 原因：明确写了“各跑一次、最小模型、一次说明不了频率”，克制得当；但第 189 行写 `answered a development state right with no tool`，需核对 #272 原始记录——若当时只是通过包内检查被 `accepted` 而未经 `judge.py` 判对，写 `right` 就说过头了；同时建议补一句 `--wrong -> --fix` 这条新路径目前尚未在真实模型上跑过。

3. **文档与实现在若干边界行为上不完全一致**
   - `src/build_agent.py:222`：`json.loads(args.expect) if args.expect else None` 会把 `--expect ""` 静默当成未传而非非法 JSON，应改为 `is not None`。
   - `src/system.py:65-67`：重复对同一 `run_id` 调 `wrong` 时直接返回旧记录，若第一次没传 `--expect`、第二次补传 `--expect`，会被静默忽略且无法补救（也跳过 `mismatches` 检查）。
   - `docs/project-package.md:373-375`：写无 `--expect` 时 `a builder's change is refused, because the task is accepted without it`。实际上 `src/sate/improve.py:351,379-381,399-415` 并未提前拒绝，而是照常调用 builder（花掉真实模型费用）并用 `expect: {status: accepted}` 跑对比；在非确定性模型上若基线重跑恰好未 `accepted`，变更甚至不会被拒。要么在 `build_change` 对无 `case` 的 `outside` 错误直接拒绝，要么把文档改准确。
   - `src/satec/evolver.py:64-74,92-97`（对照 `docs/project-package.md:370-371`）：`given()` 仅判断 `known_case(id) is None`，未校验 `from_outside(error)` 或 `same_task()`。若在 `wrong()` 到 `fix()` 之间该 `wrong-<run>` 编号被其他任务占用，`given()` 返回 `None`，`gain()` 会放行 Evolver 自带用例并拿冲突任务做对比，拖到 `final_check` 才因 `clashes` 失败。
   - `src/system.py:71-72` 与 `docs/project-package.md:380`、`CHANGELOG.md:30`：`status == "abstained"` 或 `"stopped"` 并不会记入 `errors.jsonl`（见 `src/agent.py:60`），但报错文案统一说 `which is already an error`。

4. **测试与 `tests/break_the_code.py` 漏掉的关键机制**
   - `tests/test_said_wrong.py` 与 `tests/break_the_code.py:576-589` 均未覆盖：
     - `src/satec/evolver.py:97`：`given()` 里的 `and hurm.runtime.known_case(case.get("id")) is None`（去掉会破坏普通回归失败用例的修复流程）；
     - `src/build_agent.py:228`：`--wrong ... --fix` 串联执行（把 `if not (args.regress or args.fix): return 0` 改成无条件 `return 0`，现有测试全绿）；
     - `src/build_agent.py:223-224`：`--expect` 传入非法 JSON 时的报错；
     - `src/system.py:84`：`expect` 显式指定非 `"accepted"` 状态（如 `{"status": "blocked"}`）不被默认 `"accepted"` 覆盖（写成 `{**expect, "status": "accepted"}` 现有测试全绿）；
     - `src/system.py:63-64`（非 dict `expect`）与 `src/system.py:76`（拒绝内部子 agent 如 `writer-0001` 的已接受运行）。

---

### 可以不修

1. **文档小处省略**：`docs/project-package.md:366` 与 `CHANGELOG.md:28` 只写 `wrong-<run>`，未提重名时的 `wrong-<run>-<n>` 后缀（`src/system.py:89-90`）；`README.md:148` 与 `docs/project-package.md:682` 未把 `--expect JSON` 标为可选（`[--expect JSON]`）。
2. **文案与断言细节**：`src/system.py:74-75` 在 `agent is None` 时误报 `is an Evolver's run`；`src/build_agent.py:208` 的 `--fix` 帮助文案未提及 builder 和 `--wrong`；`src/sate/improve.py:176,638` 对带 `case` 的 `outside` 错误仍称 `regression case`；`src/sate/improve.py:202` 会把 `given` 用例重复塞进 `must_fix` 两次（下游去重了，不影响结果）；`tests/test_said_wrong.py` 未断言 `error["tool_calls"]`（`src/system.py:82`）及“无 `--expect` 时 Evolver 自带用例可修复”的正向分支。

## [e39863391230] 2026-12-18T15:10:36Z label on: queue/completed

## [e39863391608] 2026-12-18T15:10:36Z label off: queue/running

## [c7847580867] 2026-12-18T17:05:27Z comment by Claude

<!-- claude -->
[Claude] 四条的处理：第 1 条（期望的原文经错误记录传给造工具单元）已在 #275 的最新提交修掉，错误记录里只说哪一类不成立；第 3、4 条（测试没测到它声称的东西、文档互相矛盾）同一提交修掉；第 2 条（外面给的用例不带当时的文件）并入 #284 定稿的 B2。本帖关闭。

## [e39875422793] 2026-12-18T17:05:28Z closed
