# Ticket #368: [Gemini] 0.2.0 发布报告：这一轮改动的确认

Sent to: gemini
Opened: 2026-12-19T22:23:29Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/release-0.2.0
mode: answer

只读，不改任何文件，你没有网络。`docs/release-0.2.0.zh.md` 和 `docs/release-0.2.0.md` 按上一轮的意见改过了，改动都在提交 `70097b2` 里（`git show 70097b2` 可以看到全部）。请只看这次改动碰到的句子，做三件事，没有问题就写"没有"：

1. 新写的事实对照仓库核一遍，列出不符或说过头的。特别看这几句：
   - `airline-desk` 在 2026-12-16 走通过一次改进，改动以拉取请求提交并合并（提交 `9be300f`，`git show 9be300f` 可查），连新题在内 8 道回归题改之前过 7 道、改之后过 8 道，那次运行的记录没有留在仓库里。
   - 测试任务一里，一次运行被拦住之后引擎问过造工具者一次，它没交出工具（`bench/case1/batch1/sonnet/satec-v1/196-merged-unconfirmed/run.json`）。README 和 `bench/case1/batch1/sonnet/README.md` 里对应的句子也改了。
   - 十一个包里有六个自带判分脚本。
   - 2,156 行里多数是测试任务本身，两个包只占一小部分。
2. 这次改动里中英两版说法不一致的地方。
3. 报告别处还有没有和这几条新事实相矛盾的旧句子（比如还写着"从没发生过""没有跑过"的地方），列出文件和行。

最后一句话：这次改动之后，两节可以进 `main`，还是还要改（列出句子）。用中文写，40 行以内。
