# Ticket #317: [Gemini] 只读审查：两处修复（半截采纳、原输入标记），合入前的独立一读

Sent to: gemini
Opened: 2026-12-18T20:38:41Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: claude/fixes-308-309-together
mode: answer

只读审查，不改代码，不开 PR，在本帖回复。这是对你两件审查各自查出的那一处问题的修复，合进 main 之前需要写它们的人之外的一读。

仓库是“两个修复 + 最新 main”合在一起的内容（这条分支只供阅读，不会被合并；两个修复各有自己的 PR）。它相对 main 对 `src/` 和 `docs/` 的全部改动附在最后。新测试在 `tests/test_review_cutoff.py` 和 `tests/test_review_input_flag.py`。

## 修复一：半截的采纳之后包变了

你查出的问题：单条定义的采纳写完定义、没写用例时被打断，其后包里别的文件变了，这次采纳被按过期结算。
修法（`src/sate/improve.py` 的 `_adopt_promoted`、`already_adopted`）：`already_adopted` 现在只回答“当前版本是不是这条提议写的”；是的话，若其余基线变了，就冻结并告诉人，错误保持打开；没变则照旧补上用例。

请回答：
1. 你当时的复现现在是否走到冻结（`frozen`、`blocked` 日志、错误仍开着）。
2. `already_adopted` 放宽之后，有没有一种正常情形（没被打断过的采纳、整包采纳、被拒绝后重提的同一条提议、回滚之后）会被误判成“这条提议已经写过”而走进补完或冻结那一支。
3. 定义和用例都已写完、只差记账时被打断，其后包变了：现在会冻结。这样处理有没有害处。

## 修复二：用例是否带着存下的原输入

你查出的问题：从用例 id 的样子猜，旧的 `wrong-<run>` 用例和手写的 `retry-e0001` 被放进空目录运行，还被标成在原输入上。
修法：用例带明确的标记 `input: saved`（`src/hurm/runtime.py` 的 `has_original_input`；写标记的两处是 `src/sate/improve.py` 的 `retry_case` 和 `src/system.py` 的 `wrong`）；正则 `RUN_CASE` 和 `fix()` 里的补丁删掉了；`input_evidence` 只对带标记的用例、或来自一次运行的错误说话，普通回归用例不再被标 `original_input`。

请回答：
4. 你当时的两个复现（旧 `wrong-answerer-0001`、手写 `retry-e0001` 带叠加文件）现在是否在系统的世界上运行并通过。
5. 有没有哪条路径生成了带原输入的用例却没写标记，或者写了标记而 `world` 不是存下的输入。特别看：`wrong()` 在输入为空目录时（`world: {}` 加标记）；这次改动之前生成、已经带着 `world` 的 `retry-e<n>` 用例（没有标记，现在会叠在系统世界上运行：这是否可以接受）。
6. `src/package.py` 里 `input` 只校验为字符串；写成别的值（例如 `input: yes`）会怎样。
7. `docs/project-package.md` 改过的两处与代码是否一致。

另外跑 `python3 -m pytest -q tests/test_review_cutoff.py tests/test_review_input_flag.py tests/test_review_retry.py tests/test_said_wrong.py tests/test_gate.py`，报告结果。

## 规矩

只标两类：**合了会让 main 变坏的**（必须先改，给最小复现），和**其余**（一行一条，进停车场）。不要风格意见。结论先行，一屏以内。

====

```diff
diff --git a/docs/project-package.md b/docs/project-package.md
index 03b770e..cb64e08 100644
--- a/docs/project-package.md
+++ b/docs/project-package.md
@@ -493,11 +493,12 @@ entry agent's, both for whom it is handed over and for whose file a builder may
   expect: {status: accepted}
 ```
 
-A case has `id`, `payload` and `expect`. Two keys are optional:
+A case has `id`, `payload` and `expect`. It can also give:
 
 - `to` sends the case to an agent other than the entry agent;
-- `world` lists files laid over the copy of the world the case runs on. For generated
-  `retry-<error>` and `wrong-<run>` cases, that copy starts empty.
+- `world` lists files laid over a copy of the system's world;
+- `input: saved` marks that `world` holds the original input. Only cases with this marker
+  start from an empty copy and run with just the files in `world`.
 
 The case can also script a human's answers (`human`).
 
