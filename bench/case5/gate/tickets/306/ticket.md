# Ticket #306: [Gemini] 只读审查：今天合进 main 的收口与两条修复，合入后的独立一读

Sent to: gemini
Opened: 2026-12-18T19:28:09Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: yes
Labels at that moment: agent/gemini, queue/completed

## What was asked

base: main
mode: answer

只读审查，不改代码，不开 PR，在本帖回复。推进的是目标一和目标三共同的前提：今天合进 main 的东西只有写它的人自己验过，需要独立的一读。按这个仓库的做法：已经合了，审出来的问题另开 issue 修。只读审查不涉及修改任何答题系统。

## 背景

今天 main 从 `7f1fc44` 走到现在，合入了：六条早先开着的改动合成的一次“收口”、两条复审问题的修复（整包采纳路径）、CI 的调整。仓库已经是 main 的内容，可以直接读文件、跑测试。其中三个文件和 CI 工作流相对 `7f1fc44` 的改动附在最后（“====”之后）。

## 请重点看这五处（每条先给结论，再给文件和行）

1. **`src/sate/improve.py` 的 `_adopt_promoted`**。这里把两条各自独立写成的改动合在了一起，冲突是手工解的：一条是“被打断的采纳由下一次批准补完”（`already_adopted`、`stored_case`），另一条是后来才有的“整包采纳”（`kept.get("kind") == "tree"` 那条路径）。现在补完的检查只对单条定义生效。问：有没有一种次序（打断发生在定义写入之后、用例写入之前；包在此期间变了；同一个 id 被别的用例占了）会采纳错东西、漏掉用例、或者把一个本该判为过期的批准当成有效？`baseline()` 里新加的包文件摘要（键 `TREE`）与整包路径用的 `tree.baseline` 会不会互相打架。
   相关测试：`tests/test_gate.py` 里以 `test_an_adoption_cut_off`、`test_a_cut_off_adoption` 开头的几条（它们用一个 `BaseException` 子类模拟进程被终止，因为写文件失败现在会被 `adopt_promoted` 接住并冻结）。这样模拟是否仍然测到了它们声称的东西。
2. **`src/sate/act.py` 的 `parse_reply` 和 `_steps`**。新增：模型用它自己的工具调用写法（`<invoke name="…">` 块）回复时，取第一个当作这一步的调用；回复完全不合协议时告诉它一次、这一步作废，连续第二次才结束运行。问：会不会把模型写在答案正文里的一段示例文本误当成调用；“告诉一次”会不会让一个本该失败的运行多花预算而不被上限拦住。
3. **`src/sate/tree.py` 的 `fence`、`_agents`、`_in_force`**。新增：包声明提示词受保护时，整包改动里动了提示词就在围栏拒绝；造候选时，磁盘上的定义如果不再等于上次从包里读到的值，就保留磁盘上的。问：有没有受保护的东西仍然能经整包路径被改；有没有已采纳的定义因此不再被带进候选而丢失。
4. **`.github/workflows/check.yml` 和 `check-macos.yml`**。现在 PR 上不跑破坏测试（`tests/break_the_code.py`），只在 main 推送、每周一和手动触发时跑；macOS 那一项拆成独立工作流。问：`ci-alert.yml` 还能不能在 main 变红时开帖、变绿时关帖；有没有哪种触发方式下破坏测试再也不跑了。
5. **`bench/case1/batch1/sonnet/README.md` 和 `README.md` 里“在模型上跑到哪一步”那一段**。问：这两处的每一句，是否都有 `bench/case1/batch1/sonnet/` 里的文件支撑；有没有把没做到的说成做到的。用 `python3 tools/scoreboard.py --results bench/case1/batch1/sonnet` 核对表里的数。

另外跑一遍 `python3 -m pytest -q tests/test_gate.py tests/test_run.py tests/test_tree.py tests/test_review_tree.py tests/test_case1.py`，报告结果。

## 规矩

