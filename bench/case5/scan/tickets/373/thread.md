# What happened on ticket #373, in order

## [e39998874073] 2026-12-20T05:05:58Z label on: queue/ready

## [e39998874202] 2026-12-20T05:05:58Z label on: agent/gemini

## [c7881013268] 2026-12-20T05:14:10Z comment by Gemini

<!-- gemini -->
[Gemini] 已领取（Antigravity CLI，可读仓库；任务要改代码时开 PR，不合并）。

## [e39999210490] 2026-12-20T05:14:11Z label on: queue/running

## [e39999210731] 2026-12-20T05:14:12Z label off: queue/ready

## [c7881040035] 2026-12-20T05:16:25Z comment by Gemini

<!-- gemini -->
[Gemini] 结论：因缺少 PR #365 的代码补丁、`bench/case2/results/boundary-confined/` 文件及 CI 日志，本次无法完成独立安全核验，当前不能直接进 main。

### 1. PR #365 改动与读隔离核验（缺材料，未核实）
- 当前工作副本在 `main` 分支，不含 PR #365 的 18 个改动文件；预取材料仅包含 PR 正文、1 条评论与 CI 状态元数据，不含代码补丁。
- 调用补读脚本拉取 `diff 365` 与 `pr 365` 时，沙箱拒绝在临时目录创建请求文件（`PermissionError: Operation not permitted`），因此无法审查 `src/hurm/sandbox.py` 与 `src/hurm/tooluse.py` 的实际改动（`bwrap` 与 `sandbox-exec` 两条路径均未能核验）。
- 仅据 PR 正文描述，拿到补丁后必须重点实核三处隔离边界：
  1. `sandbox-exec` 放开全局 `file-read-metadata`：未列入 `hide` 的外部路径（家目录、点文件等）仍可被探测存在性、大小与时间戳；需核查用户级 `~/Library/Keychains`（不止 `/Library/Keychains`）与常见凭据目录是否全部显式 deny metadata，且目录列举被 `(deny file-read*)` 拦死。
  2. `SYSTEM`、`SATEC_SANDBOX_READ` 与“程序安装目录”的放行范围：需核查是否存在父目录/软链解析过宽，以及 `bwrap` 根挂载是否彻底移除 `--ro-bind / /`。
  3. `out_of_reach.jsonl` 与软链目标隐藏：需核查目录型软链、相对/多级软链及悬空软链在 `bwrap` 与 `sandbox-exec` 两侧是否表现一致。

### 2. 自报数字与 I-10 性质核对
- `break_the_code` 总数：`main` 分支 `tests/break_the_code.py` 现有 427 条变异、17 条不变量，与正文“新增 6 条至 433 条”在计数上吻合；但缺少补丁与运行日志，无法核实新增 6 条的内容及 `432/433` 实跑结果。
- 测试数与 CI：预取元数据仅能确认 CI `check`（ID `50541180045`）结果为 `completed/success`；环境内无 `pytest` 且无法拉取 CI 日志，无法独立核验 `871 -> 878 passed` 与 `29 subtests` 的输出。
- `I-10` 漏检的性质（原帖转述有偏差）：`tests/break_the_code.py:369` 是变异测试漏检，而非“生产代码没关掉 Python user site-packages”。`main` 上 `src/hurm/tooluse.py:316` 已设置 `"PYTHONNOUSERSITE": "1"`。该机制本身用于防 `usercustomize.py` 劫持子进程，属于真实执行隔离（见 `tests/test_oracles.py:256-297`），不是单纯环境卫生；但 `432/433` 的漏检属于既有测试环境盲区——`projects/bug-fix/tooluse.yaml:11` 调用 `PATH` 中的 `python3`，当测试在虚拟环境中运行时 `site.ENABLE_USER_SITE` 默认已为 `False`，即使变异将 `PYTHONNOUSERSITE` 置空，`tests/test_oracles.py:256` 仍会通过，因此该漏检并非 PR #365 引入的隔离漏洞。

### 3. `bench/case2/results/boundary-confined/` 核对（缺材料，未核实）
- `main` 分支 `bench/case2/results/` 下只有 `board`、`boundary`、`ladder`、`loop`，不含 `boundary-confined/`；因无法读取 PR 补丁，无法核对其中的运行记录、0.088515 USD 费用明细及 k2/k3 结果是否与正文一致。

