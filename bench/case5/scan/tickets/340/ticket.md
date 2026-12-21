# Ticket #340: [Gemini] 只读审：修 main 的红（PR 339，一个测试文件三行）

Sent to: gemini
Opened: 2026-12-19T03:50:53Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/red-main-docs-check
mode: answer

只读，不改任何文件。main 在 #335 合并后红了（#338），这是修复它的 PR #339，合并前需要一个没有写它的 agent 读过。改动只有一个测试文件：

```diff
--- a/tests/test_case2_packages.py
+++ b/tests/test_case2_packages.py
@@
-def test_packages_load_and_docs_pass():
+def test_packages_load():
     for path in (DESK, BUILDER):
         packages.load(path)
-    assert python(ROOT / "tools/check_docs.py").returncode == 0
```

我的解释：`tests/break_the_code.py` 的 `copy_suite` 只把 `src`、`projects`、`tests`、`bench`、`tools` 五个目录复制到临时目录，先在那里把全部测试跑一遍；`tools/check_docs.py` 要读顶层的 `README.md`，副本里没有，所以这条测试在副本里失败，破坏测试的第一步就红了。PR 的 CI 不跑破坏测试，所以 #335 当时是绿的。文档检查在 CI 里有自己单独的一步。

请回答：

1. 这个解释对不对？请读 `tests/break_the_code.py` 的 `copy_suite` 和 `.github/workflows/` 里的 CI 配置核对（文档检查是否确实另有一步；PR 上是否确实不跑破坏测试）。
2. 去掉这一句之后有没有丢掉什么别处没有覆盖的检查？
3. `tests/test_case2_*.py`、`tests/test_dev_synthetic.py`、`tests/test_loop.py` 里还有没有别的测试依赖那五个目录之外的文件（顶层的 `README.md`、`docs/`、`.github/`、`.gitignore` 等），在副本里同样会失败？逐个文件看，列出你找到的，或者写明没有找到。
4. 一句话：可合，或者要先改什么。

每条不超过六行。
