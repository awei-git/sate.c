"""Three additions to the package form (docs/builder.md §2), each one part of the framework:

    memory source, supplied_by system   Memory: a file kept across runs; restore writes it only once
    human.gates[] before TOOL           Human: a gate the run asks before that act tool runs
    runtime.scheduler "every N s"       Runtime: an interval entry in hurm.runtime.scheduler

Built from the storefront-sale package with the three added; the replay set must pass, including
the case where the owner refuses at the judgment point."""
import hashlib
import json
import sys
from pathlib import Path

from satec import execjson
from satec.build import build

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pkgtext import edit, put, text as package_text  # noqa: E402


def _additions(root, index, only_when=None):
    index["human"]["gates"].append({"id": "go-live", "before": "publish_sale", "timeout_s": 600,
                                    "on_timeout": "skip", "only_when": only_when})
    (root / "memory/history.md").write_text("# Past sales\n")
    index["memory"]["sources"].insert(0, {"id": "history.md", "file": "memory/history.md", "sha256": "",
                                          "supplied_by": "system", "writers": []})
    index["runtime"]["scheduler"] = [{"schedule": "every 86400 s"}]


def variant(tmp_path, change=None, name="storefront-sale") -> Path:
    """The storefront-sale package with the three additions, then CHANGE(root, index), as a package."""
    def both(root, index):
        _additions(root, index)
        if change:
            change(root, index)
    return put(edit(package_text("storefront-sale"), both), tmp_path / name)


def _source(index, sid):
    return next(s for s in index["memory"]["sources"] if s["id"] == sid)


def test_the_additions_build_and_regress(tmp_path):
    out = tmp_path / "built"
    r = build(variant(tmp_path), out)
    assert r["built"] and all(ok for _, ok, _ in r["checks"]), r["checks"]
    rows = {cid: (ok, detail) for cid, ok, detail in r["regression"]}
    assert all(ok for ok, _ in rows.values()), rows
    assert "go-live-refused" in rows
    doc = execjson.load(out / "project.json")
    gate = doc["hurm"]["human"]["gates"][0]
    assert (gate["id"], gate["timeout_s"], gate["on_timeout"]) == ("go-live", 600, "apply_rule")
    assert doc["hurm"]["runtime"]["scheduler"][0]["schedule"] == "every 86400 s"
    assert any(s["id"] == "state.history_md" and s["form"] == "state" for s in doc["hurm"]["memory"]["sources"])
    ids = [s["id"] for s in doc["flow"]]
    assert ids.index("go-live") < ids.index("publish_sale")


def test_a_state_file_is_kept_across_runs(tmp_path):
    out = tmp_path / "built"
    build(variant(tmp_path), out, verify=False)
    work = tmp_path / "work"
    restore = execjson.resolve("storefront_sale_built_tools:restore", out)
    restore(work)
    assert (work / "history.md").read_text() == "# Past sales\n"
    (work / "history.md").write_text("# Past sales\n- winter\n")
    (work / "banner.txt").write_text("changed")
    restore(work)
    assert (work / "history.md").read_text() == "# Past sales\n- winter\n"
    assert (work / "banner.txt").read_text() == (out / "seed" / "banner.txt").read_text()


def test_a_judgment_point_before_a_tool_that_is_not_an_act_tool_is_refused(tmp_path):
    doc = variant(tmp_path, lambda root, index: index["human"]["gates"][0].update(before="margin_report"))
    r = build(doc, tmp_path / "built")
    assert not r["built"]
    assert any("margin_report, which is not an act tool" in n["what"] for n in r["needs_human"])