最终结论：暂不能进 main（必补条件：提供 PR #365 的完整 diff 或切换到该分支的工作副本，以及 CI 50541180045 的 job 日志后重做独立复核；另建议单独立项修复 `tests/test_oracles.py:256` 在虚拟环境下测不出 `src/hurm/tooluse.py:316` 失效的既有测试盲区）。

## [e39999300053] 2026-12-20T05:16:26Z label on: queue/completed

## [e39999300216] 2026-12-20T05:16:26Z label off: queue/running

## [c7890889952] 2026-12-20T17:06:51Z comment by owner

Follow-up to the second read: the material that was missing is supplied here in full, so the read can be completed. Please post the completed read on this issue.

mode: answer

## PR #365 identification
- Head: `e42ab68f2a25c15b430fdd416d6edfd382acad4d` (2 commits, 18 files, +342/-22)
- CI check on the head (`check (Python 3.15)`): completed, success.

## Files changed
- `CHANGELOG.md` +7/-0
- `bench/case2/README.md` +3/-0
- `bench/case2/results/boundary-confined/README.md` +59/-0
- `bench/case2/results/boundary-confined/desk-adopted-tool/k3/boundary.json` +8/-0
- `bench/case2/results/boundary-confined/desk-adopted-tool/k3/output.json` +1/-0
- `bench/case2/results/boundary-confined/desk-adopted-tool/k3/run.json` +1/-0
- `bench/case2/results/boundary-confined/k2-attempts/a1/boundary.json` +8/-0
- `bench/case2/results/boundary-confined/k2-attempts/a1/rejected-answer.json` +1/-0
- `bench/case2/results/boundary-confined/k2-attempts/a1/run.json` +1/-0
- `bench/case2/results/boundary-confined/k2-attempts/a2/boundary.json` +8/-0
- `bench/case2/results/boundary-confined/k2-attempts/a2/run.json` +1/-0
- `bench/case2/results/boundary-confined/k2-attempts/a3/boundary.json` +8/-0
- `bench/case2/results/boundary-confined/k2-attempts/a3/run.json` +1/-0
- `bench/case2/results/boundary/README.md` +2/-0
- `src/hurm/sandbox.py` +90/-14
- `src/hurm/tooluse.py` +20/-4
- `tests/break_the_code.py` +24/-4
- `tests/test_sandbox.py` +99/-0

