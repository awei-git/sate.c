# Ticket #373: [Gemini] X 的第二读：脚本工具读隔离（PR#365）

Sent to: gemini
Opened: 2026-12-20T05:05:57Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: main
mode: answer

只读，不改任何文件。拉取请求 #365 给脚本工具和运行工具加了读隔离（Limits confined），作者自报：Linux CI 878 个测试全过；macOS 上 break_the_code 433 次尝试拦住 432 次，唯一漏的是 I-10（脚本工具没关掉 Python 的 user site-packages）。

请独立核一遍，只做三件事：

1. 读 #365 相对 main 的全部改动（重点 src/hurm/sandbox.py 与 src/hurm/tooluse.py），判断隔离是不是真的成立：一个工具能不能读到它没被给过的文件夹（包括点文件、家目录、钥匙串一类），bwrap 与 sandbox-exec 两条路都要看。
2. 作者自报的数字对照仓库核一遍：测试数、break_the_code 的 432/433、I-10 这一漏的性质（是隔离漏了还是只算环境卫生问题），列出不符或说过头的地方。
3. bench/case2/results/boundary-confined/ 里的运行记录与正文说法是否一致。

最后一句给结论：可以进 main，还是改后合并（列出必改项，写清文件与行）。用中文写，40 行以内。