def test_the_queue_runs_a_json_system_on_its_schedule(tmp_path):
    """Runtime's scheduler (satec queue) runs a built JSON system every interval, in the same
    working directory, so a state file carries over from one run to the next."""
    from satec.schedule import Scheduler
    out = tmp_path / "built"
    build(variant(tmp_path), out, verify=False)
    case = next(c for c in json.loads((out / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    now = [1000.0]
    sch = Scheduler(tmp_path / "queue", clock=lambda: now[0], emit=lambda m: None)
    work = tmp_path / "work"
    sch.submit(out / "project.json", every_s=86400, name="sale", run_args={
        "vars": {"workdir": str(work)}, "repo": str(out),
        "replay": str(out / "regression" / case["replay"]),
        "answers": {"go-live": [{"choice": "approve", "by": "merch-lead"}]}})
    sch.tick(None)
    (work / "history.md").write_text("# Past sales\n- winter\n")
    now[0] += 86400
    sch.tick(None)
    row = sch.entries()[0]
    assert [h["status"] for h in row["history"]] == ["delivered", "delivered"]
    assert row["due"] == now[0] + 86400
    assert (work / "history.md").read_text() == "# Past sales\n- winter\n"
    assert (work / "published" / "sale.json").exists()


def test_a_four_backtick_fence_holds_a_doc_with_fences_of_its_own():
    """In the retired single-document form (read only by `satec convert`), a file whose content is
    itself a doc is fenced with four backticks; its own headings and three-backtick fences stay
    inside it."""
    from satec.convert import _fences, _split
    inner = "# x: y\n\n## Goal\n\nz\n\n```python\nprint(1)\n```\n"
    text = f"## Files\n\n### `system.md` (artifact)\n\n````markdown\n{inner}````\n\n## Criteria\n\n- C1 (outcome): ok\n"
    parts = _split(text, 2)
    assert [h for h, _ in parts] == ["", "Files", "Criteria"]
    assert _fences(parts[1][1]) == [inner]


def test_building_puts_back_the_callers_own_module_of_the_same_name(tmp_path):
    """Found in the fixed-point trial: the architect built a system whose tools module had the
    architect's own module name, and afterwards the architect's tool calls reached the built one."""
    import sys
    import types
    from satec.build import _modules
    out = tmp_path / "built"
    build(variant(tmp_path), out, verify=False)
    names = _modules(execjson.load(out / "project.json"))
    mine = {n: types.ModuleType(n) for n in names}
    sys.modules.update(mine)
    try:
        r = build(variant(tmp_path), tmp_path / "again")
        assert r["built"] and all(ok for _, ok, _ in r["regression"])
        assert all(sys.modules.get(n) is m for n, m in mine.items())
    finally:
        for n in names:
            sys.modules.pop(n, None)


def test_an_input_file_is_supplied_each_run_and_protected_during_it(tmp_path):
    """Found in trials (a) and (c): a run's input (the day's issues, the ticket) was a fixture,
    restored from the doc on every run, so the system could only ever see its own example. An
    `input` file is the owner's for each run: restore leaves it, and no one may change it."""
    doc = put(edit(package_text("storefront-sale"),
                   lambda root, index: _source(index, "catalog.json").update(supplied_by="owner")), tmp_path / "pkg")
    out = tmp_path / "built"
    r = build(doc, out)
    assert r["built"] and all(ok for _, ok, _ in r["checks"]), r["checks"]
    rows = {cid: ok for cid, ok, _ in r["regression"]}
    assert all(rows.values()) and "protected-catalog.json-changed" in rows, rows
    restore = execjson.resolve("storefront_sale_built_tools:restore", out)
    check = execjson.resolve("storefront_sale_built_tools:check_protected", out)
    work = tmp_path / "work"
    work.mkdir()
    today = json.loads((out / "seed" / "catalog.json").read_text())
    today["items"]["kettle"] = {"price": 3000, "cost": 1500}
    (work / "catalog.json").write_text(json.dumps(today))
    restore(work)
    assert "kettle" in json.loads((work / "catalog.json").read_text())["items"]
    assert check(work)["intact"]
    (work / "catalog.json").write_text("{}")
    assert check(work)["changed"] == ["catalog.json"]
    restore(tmp_path / "fresh")
    assert (tmp_path / "fresh" / "catalog.json").read_text() == (out / "seed" / "catalog.json").read_text()


def test_a_refused_run_leaves_no_artifact_under_its_delivered_name_and_exits_3(tmp_path):
    """Found in trial (b): a run that was not accepted left the refused report.md in place and
    exited 0, so on a schedule it would read as the day's report."""
    import subprocess
    import sys
    out = HERE / "examples" / "built" / "dupcharge"
    work = tmp_path / "work"

    def run(case):
        return subprocess.run([sys.executable, "-m", "satec", "run", str(out / "project.json"), "--repo", str(out),
                               "--replay", str(out / "regression" / "replay" / f"{case}.json"),
                               "--var", f"workdir={work}", "--out", str(tmp_path / "out.json")],
                              cwd=HERE, capture_output=True, text=True)
    done = run("starting-artifact-refused")
    assert done.returncode == 3, done.stderr[-500:]
    assert not (work / "charge.py").exists() and (work / "refused" / "charge.py").exists()
    outcome = json.loads((work / "outcome.json").read_text())
    assert outcome["refused_files"] == ["refused/charge.py"]
    done = run("known-good-accepted")
    assert done.returncode == 0, done.stderr[-500:]
    assert (work / "charge.py").exists() and not (work / "refused").exists()


def test_the_judgment_point_shows_the_owner_the_work_itself(tmp_path):
    """Found in trial (c): the question showed "work": {"decision.json": null, "reply.txt": null}."""
    out = tmp_path / "built"
    build(variant(tmp_path), out, verify=False)
    case = next(c for c in json.loads((out / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    clients = {n: execjson.ReplayClient(n, r)
               for n, r in execjson.load_replay(out / "regression" / case["replay"]).items()}
    execjson.run(execjson.load(out / "project.json"), clients=clients, repo=out,
                 variables={"workdir": str(tmp_path / "work")}, state_dir=tmp_path / "state",
                 answers={"go-live": [{"choice": "approve", "by": "merch-lead"}]})
    q = json.loads(next((tmp_path / "state" / "human").glob("*go-live.question.json")).read_text())
    work = q["question"]["proposal"]["work"]
    assert set(work) == {"discounts.json", "banner.txt"} and all(work.values()), work
    assert work["banner.txt"] == (out / "regression" / "known-good" / "banner.txt").read_text()


def _conditional(tmp_path, cond):
    when = {"tool": "margin_report", "field": "ok", "is": cond == "true"}
    doc = variant(tmp_path, lambda root, index: index["human"]["gates"][0].update(only_when=when), f"pkg-{cond}")
    out = tmp_path / f"built-{cond}"
    r = build(doc, out)
    assert r["built"] and all(ok for _, ok, _ in r["checks"]) and all(ok for _, ok, _ in r["regression"]), r
    assert "go-live-refused" not in {cid for cid, _, _ in r["regression"]}
    case = next(c for c in json.loads((out / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    clients = {n: execjson.ReplayClient(n, rr)
               for n, rr in execjson.load_replay(out / "regression" / case["replay"]).items()}
    state = tmp_path / f"state-{cond}"
    execjson.run(execjson.load(out / "project.json"), clients=clients, repo=out,
                 variables={"workdir": str(tmp_path / f"work-{cond}")}, state_dir=state,
                 answers={"go-live": [{"choice": "approve", "by": "merch-lead"}]})
    return sorted((state / "human").glob("*.question.json")), tmp_path / f"work-{cond}"


def test_a_judgment_point_with_a_condition_is_asked_only_when_it_holds(tmp_path):
    """Found in trial (c): the owner asked to be asked only about refunds above 200 dollars, and the
    point was asked on every run. A gate's only_when {tool, field, is} reads an observe tool of the package."""
    asked, work = _conditional(tmp_path, "false")          # the known-good passes the margin report
    assert asked == [] and (work / "published" / "sale.json").exists()
    asked, work = _conditional(tmp_path, "true")
    assert len(asked) == 1 and (work / "published" / "sale.json").exists()


def test_a_condition_on_a_tool_that_is_not_an_observe_tool_is_refused(tmp_path):
    when = {"tool": "publish_sale", "field": "ok", "is": True}
    doc = variant(tmp_path, lambda root, index: index["human"]["gates"][0].update(only_when=when))
    r = build(doc, tmp_path / "built")
    assert not r["built"] and any("not an observe tool" in n["what"] for n in r["needs_human"])


def test_a_refused_live_run_is_kept_as_a_candidate_replay_case(tmp_path):
    """Evolution's input: a live run that is not accepted is written to STATE/evolution/candidates
    with every reply it got and the input files, so it can be replayed offline."""
    from satec.flow import candidate
    from types import SimpleNamespace

    class Live:                                       # stands for a live client
        name = "model-patcher"
    work = tmp_path / "work"
    work.mkdir()
    (work / "orders.csv").write_text("a,b\n")
    import hashlib
    sha = hashlib.sha256(b"a,b\n").hexdigest()
    (work / "tool-log.jsonl").write_text(json.dumps({"tool": "restore", "result": {"files": {"orders.csv": sha}}}) + "\n")
    flow = SimpleNamespace(clients={"model-patcher": Live()}, vars={"workdir": str(work), "as_of": "2026-12-14"},
                           sys=SimpleNamespace(emit=lambda m: None))
    out = {"payload": {"verdict": {"route": "revise"}}, "output": {"status": "partial"},
           "calls": [{"agent": "patcher", "step": "work", "client": "model-patcher", "reply": "x"},
                     {"agent": "patcher", "step": "work", "client": "model-patcher", "reply": "y"}]}
    path = candidate(out, flow, tmp_path / "state")
    got = json.loads(path.read_text())
    assert got["replay"] == {"model-patcher": {"patcher.work": ["x", "y"]}}
    assert got["files"] == {"orders.csv": "a,b\n"} and got["variables"] == {"as_of": "2026-12-14"}
    out["payload"]["verdict"]["route"], out["output"]["status"] = "accept", "delivered"
    assert candidate(out, flow, tmp_path / "state") is None


INPUT_TOOLS = '''import json
from pathlib import Path


def check_catalog(workdir):
    try:
        items = json.loads((Path(workdir) / "catalog.json").read_text())["items"]
    except (OSError, ValueError, KeyError) as error:
        return {"ok": False, "summary": f"catalog.json cannot be read: {error}"}
    bad = [name for name, item in items.items() if not isinstance(item.get("price"), int) or item["price"] <= 0]
    return {"ok": not bad, "summary": "every price is a positive whole number of cents" if not bad
            else "price is not a positive whole number of cents: " + ", ".join(bad)}
'''

CHECK_CONTRACT = ('reads catalog.json and reports every item whose price is not a positive whole number of cents; ok is false when any is. Writes nothing.')


def add_input_check(root, index):
    """The observe tool check_catalog, in its own tool file, run first: the input check."""
    (root / "tools").mkdir(exist_ok=True)
    (root / "tools/input_tools.py").write_text(INPUT_TOOLS)
    index["tooluse"]["files"].insert(0, {"id": "input_tools.py", "file": "tools/input_tools.py", "sha256": ""})
    index["tooluse"]["whitelist"].insert(0, {"tool": "check_catalog", "mode": "observe", "contract": CHECK_CONTRACT,
                                             "entrypoint": {"ref": "input_tools.py:check_catalog"},
                                             "readback": {"ref": None}, "runs": "first", "args": {}})


def test_an_input_check_refuses_bad_input_before_any_model_call(tmp_path):
    """Trial (b), day 4: a malformed input cost two model calls and was refused with a Python error.
    An observe tool with "runs": "first" checks the input right after the restore. It is the run's
    admission: placed before the first agent step, a result with ok false ends the run with no
    Output (no_output, input.refused) and the check's words as the reason; no branch is built."""
    import subprocess

    def check(root, index):
        _source(index, "catalog.json").update(supplied_by="owner")
        add_input_check(root, index)
    doc = put(edit(package_text("storefront-sale"), check), tmp_path / "pkg")
    out = tmp_path / "built"
    r = build(doc, out)
    assert r["built"] and all(ok for _, ok, _ in r["checks"]) and all(ok for _, ok, _ in r["regression"]), r
    ids = [s["id"] for s in execjson.load(out / "project.json")["flow"]]
    assert ids[:3] == ["restore", "check_catalog", "work"]
    work = tmp_path / "work"
    work.mkdir()
    bad = json.loads((out / "seed" / "catalog.json").read_text())
    bad["items"]["mug"]["price"] = "24.00"
    (work / "catalog.json").write_text(json.dumps(bad))
    case = next(c for c in json.loads((out / "regression" / "cases.json").read_text())["cases"]
                if c["id"] == "known-good-accepted")
    done = subprocess.run([sys.executable, "-m", "satec", "run", str(out / "project.json"), "--repo", str(out),
                           "--replay", str(out / "regression" / case["replay"]), "--var", f"workdir={work}",
                           "--out", str(tmp_path / "out.json")], cwd=HERE, capture_output=True, text=True)
    assert done.returncode == 3, done.stderr[-800:]
    res = json.loads((tmp_path / "out.json").read_text())
    o = res["output"]
    assert (o["status"], o["error_class"], o["verdict"]) == ("no_output", "input.refused", None)
    assert "mug" in o["reason"] and o["evidence"]["model_calls"] == 0
    # the run started from an Assignment: the input files by name and sha256, nothing else
    task = res["task"]
    assert set(task["payload"]) == {"inputs"} and task["criteria"]
    assert task["payload"]["inputs"]["catalog.json"] == hashlib.sha256((work / "catalog.json").read_bytes()).hexdigest()
    tools_run = [json.loads(line)["tool"] for line in (work / "tool-log.jsonl").read_text().splitlines()]
    assert tools_run == ["restore", "check_catalog", "write_outcome"], tools_run
    assert "apply_patch" not in tools_run                   # no worker reply was ever applied
    assert (work / "refused").exists() and not (work / "published").exists()