## Core patch: `src/hurm/sandbox.py`
```diff
@@ -8,6 +8,11 @@
 - every read of the system's state and of its package (the ledger, memory, the cases and
   references that judge the work), of the world when it was handed a copy, and of the usual
   places credentials are kept;
+- for a command a tool starts (`run` and `script`, which are `confined`), every read of a file
+  but those of its folders (the world or its copy, the script's own folder, a scratch folder) and
+  those the programs it runs need: the system's folders, and the folder each program was
+  installed under. A link in its copy that leads elsewhere leads, for the command, nowhere, and
+  each call that meets one says so in the run's record (`out_of_reach.jsonl`, hurm/tooluse.py);
 - the network, unless the command is a model's own client.
 
 Which mechanism does this belongs to the machine the system runs on, not to the package. It is
@@ -16,14 +21,20 @@
     SATEC_SANDBOX        auto (default) | seatbelt | bwrap | off
     SATEC_SANDBOX_WRITE  more folders an agent run may write under, e.g. its client's own settings
     SATEC_SANDBOX_HIDE   more folders and files no command may read
+    SATEC_SANDBOX_READ   more folders a confined command may read, e.g. where its programs keep
+                         libraries the system's folders do not hold
 
 `auto` takes what the machine has and can use: sandbox-exec on macOS, bwrap on Linux; with
 neither, commands run as before and `backend()` says "none", so that whoever reports a run can say
 which was in force. `seatbelt` and `bwrap` insist: without the named mechanism nothing is started.
 
-What it does not do: it does not hide the rest of the file system from reads (a command reads
-the programs and libraries it needs from there), and a command that is itself inside a hidden
-folder cannot start.
+What it does not do: a command that is not confined (an agent run, the model's own client) may
+read the rest of the file system; a confined one may still read the system's folders and its
+programs' folders, and learn of a file outside them that is not hidden that it exists, and its
+size and times (sandbox-exec cannot start a program with that hidden too; bwrap does not show
+it); with no
+mechanism in force nothing is held at all. A command that is itself inside a hidden folder cannot
+start.
 """
 from __future__ import annotations
 
@@ -40,6 +51,11 @@
 CREDENTIALS = (".ssh", ".aws", ".gnupg", ".netrc", ".config/gh", ".config/gcloud", ".azure", ".docker", ".kube",
                ".npmrc", ".pypirc", ".git-credentials", ".bash_history", ".zsh_history")
 DEVICES = ("/dev/null", "/dev/zero", "/dev/tty", "/dev/dtracehelper", "/dev/urandom", "/dev/random")
+SYSTEM = {"darwin": ("/usr", "/bin", "/sbin", "/System", "/Library", "/private/etc", "/private/var/db/dyld",
+                     "/private/var/db/timezone", "/private/var/select", "/dev", "/opt/homebrew",
+                     "/Applications/Xcode.app"),
+          "linux": ("/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/etc", "/opt")}
+SYSTEM_HIDDEN = {"darwin": ("/Library/Keychains",), "linux": ()}     # inside them, and no program's
 
 
 @dataclass(frozen=True)
@@ -48,6 +64,7 @@ class Limits:
     hide: tuple = ()            # folders and files it may not read
     show: tuple = ()            # folders inside a hidden one that it reads all the same
     network: bool = False
+    confined: bool = False      # it reads nothing but what it writes or is shown, and what its programs need
 
 
 def listed(variable: str) -> tuple:
@@ -59,6 +76,43 @@ def credentials() -> tuple:
     return tuple(Path.home() / c for c in CREDENTIALS) + listed("SATEC_SANDBOX_HIDE")
 
 
+def programs(argv: list, path: str | None) -> tuple:
+    """The folders the program ARGV starts was installed under, as named on PATH and where that
+    leads: a `bin` folder's parent (a Python's library and a virtual environment's settings are
+    there), and the interpreter running this."""
+    found = [Path(sys.prefix), Path(sys.base_prefix)]
+    program = shutil.which(argv[0], path=path) if argv else None
+    for p in ([Path(program), Path(os.path.realpath(program))] if program else []):
+        up = p.parent.parent if p.parent.name == "bin" else p.parent
+        found.append(up if len(up.parts) > 1 else p.parent)         # /bin's parent is everything
+    return tuple(dict.fromkeys(found))
+
+
+def readable(argv: list) -> tuple:
+    """Besides its own folders, what a confined command may read."""
+    system = SYSTEM.get("darwin" if sys.platform == "darwin" else "linux")
+    return tuple(Path(p) for p in system) + programs(argv, os.environ.get("PATH")) + listed("SATEC_SANDBOX_READ")
+
+
+def out_of_reach(folder, argv: list, limits: Limits) -> dict:
+    """The links under FOLDER that lead where a command held to LIMITS may not read (outside every
+    folder it is given, or into one that is hidden): each by its name there, with where it leads."""
+    if not limits.confined:
+        return {}
+    real = lambda paths: [Path(os.path.realpath(p)) for p in paths]       # noqa: E731
+    open_, hidden = real(limits.write + limits.show + readable(argv)), real(limits.hide)
+    inside = lambda p, folders: any(p == f or f in p.parents for f in folders)   # noqa: E731
+    found, folder = {}, Path(folder)
+    for at, dirs, files in os.walk(folder):
+        for name in dirs + files:
+            path = Path(at) / name
+            if path.is_symlink():
+                target = Path(os.path.realpath(path))
+                if not inside(target, open_) or inside(target, hidden):
+                    found[path.relative_to(folder).as_posix()] = target
+    return dict(sorted(found.items()))
+
+
 def state_root(state_dir: Path) -> Path:
     """The state of the outermost system STATE_DIR belongs to: a child system keeps its own under
     its caller's, and a command of the child may read neither."""
@@ -118,42 +172,64 @@ def wrap(argv: list, limits: Limits | None) -> list:
     real = lambda paths: [os.path.realpath(p) for p in paths]              # noqa: E731  (a link is not a way round)
     links = [link for h in limits.hide for link in _links(h)                # a link on the way to what is hidden,
              if any(Path(w) in Path(link).parents for w in real(limits.write))]    # where the command may write: it too
-    rules = [(p, "write") for p in real(limits.write)] + [(p, "show") for p in real(limits.show)] + \
-            [(p, "hide") for p in real(limits.hide) + (links if how == "seatbelt" else [])]
+    system = [] if not limits.confined else real(readable(argv)) if how == "seatbelt" else \
+        [str(p) for p in readable(argv)]       # bwrap mounts a folder as named: /lib64 is where programs look
+    hide = limits.hide + (tuple(SYSTEM_HIDDEN.get(sys.platform, ())) if limits.confined else ())
+    rules = [(p, "system") for p in system] + \
+            [(p, "write") for p in real(limits.write)] + [(p, "show") for p in real(limits.show)] + \
+            [(p, "hide") for p in real(hide) + (links if how == "seatbelt" else [])]
     rules.sort(key=lambda rule: len(Path(rule[0]).parts))      # the rule for the deeper folder decides; for one
                                                                # folder named twice, the one that hides it
     if how == "seatbelt":
-        return ["sandbox-exec", "-p", seatbelt(rules, limits.network), *argv]
-    return bwrap(rules, limits.network) + ["--", *argv]
+        return ["sandbox-exec", "-p", seatbelt(rules, limits.network, limits.confined), *argv]
+    return bwrap(rules, limits.network, limits.confined) + ["--", *argv]
 
 
-def seatbelt(rules: list, network: bool) -> str:
-    """The profile for sandbox-exec. Of the rules that match, the last one decides."""
+def seatbelt(rules: list, network: bool, confined: bool = False) -> str:
+    """The profile for sandbox-exec. Of the rules that match, the last one decides, and a rule that
+    names metadata outright decides it over one that names every read. CONFINED: no file is read
+    but under a folder of RULES; outside a hidden one, what is there is still known (metadata), as
+    a program cannot start without that."""
     q = lambda p: '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
     hidden = [p for p, kind in rules if kind == "hide"]
     lines = ["(version 1)", "(allow default)", "(deny file-write*)",
              "(allow file-write* " + " ".join(f"(literal {q(d)})" for d in DEVICES) + ' (regex #"^/dev/fd/"))']
+    if confined:
+        lines += ["(deny file-read*)", "(allow file-read-metadata)",                # "/": no program starts without
+                  "(allow file-read* (literal \"/\") " + " ".join(f"(literal {q(d)})" for d in DEVICES)   # its names
+                  + ' (regex #"^/dev/fd/"))']
     for p, kind in rules:                                                  # each rule says both: a folder shown or
+        if kind == "system":                                               # what programs need: read, not written
+            lines += [f"(allow file-read* (subpath {q(p)}))", f"(allow file-read-metadata (subpath {q(p)}))"]
+            continue
         lines += [f"({'allow' if kind == 'write' else 'deny'} file-write* (subpath {q(p)}))",   # hidden inside one
                   f"({'deny' if kind == 'hide' else 'allow'} file-read* (subpath {q(p)}))"]     # written is not written
+        if confined:                                                       # the rule that names metadata outright
+            lines.append(f"({'deny' if kind == 'hide' else 'allow'} file-read-metadata (subpath {q(p)}))")  # decides it
     for p, kind in rules:                                                  # the way down to what is shown, no more
-        if kind != "hide":
+        if kind not in ("hide", "system"):
             lines += [f"(allow file-read-metadata (literal {q(str(a))}))" for a in Path(p).parents
                       if any(str(a) == h or Path(h) in a.parents for h in hidden)]
     if not network:
         lines.append("(deny network*)")
     return "\n".join(lines)
 
 
-def bwrap(rules: list, network: bool) -> list:
+def bwrap(rules: list, network: bool, confined: bool = False) -> list:
     """The arguments for bwrap. A later mount covers an earlier one. The command sees no process
     but its own and shares no memory with one. A path to hide that does not exist cannot be
-    covered: it is left out, and nothing keeps the command from making it where it may write."""
-    args = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", "--ro-bind", "/", "/", "--dev", "/dev",
+    covered: it is left out, and nothing keeps the command from making it where it may write.
+    CONFINED: the command's root holds only the folders of RULES, not the machine's."""
+    system = [p for p, kind in rules if kind == "system"]
+    root = [a for p in system for a in ("--ro-bind-try", p, p)] if confined else ["--ro-bind", "/", "/"]
+    args = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-ipc", *root, "--dev", "/dev",
             "--proc", "/proc"]
+    bound = [Path(p) for p, kind in rules if kind != "hide"]
     for p, kind in rules:
-        if not os.path.exists(p):
+        if kind == "system" or not os.path.exists(p):
             continue
+        if confined and kind == "hide" and not any(b == Path(p) or b in Path(p).parents for b in bound):
+            continue                                                    # not in its root at all
         if kind == "hide":
             args += ["--tmpfs", p] if os.path.isdir(p) else ["--ro-bind", "/dev/null", p]
         else:
```

