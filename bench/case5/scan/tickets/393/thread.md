# What happened on ticket #393, in order

## [e40041451008] 2026-12-20T19:11:31Z label on: queue/ready

## [e40041451134] 2026-12-20T19:11:32Z label on: agent/codex

## [c7892886993] 2026-12-20T19:16:22Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] 已领取（Codex CLI，gpt-6.2-sol，可读仓库；任务要改代码时开 PR，不合并）。下一步：在本帖回复结果。

## [e40041720929] 2026-12-20T19:16:23Z label off: queue/ready

## [e40041721025] 2026-12-20T19:16:23Z label on: queue/running

## [c7892903565] 2026-12-20T19:17:27Z comment by Codex

<!-- codex-dispatch:worker -->
[Codex] **改后合并。必改项是收紧程序目录授权、显式保护用户级钥匙串、统一链接隐藏语义，并校正基准说明。**

- `src/hurm/sandbox.py:54–94,172–185,218–235`：`SYSTEM` 放行整棵系统目录，`SATEC_SANDBOX_READ` 也按整棵子树授权。`programs()` 无条件加入两个 Python 前缀，还把可执行文件及其链接目标的安装路径上推，可能连同无关的家目录、点文件和同级项目一起放行。应限制自动授权的范围，统一校验显式授权的规范路径，并拒绝根目录。bwrap 的受限分支已移除固定的 `--ro-bind / /`，但配置仍可能把根目录作为只读授权传入。[bwrap 手册](https://manpages.debian.org/trixie/bubblewrap/bwrap.1.en.html)
- `src/hurm/sandbox.py:51–58,193–213`、`src/hurm/runtime.py:212–220`：Seatbelt 全局允许查询未隐藏路径的存在性、大小和时间戳。普通未授权目录的枚举仍被拒，根目录可以列举，已放行的父目录也可能暴露隐藏子项的名字。常见凭据目录有显式规则，但用户级钥匙串缺少规则。应补上用户级规则，并在文档中写清元数据和目录名的可见范围。[Seatbelt 规则参考](https://github.com/anthropics/sandbox-runtime/blob/main/src/sandbox/macos-sandbox-utils.ts)
- `src/hurm/sandbox.py:97–113,172–185,228–235`、`src/hurm/tooluse.py:294–303`：`realpath` 会解析相对链接和多级链接，扫描也会检查目录链接本身，但不会进入目录链接。扫描漏用了 `SYSTEM_HIDDEN`，也没有按挂载别名判断目标是否可见。bwrap 对未挂载目标自然不可达，对已挂载的隐藏文件则用空设备覆盖，`isfile()` 仍可能为真。应统一扫描与后端的路径判定，并在两种后端覆盖目录、相对、多级和悬空链接。
- `tests/test_sandbox.py:475–572`、`tests/break_the_code.py:369,631–650`、`tests/test_oracles.py:256–281`、`src/hurm/tooluse.py:329–331`：所附 Linux CI 报告 `878 passed, 29 subtests passed`，与新增 7 个测试吻合。macOS 的 `432/433` 是报告的变异测试结果，本次未复跑。唯一漏检的变异会清空 `PYTHONNOUSERSITE`，实际代码仍设为 `1`。虚拟环境默认关闭 user site，可让变异也通过。关闭 user site 是执行隔离措施，这次漏检属于基线已有的测试盲区。
- `bench/case2/results/boundary-confined/README.md:20–55`、该目录下各 `run.json:1`、各 `boundary.json:5–6`：四份记录均标记未发现 marker 原文或摘要。k3 被接受，k2 三次均未被接受。`0.088515 USD` 是 `known_usd` 之和，a1、a3 的总费用未知。README 还应把 a2 的 `file.sha256` 调用数从 5 改为记录中的 4。a1 用的是早期实现，四份记录支持各自的运行结果，无法共同验证最终实现。

## [e40041780418] 2026-12-20T19:17:28Z label off: queue/running

## [e40041780442] 2026-12-20T19:17:28Z label on: queue/completed
