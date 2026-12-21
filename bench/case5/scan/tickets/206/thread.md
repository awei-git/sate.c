# What happened on ticket #206, in order

## [e39755087772] 2026-12-17T18:17:01Z label on: agent/codex

## [c7816405213] 2026-12-17T18:25:58Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e39756009778] 2026-12-17T18:25:59Z label on: queue/running

## [c7816521538] 2026-12-17T18:30:11Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **有合并阻塞项。** 延迟审批没有绑定到受验内容，受保护的修改没有留下可答的问题，部分硬顶停止也没有待答问题。两条回归的基本场景均通过。

| 硬验收 | 结论 | 依据 |
|---|---|---|
| 失败 → 改候选 → 过验 → 晋级，全程零提问 | 部分满足 | `tests/test_gate.py:23` 的录制用例通过，第一次采纳提问在晋级之后。把 `attempts` 警告线设为 0 后，仍能晋级，但试跑和终验期间出现预算提问。 |
| 晋级保持现行包和 prompt 原样 | 满足 | 现行包的 YAML 和 prompt 版本均未变，新增用例在候选包通过、在现行包失败。见 `tests/test_gate.py:38`、`tests/test_gate.py:59`。 |
| 采纳前停下，留下可答的问题 | 部分满足 | 正常文件路径会结束本轮并等待后续处理。拒绝不采纳，原错误仍开放，同一次 `fix()` 可再尝试修复。错问题编号的答复不生效，但正确编号下的错候选答复会被接受。见 `src/system.py:66`、`src/hurm/human.py:245`。 |
| 修改受保护判据或检查脚本时停下并提问 | 不满足 | 最终写入有拦截，但 `freeze()` 只记日志。普通写工具拒绝后还可继续 Act，修改判据的提案也会先用新判据做对照试验。见 `src/hurm/human.py:122`、`src/interface.py:108`、`src/sate/act.py:151`、`src/satec/evolver.py:64`。 |
| 越过硬顶时停下，始终有一个待答的放宽问题 | 不满足 | 系统硬顶的常规路径会停，已有待答问题时会复用。委派额度、迟到的停止答复和提问日限均有无待答问题的路径。见 `src/hurm/budget.py:128`、`src/hurm/budget.py:152`、`src/hurm/human.py:85`。 |

## 合并前必须解决

1. **审批可以采纳未通过终验的内容。** 晋级后修改 `proposal.json` 中的 prompt，再向原问题提交 `approve`，即使答复写的是另一候选，`fix()` 仍会采纳修改后的文本。我复现了这两项。只修改候选包里的 YAML 则会被忽略，实际采纳读的是 `proposal.json`。同一问题顺序答两次只采纳一次，结算记录会屏蔽第二次。见 `src/sate/improve.py:193`、`src/system.py:66`。
2. **受保护修改没有可答的门禁，部分路径还继续运行。** `tests/test_gate.py:15` 将 `held` 日志计作提问，所以测试通过时也可能没有问题文件。普通文件写入路径抛出的 `BadCall` 会被 Act 捕获，模型可以继续调用。修改受保护判据的提案则在进入采纳门禁前，已把该判据用于试验。见 `src/hurm/human.py:122`、`src/interface.py:108`、`src/sate/act.py:147`、`src/satec/evolver.py:64`。
3. **硬顶停止可能没有待答问题。** 我复现了三种情形：委派额度为 0.10、结算 0.20 而系统仍有余额时，停下但没有提问；警告收到 `stop` 后再越顶，先抛出 `HumanStop`，没有补问；日限为 1 时，警告已答 `continue`，越顶也开不了新问题。`stop` 没有被当作同意。有效的 `widen` 被当前账本读到后只提高该维硬顶，已花金额和警告线保留，下一任务重置账本，已结束的任务不会续跑。见 `src/hurm/budget.py:87`、`src/hurm/budget.py:128`、`src/hurm/budget.py:222`。
4. **零提问保证覆盖不到试跑和终验。** 将 `improve-writer` 的 `attempts` 警告线设为 0，记录所有副本的 `Human.ask()`，可看到候选晋级前已有预算提问。现有测试只数主系统目录中的问题。见 `src/hurm/runtime.py:373`、`src/hurm/budget.py:143`、`tests/test_gate.py:32`。

## 可以留到下一阶段

- **同 ID 重试会重新做未交付的子系统工作。** `error` 后重试只交付第二次写的文件。`release-desk` 的替身复现中，子系统先返回 `accepted`，父任务随后失败，草稿未交付，子系统保存的输出被更正。用同 ID 重试会重新委派并消耗新的调用额度，最终只交付一次。中断在写入与读回之间的原有续做测试也通过。这个重做成本已写明。见 `src/hurm/candidate.py:84`、`src/hurm/candidate.py:121`、`tests/test_run.py:277`。
- **并行重复结算尚未验证。** 顺序重复答复已验证，但 `fix()` 的读取、采纳和结算记录之间没有原子认领。见 `src/system.py:66`。

## 文档与代码不一致之处

- `docs/project-package.md:468` 承诺晋级前零提问、随后采纳该候选。实际试跑会触发预算提问，延迟采纳也没有校验受验内容。
- `docs/project-package.md:476` 和 `CHANGELOG.md:90` 写明受保护修改及越顶会停下并留一个待答问题。上述路径会只记日志、继续 Act，或没有待答问题。
- **账本拆分伴随了行为变化。** 当前 `check()` 检查委派额度，`covered()` 检查上级账本并阻止零余额启动，`allot()` 对子系统不再要求父级还有一次尝试额度。当前锁和上下文由 `budget.py` 统一提供，`Runtime.call()` 仍复制线程上下文，已测的 `abandon()`、`close()` 和迟到结算通过。未发现现行调用点漏改。当前副本不足以逐项确认这些细节与 `main` 完全一致。见 `src/hurm/budget.py:163`、`src/hurm/budget.py:209`、`src/hurm/budget.py:250`、`src/satec/interaction.py:41`、`src/hurm/runtime.py:153`。

两批定向测试分别为 **18 通过**和 **64 通过、2 跳过、1 排除**，两批有重叠。另用真实委派链和替身命令确认，上级余额为零时，即使子级本地额度为正，`agent_run` 仍是 **0 次启动、0 费用**。`release-desk` 用记录替代了版本历史命令，验证了父级只剩一次尝试仍可委派，以及只提交旧草稿不获接受。未运行依赖 Git 的原用例，也未取得 #204 评论原文。未改文件。

**结论：合并前应解决审批绑定、受保护修改的停机和提问、硬顶待答问题，以及晋级前的零提问保证。**

## [e39756437993] 2026-12-17T18:30:12Z label on: queue/completed

## [e39756438041] 2026-12-17T18:30:12Z label off: queue/running

## [e39762778328] 2026-12-17T19:29:53Z closed