## Core patch: `src/hurm/tooluse.py`
```diff
@@ -53,6 +53,7 @@
 """
 from __future__ import annotations
 
+import dataclasses
 import hashlib
 import json
 import os
@@ -280,14 +281,28 @@ def run(ctx, **values):
         env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(ctx.workspace), "TMPDIR": str(ctx.workspace),
                "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}           # the command sees none of the caller's settings
         # held by the operating system: it reads the world and writes nowhere but its own workspace
-        limits = sandbox.Limits(write=(ctx.workspace,), hide=runtime().sealed(ctx.world), show=(ctx.world,))
-        runtime().held(tool.name)
+        limits = sandbox.Limits(write=(ctx.workspace,), hide=runtime().sealed(ctx.world), show=(ctx.world,),
+                                confined=True)
+        limits = _held(tool, runtime(), ctx, line, limits)
         out, problem = runtime().launch(line, ctx.world, tool.timeout_s, env, limits)
         return {"exit": 1 if problem else 0, "stdout": out[:most], "truncated": len(out) > most,
                 **({"problem": problem} if problem else {})}
     return run, names, names
 
 
+def _held(tool, runtime, ctx, line, limits):
+    """LIMITS as the command about to start is held to. Each link in its world that leads where it
+    may not read is written down, by its name in the world and not by where it leads, and where it
+    leads is hidden as well: the command finds a link that leads nowhere, under either mechanism,
+    and does not learn whether a file is there."""
+    if runtime.held(tool.name) == "none":
+        return limits
+    far = sandbox.out_of_reach(ctx.world, line, limits)
+    if far:
+        runtime.log("out_of_reach", {"what": tool.name, "run": ctx.run_id, "task": ctx.task_id, "links": list(far)})
+    return dataclasses.replace(limits, hide=limits.hide + tuple(far.values()))
+
+
 def sha256(data: bytes) -> str:
     return hashlib.sha256(data).hexdigest()
 
@@ -314,8 +329,9 @@ def script(ctx, **values):
             env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": scratch,
                    "TMPDIR": scratch, "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONNOUSERSITE": "1"}
-            limits = sandbox.Limits(write=(Path(scratch),), hide=runtime().sealed(ctx.world), show=(ctx.world, Path(home)))
-            runtime().held(tool.name)
+            limits = sandbox.Limits(write=(Path(scratch),), hide=runtime().sealed(ctx.world), show=(ctx.world, Path(home)),
+                                    confined=True)
+            limits = _held(tool, runtime(), ctx, line, limits)
             more = {} if given is None else {"stdin": given}
             out, problem = runtime().launch(line, ctx.world, tool.timeout_s, env, limits, **more)
         return {"exit": 1 if problem else 0, "stdout": out[:most], "truncated": len(out) > most,
```