- 只标两类：**让 main 现在就是坏的**（需要立刻修），和**其余**（一行一条，进停车场）。不要风格意见。
- 每条需要立刻修的，给出能复现的最小步骤或测试片段。
- 结论先行，一屏以内。

====

```diff
diff --git a/.github/workflows/check-macos.yml b/.github/workflows/check-macos.yml
new file mode 100644
index 0000000..395006b
--- /dev/null
+++ b/.github/workflows/check-macos.yml
@@ -0,0 +1,30 @@
+name: check-macos
+# The commands held by sandbox-exec, on main, on Mondays and by hand. Apart from `check`, so that
+# a macOS runner that was never assigned, and the run cancelled for it, does not make `check` red.
+on:
+  push:
+    branches: [main]
+  schedule:
+    - cron: "17 6 * * 1"
+  workflow_dispatch:
+concurrency:
+  group: check-macos-${{ github.ref }}
+  cancel-in-progress: false
+jobs:
+  macos:
+    name: commands held by sandbox-exec (macOS)
+    runs-on: macos-latest
+    steps:
+      - uses: actions/checkout@v4
+      - uses: actions/setup-python@v5
+        with:
+          python-version: "3.15"
+      - run: pip install pytest pyyaml
+      - name: tests, commands held by sandbox-exec
+        run: python -m pytest -q
+        env:
+          SATEC_SANDBOX_EXPECT: seatbelt
+      - name: the five counterexamples of the outside review
+        run: python tools/check_sate.py
+      - name: a script that tries every limit leaves nothing outside its copy
+        run: python tools/three_models.py --only scripted --reps 1 --expect seatbelt
diff --git a/.github/workflows/check.yml b/.github/workflows/check.yml
index f468b87..37c05ff 100644
--- a/.github/workflows/check.yml
+++ b/.github/workflows/check.yml
@@ -3,6 +3,9 @@ name: check
 # repository (a runner image, a new pytest) shows up without a commit. A push to a pull request's
 # branch starts one run, not two, and ends the run of the push before it. A red run on main opens
 # an issue for the owner: .github/workflows/ci-alert.yml.
+# A pull request runs everything but the mutation run, which runs on main, on Mondays and by hand.
+# The macOS half is a workflow of its own (check-macos.yml): a runner that never came does not
+# turn this one red.
 on:
   push:
     branches: [main]
@@ -38,6 +41,7 @@ jobs:
       - name: a script that tries every limit leaves nothing outside its copy
         run: python tools/three_models.py --only scripted --reps 1 --expect bwrap
       - name: each invariant's tests fail when its mechanism is taken out
+        if: github.event_name != 'pull_request'   # a quarter of an hour: on main, on Mondays and by hand
         run: python tests/break_the_code.py
       - name: the commands in the README, as written
         run: |
@@ -55,20 +59,3 @@ jobs:
           python3 src/build_multi_agents.py projects/airline-desk --regress --replies tests/fixtures/replies/airline-desk.yaml
       - name: documents (links, and each essay's markdown and HTML agree)
         run: python tools/check_docs.py
-  macos:
-    name: commands held by sandbox-exec (macOS)
-    runs-on: macos-latest
-    steps:
-      - uses: actions/checkout@v4
-      - uses: actions/setup-python@v5
-        with:
-          python-version: "3.15"
-      - run: pip install pytest pyyaml
-      - name: tests, commands held by sandbox-exec
-        run: python -m pytest -q
-        env:
-          SATEC_SANDBOX_EXPECT: seatbelt
-      - name: the five counterexamples of the outside review
-        run: python tools/check_sate.py
-      - name: a script that tries every limit leaves nothing outside its copy
-        run: python tools/three_models.py --only scripted --reps 1 --expect seatbelt
diff --git a/src/sate/act.py b/src/sate/act.py
index b90ae0d..1e11a1c 100644
--- a/src/sate/act.py
+++ b/src/sate/act.py
@@ -59,13 +59,19 @@ from records import BadCall, Blocked, Candidate, ModelFailed
 
 KINDS = ("model", "agent_run")
 ENV = ("PATH", "HOME", "LANG", "TMPDIR", "USER")      # what every agent run's command sees
+INVOKE = re.compile(r'<invoke name="([^"]+)">(.*?)</invoke>', re.S)       # a tool call as a larger model writes it unasked
+PARAMETER = re.compile(r'<parameter name="([^"]+)">(.*?)</parameter>', re.S)
 DEFINITION = re.compile(r"\{([A-Za-z_][\w-]*)\.([\w.-]+)\}")    # {criteria.max_words}: a definition the agent reads
 
 
 def parse_reply(text: str) -> dict:
     """The protocol object in a model reply. Models wrap it in a code fence, write a line before
     it or let a stray word trail after it; what stands around it is dropped. The first JSON object
-    that holds one of `call`, `artifact`, `blocker` is the reply, and it is held to the protocol."""
+    that holds one of `call`, `artifact`, `blocker` is the reply, and it is held to the protocol.
+
+    A reply with no such object that holds a tool call in the model's own form, `<invoke name=...>`
+    with its `<parameter>`s, is that call: the first one, every argument a string. Larger models
+    write several of these a reply however the prompt asks; the rest are asked again."""
     decoder, found, at = json.JSONDecoder(), None, text.find("{")
     while at >= 0:
         try:
@@ -78,6 +84,9 @@ def parse_reply(text: str) -> dict:
             break
         found = found if found is not None else value
         at = text.find("{", end)
+    own = INVOKE.search(text)
+    if own and not (isinstance(found, dict) and {"call", "artifact", "blocker"} & set(found)):
+        return {"call": {"tool": own.group(1), "args": {k: v.strip() for k, v in PARAMETER.findall(own.group(2))}}}
     if not isinstance(found, dict):
         raise ModelFailed(f"the reply holds no JSON object: {text.strip()[:200]!r}")
     if len({"call", "artifact", "blocker"} & set(found)) != 1:
@@ -134,10 +143,20 @@ class Act:
     # -- kind `model`
 
     def _steps(self, agent, run, feedback) -> Candidate:
-        iface, observations = agent.interface, []
+        iface, observations, said = agent.interface, [], False
         for _ in range(self.spec["max_steps"]):
             iface.hurm.human.check_stop(f"{agent.name}.act")
-            reply = parse_reply(iface.hurm.runtime.infer(run.binding, self.prompt(agent, run, feedback, observations)))
+            text = iface.hurm.runtime.infer(run.binding, self.prompt(agent, run, feedback, observations))
+            try:
+                reply = parse_reply(text)
+            except ModelFailed as bad:               # not the protocol (a larger model writes tool calls its own way):
+                if said:                             # it is told once, and the step is spent. Twice running ends the run
+                    raise
+                said = True
+                observations.append({"refused": f"{bad}. Reply with one JSON object and nothing else: "
+                                                "one `call`, or the `artifact`, or a `blocker`. One call a reply"})
+                continue
+            said = False
             if "artifact" in reply:
                 return Candidate(artifact=reply["artifact"])
             if "blocker" in reply:
diff --git a/src/sate/improve.py b/src/sate/improve.py
index 6fc5b60..c2a36f5 100644
--- a/src/sate/improve.py
+++ b/src/sate/improve.py
@@ -173,7 +173,7 @@ def fix_record(hurm, by: str, back: dict, adopted, why: str, error: dict) -> dic
 
 
 def issue_body(error: dict, why: str) -> str:
-    where = f"regression case `{error['case']['id']}`" if error.get("case") else f"run `{error.get('run')}`"
+    where = f"run `{error['run']}`" if error.get("run") else f"regression case `{error['case']['id']}`"
     return "\n".join([
         f"Error `{error['id']}` at `{error.get('agent')}` ({where}): {error.get('status')}.", "",
         "What failed:", "", "```json", json.dumps(error.get("failed"), ensure_ascii=False, indent=1, default=str)[:3000], "```", "",
@@ -544,9 +544,45 @@ def promote(hurm, proposal: Proposal, case=None, error=None) -> str | None:
 
 
 def baseline(hurm) -> dict:
-    """What a change is checked against: the version of every definition as it stands now."""
+    """What a change is checked against: the version of every definition as it stands now and,
+    when the system was built from a package folder, the digest of that package's files and of
+    every package under it (`package_tree`). A criterion, a tool or a child changed on disk is a
+    change of the baseline as much as a definition adopted in memory."""
     memory = hurm.memory
-    return {sid: memory.versions(sid) for sid, source in sorted(memory.sources.items()) if source["form"] == "definitions"}
+    said = {sid: memory.versions(sid) for sid, source in sorted(memory.sources.items()) if source["form"] == "definitions"}
+    home = hurm.tooluse.home
+    if home is not None and Path(home).is_dir():
+        said[TREE] = package_tree(Path(home), state=hurm.runtime.dir.parent)
+    return said
+
+
+TREE = "the package's files"                             # the key of the package digest in a baseline
+
+
+def package_tree(home: Path, state: Path | None = None) -> str:
+    """The digest of the package at HOME and of every package its `systems:` names, followed down:
+    each file's path and bytes, with the folder of each child named as system.yaml names it. A
+    folder of state, of git or of compiled files is not part of a package."""
+    import package as packages                      # the package reader; imported here, as the build does
+    from hurm import sandbox
+    skip = {sandbox.state_root(state).resolve()} if state is not None else set()
+    digest, todo, seen = hashlib.sha256(), [("", Path(home).resolve())], set()
+    while todo:
+        label, folder = todo.pop(0)
+        if folder in seen:
+            continue
+        seen.add(folder)
+        files = sorted(p for p in folder.rglob("*") if p.is_file()
+                       and not {".git", "__pycache__"} & set(p.relative_to(folder).parts)
+                       and not any(s == p.resolve() or s in p.resolve().parents for s in skip))
+        for path in files:
+            digest.update(f"{label}{path.relative_to(folder).as_posix()}".encode() + b"\0" + path.read_bytes() + b"\0")
+        try:
+            systems = packages.read(folder).get("systems") or {}
+        except Exception:                            # not a package to read: its files are all there is
+            systems = {}
+        todo += [(f"{label}{name}/", (folder / str(rel)).resolve()) for name, rel in sorted(systems.items())]
+    return digest.hexdigest()
 
 
 def sealed(at) -> str:
@@ -598,6 +634,22 @@ def _adopt_promoted(hurm, fix: dict, by: str) -> dict:
                 "why": f"approved, but it is not what the human was asked about: {problem}"}
     case = kept.get("case") if isinstance(kept.get("case"), dict) else None
     stale, whole = None, kept.get("kind") == "tree"
+    proposal = None if whole else Proposal(**kept["proposal"])
+    if proposal is not None and already_adopted(hurm, proposal, kept.get("baseline")):   # an adoption cut off after the definition was written
+        record = {"source": proposal.source, "name": proposal.name, "readback": True, "resumed": True,
+                  "version": hurm.memory.versions(proposal.source).get(proposal.name)}
+        if case is not None and case.get("id") in hurm.runtime.case_ids():
+            if stored_case(hurm.runtime, case["id"]) != case:   # the id holds another case: this one never joined
+                problem = (f"the definition is in effect, but the id of its case {case['id']!r} "
+                           "holds another case since")
+                hurm.runtime.log("blocked", {"candidate": str(at), "proposal": proposal.id, "problem": problem})
+                hurm.human.freeze({"candidate": str(at), "proposal": proposal.id,
+                                   "why": f"an adoption cut off before its case was written cannot finish: {problem}"})
+                return {"adopted": False, "frozen": True, "why": f"approved, but not finished: {problem}"}
+        elif case is not None:
+            hurm.runtime.add_case(case)
+        hurm.runtime.log("adoptions", {**record, "proposal": proposal.id, "authorized_by": by})
+        return record
     if kept.get("baseline") != (tree.baseline(hurm) if whole else baseline(hurm)):
         now = tree.baseline(hurm) if whole else baseline(hurm)
         was = kept.get("baseline") or {}
@@ -624,13 +676,42 @@ def _adopt_promoted(hurm, fix: dict, by: str) -> dict:
                                                              "it is to be checked again"}
         except (PackageError, OSError) as failed:
             return {"adopted": False, "frozen": True, "why": not_written(hurm, at, change.get("id"), failed)}
-    proposal = Proposal(**kept["proposal"])
-    record = adopted(hurm, proposal, by)             # the definition and its case take effect together
+    record = adopted(hurm, proposal, by)             # the definition, then its case: cut off between the two, the
+                                                     # next approval of the same question finishes (already_adopted)
     if case is not None:
         hurm.runtime.add_case(case)
     return record
 
 
+def stored_case(runtime, case_id: str) -> dict | None:
+    """The case the regression set holds under CASE_ID, as written: one added since, or one the
+    package gives. None: there is none."""
+    path = runtime.dir / "cases" / f"{case_id}.json"
+    if path.is_file():
+        return json.loads(path.read_text())
+    return next((json.loads(json.dumps(c)) for c in runtime.package_cases if c["id"] == case_id), None)
+
+
+def already_adopted(hurm, proposal: Proposal, was) -> bool:
+    """Whether PROPOSAL is in effect already, written by an adoption that was cut off before its
+    case joined the set: the definition's current version is this proposal's, with its text, and
+    everything else stands as the candidate was checked on. A read is not enough: the version
+    must name the proposal that wrote it."""
+    memory, was = hurm.memory, was or {}
+    current = memory.versions(proposal.source).get(proposal.name) if proposal.source in memory.sources else None
+    if current is None:
+        return False
+    made = next((h for h in memory.history(proposal.source, proposal.name) if h["version"] == current), {})
+    if made.get("reference") != proposal.id or made.get("kind") != "reusable-change" \
+            or memory.read(proposal.source, proposal.name) != proposal.text:
+        return False
+    now = baseline(hurm)
+    before = was.get(proposal.source, {}).get(proposal.name)
+    rest = lambda b: {s: ({n: v for n, v in names.items() if n != proposal.name} if s == proposal.source else names)  # noqa: E731
+                      for s, names in b.items()}                 # the package digest is a string, kept as it is
+    return before != current and rest(now) == rest(was)
+
+
 def pull_request_body(proposal: Proposal, report: dict, case, error) -> str:
     ev = proposal.evidence or {}
     lines = [f"A fix proposed by `{proposal.by}`, for an error the system wrote down. **Merge to adopt it, close to reject it.**", ""]
diff --git a/src/sate/tree.py b/src/sate/tree.py
index 61467ea..f841bb9 100644
--- a/src/sate/tree.py
+++ b/src/sate/tree.py
@@ -19,8 +19,8 @@ What the builder leaves in `world/tree` is compared with `tree/`. Five things ar
 this order, none of which asks anyone:
 
     fence     a builder writes scripts under `tools/`, the list of tools, and the file of the one
-              agent whose run failed: its prompt and its list of tools, and not if it is an
-              evaluator. Anything else is a human's: an oracle, human.yaml, the cases, the budget,
+              agent whose run failed: its list of tools and its prompt if the source is unprotected.
+              An evaluator's file is a human's, as are oracles, human.yaml, the cases, the budget,
               the shape of the system, memory.yaml, an agent's role, criteria or authority, any
               other agent, a tool that is not a script under `tools/`, a script another agent has
               or a check is made with, another package of the tree. A change set that does not
@@ -176,20 +176,29 @@ def _named(place: Path, origin: Path, inside: Path, seen=None):
 
 def _in_force(place: Path, hurm):
     """Write into the copy at PLACE what the system holds and its package does not: a definition
-    adopted since, a case adopted since. A case whose id the package already holds is not written
-    again: it reached the package with an earlier adoption, and the one there, as its owner has
-    it now, is the one the tree carries."""
+    adopted since, a case adopted since. A definition edited on disk since it was last read and
+    a case whose id the package already holds are carried as the package has them now."""
     import package as packages
     from sate import improve
     given = packages.read(place)
     prompts = {a["name"]: (a.get("act") or {}).get("prompt") for a in given["agents"]}
+    sources = {s["id"]: s for s in given["hurm"]["memory"]["sources"]}
+    protected = given["hurm"]["human"]["protected"]
     for sid, source in hurm.memory.sources.items():
-        if source["form"] != "definitions":
+        if source["form"] != "definitions" or sid in protected:
             continue
-        items = prompts if source.get("from") == "agents" else source.get("items") or {}
+        items = prompts if source.get("from") == "agents" else sources.get(sid, {}).get("items") or {}
         for name in hurm.memory.names(sid):
             text = hurm.memory.read(sid, name)
-            if name not in items or as_text(items[name]) != text:
+            if name not in items:                    # adopted under a name the package never had
+                improve.write_into_package(place, hurm.memory.sources, sid, name, text)
+                continue
+            on_disk = as_text(items[name])
+            if on_disk == text:
+                continue
+            last = max((v["version"] for v in hurm.memory.history(sid, name) if v["by"] == "package"),
+                       key=lambda version: int(version[1:]), default=None)
+            if last is not None and on_disk == hurm.memory.read(sid, name, last):
                 improve.write_into_package(place, hurm.memory.sources, sid, name, text)
     path = place / "cases.yaml"
     held = {c.get("id") for c in yaml.safe_load(path.read_text()) or [] if isinstance(c, dict)}
@@ -284,7 +293,10 @@ def fence(at, changed: dict, agent=None) -> list:
     try:                                             # read as it would be in force: the builder's copy holds no cases
         laid = _lay(at, changed, at / "fenced")
         before, after = packages.read(at / "tree" / TARGET), packages.read(laid / "tree" / TARGET)
-        return said + _agents(before, after, agent) + _tools(before, after, changed, agent)
+        protected = before["hurm"]["human"]["protected"]
+        prompts_protected = any(s.get("from") == "agents" and s["id"] in protected
+                                for s in before["hurm"]["memory"]["sources"])
+        return _agents(before, after, agent, prompts_protected) + _tools(before, after, changed, agent)
     except UNREAD as problem:                        # a file where a folder is due, text that is none, a shape no package has
         return [f"{TARGET}: with the change it does not read as a package ({type(problem).__name__}), "
                 "so what the change reaches cannot be told"]
@@ -292,7 +304,7 @@ def fence(at, changed: dict, agent=None) -> list:
         shutil.rmtree(at / "fenced", ignore_errors=True)
 
 
-def _agents(before: dict, after: dict, agent=None) -> list:
+def _agents(before: dict, after: dict, agent=None, prompts_protected=False) -> list:
     said, now = [], {a["name"]: a for a in after["agents"]}
     fresh = ({t["name"] for t in after["hurm"]["tooluse"]["tools"]}            # the tools this change brings
              - {t["name"] for t in before["hurm"]["tooluse"]["tools"]})
@@ -307,6 +319,8 @@ def _agents(before: dict, after: dict, agent=None) -> list:
             said.append(f"agents/{name}.yaml: an agent's role, criteria and improvement loop")
         elif rest(was, "recreate", ("tools",)) != rest(a, "recreate", ("tools",)):
             said.append(f"agents/{name}.yaml: what an agent reads, writes and runs on")
+        elif prompts_protected and (was.get("act") or {}).get("prompt") != (a.get("act") or {}).get("prompt"):
+            said.append(f"agents/{name}.yaml: the agent's prompt is protected")
         elif rest(was, "act", ("prompt",)) != rest(a, "act", ("prompt",)):
             said.append(f"agents/{name}.yaml: how an agent acts, beyond its prompt")
         elif set((was.get("recreate") or {}).get("tools") or []) - set((a.get("recreate") or {}).get("tools") or []):
```
