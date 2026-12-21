# Ticket #362: [Gemini] 0.2.0 发布报告：核对重写后的对比一节

Sent to: gemini
Opened: 2026-12-19T20:25:14Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/release-0.2.0
mode: answer

只读，不改任何文件，你没有网络。`docs/release-0.2.0.zh.md` 和 `docs/release-0.2.0.md` 是 0.2.0 的发布报告。「跟单个 agent、跟 LangGraph 比」那一节已经整节换掉，现在叫「这样搭，比不这样搭，好在哪、差在哪」（英文 "Built this way or not built this way: what is gained and what is lost"）。它比的是两件事：同一个 agent 系统写成这种格式和不写成这种格式；一套可复用的系统和每次让模型从头写一个。目标是拿一个已有的系统，写成包，让它能测、能改。「它到底能拿来干嘛」一节的表也按上一轮的意见改过。

请只看这两节，做四件事，每件只列有问题的地方，没有就写"没有"：

1. 「它到底能拿来干嘛」的九行表：对照 `projects/`、`tests/fixtures/replies/` 各文件开头的说明、`bench/` 下的结果，列出仍与仓库不符或说过头的。
2. 「这样搭，比不这样搭」一节里关于这个仓库自己的每一句（两个改写系统的那张表、"离这个目标还差的"四条、"可复用"那一段和表的右列、"这样搭的代价"四条、最后一小节），对照 `projects/code-writer`、`projects/airline-desk`、`src/`、`tests/`、报告第 5 和第 7 节，列出不符或说过头的。特别看：两个改写的系统上，改进的路有没有哪次真实运行留了档。
3. 这一节里关于"每次让模型从头写"和 LangGraph 的说法你没法联网查证，不用查。只列出把推断写成了结论、或对别人不公平的句子。
4. 中英两版这两节对读，列出说法不一致的地方。再以没看过代码的读者的眼光读中文版，列出读不懂或太虚的句子，各给一个改法，最多六条。

最后一句话：这两节可以进 `main`，还是还要改（列出句子）。用中文写，60 行以内。