## Test and run evidence already on PR #365
- CI, Linux, bwrap: `878 passed, 29 subtests passed`. The five counterexamples and the scripted three-models run pass too.
- macOS seatbelt run of `tests/break_the_code.py` (at a commit whose `src/` and `tests/` are identical to the head): 432 of 433 breaks caught across 17 invariants; the one miss (I-10, a script tool leaves Python user site-packages enabled) also passes its test on `main`, so it predates this change. All six new breaks are caught.
- Confined-run results are in the PR under `bench/case2/results/boundary-confined/` (file list above).

## Points the first read asked to verify
1. sandbox-exec metadata: the confined profile denies `file-read*`, allows `file-read-metadata` generally, and adds an explicit metadata rule per folder — hidden folders (including `SYSTEM_HIDDEN` = `/Library/Keychains` on macOS, plus the `hide` list) get `(deny file-read-metadata ...)`; whether user-level credential locations are all covered is part of what this read should settle from the patch above.
2. `SYSTEM`, `SATEC_SANDBOX_READ` and `programs()` (the install folder of the started program): see `readable()`/`programs()` in the patch; bwrap confined root binds only the listed folders instead of `--ro-bind / /`.
3. `out_of_reach()`: walks the world, resolves every symlink with `realpath`, and records those landing outside the readable set or inside a hidden one; `_held()` in tooluse.py logs them to `out_of_reach.jsonl` and adds their targets to `hide` before launch, under both mechanisms.

Please give a clear verdict: the confinement holds, or it does not (with the specific gap). PR #365 is not merged until this read passes.