@@ -714,8 +715,10 @@ A call's price is known only when the call is over, so the call that crosses a l
   says is wrong.
   `--errors` lists the ones still open, and the pull request or issue each waits on. `--fix`
   first reads what the human decided on those (merged, closed, or a question put as a file and
-  answered since), then hands each error that waits for nobody to its Evolver or its builder once; errors alike (same agent, status and first failure) wait for
-  the first. With `--regress --live --fix`, the cases run, the failures are written down, and
+  answered since), then hands each error that waits for nobody to its Evolver or its builder once.
+  Errors wait for the first one with the same agent, status, first failure, and case (including any
+  saved input). If there is no case, the task payload and any saved input are compared instead.
+  With `--regress --live --fix`, the cases run, the failures are written down, and
   each goes to be fixed; every fix still waits for a human.
 
 The exit codes:
diff --git a/src/hurm/runtime.py b/src/hurm/runtime.py
index a04b3ed..57f0ca9 100644
--- a/src/hurm/runtime.py
+++ b/src/hurm/runtime.py
@@ -26,7 +26,6 @@ import fcntl
 import hashlib
 import json
 import os
-import re
 import shutil
 import signal
 import stat
@@ -44,7 +43,6 @@ from records import LOCK, ModelFailed, PackageError, Timeout, case_id_problem, w
 DIMENSIONS = ("money_usd", "model_calls", "attempts", "tool_calls", "delegations")
 REQUIRED = ("money_usd", "model_calls", "attempts")
 PROVIDERS = ("claude-cli",)
-RUN_CASE = re.compile(r"(?:retry-e[0-9]+|wrong-.+-[0-9]{4,})(?:-[0-9]+)?")
 MAX_INPUT_BYTES = 1024 * 1024
 
 
@@ -562,16 +560,14 @@ class Runtime:
 
 
 def has_original_input(case: dict) -> bool:
-    """Saved input replaces the world. Historically, wrong cases omitted a saved empty world."""
-    case_id, world = case["id"], case.get("world")
-    return bool(RUN_CASE.fullmatch(case_id)) and (world != {} if case_id.startswith("wrong-") else world is not None)
+    return case.get("input") == "saved"
 
 
 def same_task(one: dict, other: dict) -> bool:
     """Whether two cases ask the same: the same task, to the same agent, on the same files, with
     the same expected. Recorded replies are not the task."""
     return all(json.dumps(one.get(k), sort_keys=True, default=str) == json.dumps(other.get(k), sort_keys=True, default=str)
-               for k in ("payload", "to", "world", "human", "expect"))
+               for k in ("payload", "to", "world", "input", "human", "expect"))
 
 
 def case_world(tmp: Path, world: Path | None, case: dict, leave=None) -> Path:
diff --git a/src/package.py b/src/package.py
index 4e1cc71..02d8a4c 100644
--- a/src/package.py
+++ b/src/package.py
@@ -40,7 +40,7 @@ from satec import ROLES
 FILES = ("system.yaml", "human.yaml", "tooluse.yaml", "runtime.yaml", "memory.yaml", "cases.yaml")
 SYSTEM = ("name", "goal", "entry", "systems")
 SATE = ("recreate", "act", "evaluate", "improve")
-CASE = {"id", "payload", "expect", "to", "human", "world"}
+CASE = {"id", "payload", "expect", "to", "human", "world", "input"}
 
 # The shape of every file: what each key holds, checked before anything reads it. A mapping lists
 # its keys ("*": any key); [x] is a list of x; a tuple is one of; ANY is anything. A key that is
@@ -69,7 +69,7 @@ SHAPE = {
               "evaluate": {"max_attempts": int, "criteria": [{"id": str, "object": str, "check": str,
                                                               "by": (str, [str]), "args": dict, "required": [str]}]},
               "improve": {"n": int, "by": (None, str), "then": (None, str)}},
-    "cases": [{"id": str, "to": str, "payload": dict, "expect": dict, "human": dict, "world": dict}],
+    "cases": [{"id": str, "to": str, "payload": dict, "expect": dict, "human": dict, "world": dict, "input": str}],
 }
 
 
diff --git a/src/sate/improve.py b/src/sate/improve.py
index 6ab8a83..52788ad 100644
--- a/src/sate/improve.py
+++ b/src/sate/improve.py
@@ -189,9 +189,8 @@ def issue_body(error: dict, why: str, record: dict) -> str:
 
 
 def input_evidence(error, case) -> dict:
-    if (error and error.get("run")) or (case and runtimes.RUN_CASE.fullmatch(case["id"])):
-        return {"original_input": bool(case and runtimes.has_original_input(case))}
-    return {}
+    saved = bool(case and runtimes.has_original_input(case))
+    return {"original_input": saved} if saved or (error and error.get("run")) else {}
 
 
 # -- Adopt change
@@ -416,7 +415,7 @@ def _build(hurm, by: str, error: dict, send) -> dict:
 def retry_case(runtime, made, error: dict, original: dict | None) -> dict:
     """Use the first retry id that is free or already names this task, including in the tree."""
     case = {"payload": error.get("payload") or {}, "expect": {"status": "accepted"},
-            **({"world": original} if original is not None else {}),
+            **({"world": original, "input": "saved"} if original is not None else {}),
             **({"to": error["agent"]} if error.get("agent") else {})}
     path = Path(made) / "tree" / tree.TARGET / tree.CASES
     in_tree = {c.get("id"): c for c in (yaml.safe_load(path.read_text()) if path.is_file() else None) or []
@@ -628,7 +627,8 @@ def _adopt_promoted(hurm, fix: dict, by: str) -> dict:
     the question still shows that change. Otherwise nothing is adopted, and a human is told
     (`frozen`). An approval given on another baseline than the one the candidate was checked on,
     or for a case whose id is taken since, is stale: nothing is adopted, and the change is to be
-    checked again (`stale`)."""
+    checked again (`stale`). If this approval already wrote its definition and the rest of the
+    baseline changed, it is frozen for a human to resolve."""
     at, problem = Path(fix["candidate"]), None
     try:
         now, kept = sealed(at), json.loads((at / "proposal.json").read_text())
@@ -650,18 +650,23 @@ def _adopt_promoted(hurm, fix: dict, by: str) -> dict:
     case = kept.get("case") if isinstance(kept.get("case"), dict) else None
     stale, whole = None, kept.get("kind") == "tree"
     proposal = None if whole else Proposal(**kept["proposal"])
-    if proposal is not None and already_adopted(hurm, proposal, kept.get("baseline")):   # an adoption cut off after the definition was written
+    if proposal is not None and already_adopted(hurm, proposal, kept.get("baseline")):
         record = {"source": proposal.source, "name": proposal.name, "readback": True, "resumed": True,
                   "version": hurm.memory.versions(proposal.source).get(proposal.name)}
-        if case is not None and case.get("id") in hurm.runtime.case_ids():
-            if stored_case(hurm.runtime, case["id"]) != case:   # the id holds another case: this one never joined
-                problem = (f"the definition is in effect, but the id of its case {case['id']!r} "
-                           "holds another case since")
-                hurm.runtime.log("blocked", {"candidate": str(at), "proposal": proposal.id, "problem": problem})
-                hurm.human.freeze({"candidate": str(at), "proposal": proposal.id,
-                                   "why": f"an adoption cut off before its case was written cannot finish: {problem}"})
-                return {"adopted": False, "frozen": True, "why": f"approved, but not finished: {problem}"}
-        elif case is not None:
+        rest = lambda b: {s: ({n: v for n, v in names.items() if n != proposal.name} if s == proposal.source else names)  # noqa: E731
+                          for s, names in b.items()}
+        has_case = case is not None and case.get("id") in hurm.runtime.case_ids()
+        existing = stored_case(hurm.runtime, case["id"]) if has_case else None
+        if rest(baseline(hurm)) != rest(kept.get("baseline") or {}):
+            missing = ", its case was not written," if case is not None and existing != case else ""
+            problem = f"the definition is in effect{missing} and the package changed since the candidate was checked"
+        elif has_case and existing != case:
+            problem = f"the definition is in effect, but the id of its case {case['id']!r} holds another case since"
+        if problem:
+            hurm.runtime.log("blocked", {"candidate": str(at), "proposal": proposal.id, "problem": problem})
+            hurm.human.freeze({"candidate": str(at), "proposal": proposal.id, "why": problem})
+            return {"adopted": False, "frozen": True, "why": f"approved, but not finished: {problem}"}
+        if case is not None and not has_case:
             hurm.runtime.add_case(case)
         hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": by})
         return record
@@ -708,10 +713,7 @@ def stored_case(runtime, case_id: str) -> dict | None:
 
 
 def already_adopted(hurm, proposal: Proposal, was) -> bool:
-    """Whether PROPOSAL is in effect already, written by an adoption that was cut off before its
-    case joined the set: the definition's current version is this proposal's, with its text, and
-    everything else stands as the candidate was checked on. A read is not enough: the version
-    must name the proposal that wrote it."""
+    """Whether this adoption wrote the definition's current version, with the proposal's text."""
     memory, was = hurm.memory, was or {}
     current = memory.versions(proposal.source).get(proposal.name) if proposal.source in memory.sources else None
     if current is None:
@@ -720,11 +722,8 @@ def already_adopted(hurm, proposal: Proposal, was) -> bool:
     if made.get("reference") != proposal.id or made.get("kind") != "reusable-change" \
             or memory.read(proposal.source, proposal.name) != proposal.text:
         return False
-    now = baseline(hurm)
     before = was.get(proposal.source, {}).get(proposal.name)
-    rest = lambda b: {s: ({n: v for n, v in names.items() if n != proposal.name} if s == proposal.source else names)  # noqa: E731
-                      for s, names in b.items()}                 # the package digest is a string, kept as it is
-    return before != current and rest(now) == rest(was)
+    return before != current
 
 
 def pull_request_body(proposal: Proposal, report: dict, case, error, inputs: dict) -> str:
diff --git a/src/system.py b/src/system.py
index b8d9f96..6006aa4 100644
--- a/src/system.py
+++ b/src/system.py
@@ -102,9 +102,8 @@ class System:
                            if runtime.known_case(i) is None)      # run ids start again in every new state
             entry["case"] = {"id": case_id, "payload": task["payload"], "to": run["agent"], "expect": expect}
             original = runtime.run_input(run_id)
-            entry["input_saved"] = original is not None
-            if original != {}:
-                entry["case"]["world"] = original or {}
+            if original is not None:
+                entry["case"].update(world=original, input="saved")
         return runtime.record_error({**entry, "failed": [{"criterion": OUTSIDE, "observation": observation}]})
 
     def regress(self, live: bool = False) -> list:
@@ -126,9 +125,9 @@ class System:
         reopens it, a closed issue is done with. Then each open error that waits for nobody, handed
         once to the Evolver of the agent it happened at (or, if that agent has none, to the entry
         agent's). An error like one already handed over in this pass (same agent, status and first
-        failure) waits for that one. An error whose approved candidate turned out not to be what was
-        asked about is frozen: it is handed to nobody until a human deals with it. What came of each
-        is written down."""
+        failure, and the same case or task and saved input) waits for that one. An error whose
+        approved candidate turned out not to be what was asked about is frozen: it is handed to
+        nobody until a human deals with it. What came of each is written down."""
         runtime, tried, handed = self.hurm.runtime, [], {}
         for error in runtime.open_errors():
             url = runtime.waiting(error["id"])
@@ -152,8 +151,6 @@ class System:
             if not error.get("agent"):               # a run no agent is named for was the entry agent's: the
                 error = {**error, "agent": self.entry}                # one it is handed for, and the one a builder may change
             case = error.get("case")
-            if isinstance(case, dict) and from_outside(error) and not error.get("input_saved"):
-                case.setdefault("world", {})          # older errors had no snapshot
             sign = (*signature(error), fingerprint(case if case is not None else
                                                     (error.get("payload"), runtime.run_input(error.get("run")))))
             if sign in handed:
```
