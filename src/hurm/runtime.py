"""R · Runtime: inference and execution, scheduling and budgets, recovery and controls.

Reads `runtime.yaml` of a project package, and its regression set, `cases.yaml`:

    models:
      - {id: small, provider: claude-cli, model: claude-haiku-5-5, version: "5.5",
         family: claude, effort: low, timeout_s: 120}
    budget:
      - {dimension: money_usd, warning: 0.5, hard_cap: 1.0}
      - ...
    regression: {select: 5}
    claim_window_s: 300

What Runtime owns: the model calls, the timeout on every external call, the budget ledger (a
warning line and a hard cap per dimension; only a human widens), the claims an agent's status
rests on, the probe records, and the regression set, which it selects and runs itself.

A case runs live, on the models the package names, or on recorded replies. Recorded replies are
not part of a package: whoever runs the cases offline hands them in, by case id.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from records import HardCap, HumanStop, ModelFailed, PackageError, Timeout

DIMENSIONS = ("money_usd", "model_calls", "attempts", "tool_calls", "delegations")
REQUIRED = ("money_usd", "model_calls", "attempts")
PROVIDERS = ("claude-cli",)
BASE_ENV = ("PATH", "LANG", "LC_ALL", "TMPDIR")     # what a contained command sees of the caller's environment


def _kill_group(pid: int):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class Budget:
    """One warning line and one hard cap per dimension. Crossing the warning line asks the human
    once and the run goes on; at the hard cap the answer is looked for once more, and without one
    Runtime stops. Nothing but a human's answer moves a cap up.

    Three layers. The package's lines are the baseline and never change. Each top-level task gets
    its own lines, derived from the baseline and lowered by what its assignment allows (`reset`).
    A child system's task is given what its caller allows, drawn from what the caller has left.

    A count (model calls, attempts, tool calls, delegations) is charged before the thing it counts
    is sent, so the hard cap stops it from being sent. Money is reserved before a call, up to the
    most the call may cost, and settled with what it cost after (`reserve`, `settle`). A call that
    cannot be given an upper bound makes money a stop-after line: it is charged when it is known,
    and the cap stops the next call."""

    def __init__(self, lines: list, human):
        self.base = {b["dimension"]: {"warning": b["warning"], "hard_cap": b["hard_cap"]} for b in lines}
        self.human = human
        self.reset()

    def reset(self, limits: dict | None = None):
        """A new top-level task, with lines derived from the baseline. LIMITS is what its assignment
        allows: a cap can come down, never up. The baseline itself is not touched."""
        self.lines = {d: dict(line) for d, line in self.base.items()}
        self.spent, self.held, self.warned, self.events = {d: 0.0 for d in self.lines}, {d: 0.0 for d in self.lines}, {}, []
        for dimension, most in (limits or {}).items():
            if dimension in self.lines and most < self.lines[dimension]["hard_cap"]:
                self.lines[dimension] = {"warning": min(self.lines[dimension]["warning"], most), "hard_cap": most}

    def charge(self, dimension: str, amount: float, where: str, run=None):
        """AMOUNT spent on DIMENSION. RUN, when given, is the run it is spent for: its own cost is
        what was charged to it, never a difference of the global totals."""
        if run is not None:
            run.cost[dimension] = run.cost.get(dimension, 0.0) + amount
        if dimension not in self.lines:
            return
        self.spent[dimension] += amount
        self._lines(dimension, where)

    def reserve(self, dimension: str, bound: float, where: str) -> float:
        """Hold BOUND of DIMENSION for one call before it is made; HardCap if it would not fit.
        Returns what is held, for `settle`."""
        if dimension not in self.lines:
            return 0.0
        over = lambda: (self.spent[dimension] + self.held[dimension] + bound > self.lines[dimension]["hard_cap"]  # noqa: E731
                        or self.spent[dimension] + self.held[dimension] >= self.lines[dimension]["hard_cap"])
        if over():
            self._decided(dimension, self._answer(dimension))
            line = self.lines[dimension]
            if over():
                self.events.append({"line": dimension, "event": "hard_cap", "spent": self.spent[dimension],
                                    "reserving": bound, "at": where})
                raise HardCap(f"{dimension}: {bound:g} more would cross the hard cap {line['hard_cap']:g} at {where}")
        self.held[dimension] += bound
        return bound

    def settle(self, dimension: str, held: float, actual: float, where: str, run=None):
        """Release what `reserve` held for one call and charge what it cost."""
        if dimension in self.held:
            self.held[dimension] = max(0.0, self.held[dimension] - held)
        self.charge(dimension, actual, where, run)

    def _lines(self, dimension: str, where: str):
        line, spent = self.lines[dimension], self.spent[dimension]
        if spent > line["warning"] and dimension not in self.warned:
            self.events.append({"line": dimension, "event": "warning", "spent": spent, "at": where})
            d = self.human.ask("budget_widen", {"dimension": dimension, "spent": spent, "at": where,
                                                "warning": line["warning"], "hard_cap": line["hard_cap"]}, wait=False)
            self.warned[dimension] = d.id or d.question
            self._decided(dimension, d)
        if spent > line["hard_cap"]:
            self._decided(dimension, self._answer(dimension))        # an answer that came since
            line = self.lines[dimension]
            if spent > line["hard_cap"]:
                self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "at": where})
                raise HardCap(f"{dimension} hard cap {line['hard_cap']:g} crossed at {where}")

    def _answer(self, dimension: str):
        asked = self.warned.get(dimension)
        return self.human.consume(asked) if asked else None

    def _decided(self, dimension: str, d):
        if d is None or d.choice == "pending":
            return
        if d.choice == "stop":
            raise HumanStop(f"{d.by} stopped the run at the {dimension} line")
        if d.choice == "widen":
            line, cap = self.lines[dimension], d.modified["hard_cap"]
            # the warning line moves up with the cap, so the human is asked again before the new cap
            self.lines[dimension] = {"warning": min(cap, line["warning"] + cap - line["hard_cap"]), "hard_cap": cap}
            self.warned.pop(dimension, None)          # that answer is used; the next line asks anew
            self.events.append({"line": dimension, "event": "widened", "to": d.modified["hard_cap"], "by": d.by})

    def left(self, dimension: str) -> float:
        if dimension not in self.lines:
            return float("inf")
        return self.lines[dimension]["hard_cap"] - self.spent[dimension] - self.held[dimension]

    def snapshot(self) -> dict:
        return {d: {"spent": round(self.spent[d], 6), **self.lines[d]} for d in self.lines}


class Runtime:
    def __init__(self, spec: dict, cases: list, state_dir, human, replies=None, clock=time.time, name="system",
                 world=None, recorded=None):
        self.spec, self.package_cases, self.human, self.clock, self.name = spec, cases, human, clock, name
        self.world = Path(world) if world else None        # copied for every case
        self.recorded = recorded or {}                     # case id -> recorded replies, for offline runs
        self.models = {m["id"]: m for m in spec["models"]}
        self.budget = Budget(spec["budget"], human)
        self.replies = replies              # None: the model named in the package answers
        self.dir = Path(state_dir) / "runtime"
        self.runs = Path(state_dir) / "runs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runs.mkdir(parents=True, exist_ok=True)
        self.window_s = spec["claim_window_s"]
        self.rebuild = None                 # set by the build file: a fresh copy of this system for one case
        self.entry = None                   # set by the system: the agent at its door
        self.landed = None                  # set by the build file: whether a proposal's change is in memory

    # -- ids

    def _next(self, counter: str) -> int:
        path = self.dir / "counters.json"
        counters = json.loads(path.read_text()) if path.exists() else {}
        counters[counter] = counters.get(counter, 0) + 1
        path.write_text(json.dumps(counters))
        return counters[counter]

    def new_run_id(self, agent: str) -> str:
        return f"{agent}-{self._next('run'):04d}"

    def new_task_id(self) -> str:
        return f"{self.name}.t{self._next('task'):04d}"

    # -- append-only records Runtime keeps: receipts, tool calls, disagreements

    def log(self, kind: str, entry: dict):
        with (self.dir / f"{kind}.jsonl").open("a") as f:
            f.write(json.dumps({"at": self.clock(), **entry}, ensure_ascii=False, default=str) + "\n")

    def logged(self, kind: str) -> list:
        path = self.dir / f"{kind}.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    # -- errors: every failure is written down, and stays open until a change that fixes it is adopted

    def record_error(self, entry: dict) -> dict:
        error = {"id": f"e{self._next('error'):04d}", **entry}
        self.log("errors", error)
        return error

    def record_fix(self, error_id: str, entry: dict):
        """One try at fixing ERROR_ID, adopted or not."""
        self.log("fixes", {"error": error_id, **entry})

    def open_errors(self) -> list:
        """Errors no adopted fix has closed, nor a human: a closed issue, or the same error done with."""
        fixes = self.logged("fixes")
        done = {f["error"] for f in fixes if f.get("adopted") or f.get("closed")}
        done |= {f["error"] for f in fixes if f.get("same_as") in done}
        return [e for e in self.logged("errors") if e["id"] not in done]

    def waiting(self, error_id: str) -> str | None:
        """The pull request or issue a try at fixing ERROR_ID opened and no answer has settled yet."""
        fixes = [f for f in self.logged("fixes") if f["error"] == error_id]
        settled = {f.get("settles") for f in fixes}
        asked = [f.get("pull_request") or f.get("issue") for f in fixes if f.get("pull_request") or f.get("issue")]
        return next((url for url in reversed(asked) if url not in settled), None)

    # -- every external call carries a timeout; one that does not come back is a recovery case

    def call(self, fn, args: tuple = (), kwargs: dict | None = None, *, timeout_s: float, what: str):
        """FN(*ARGS, **KWARGS), or Timeout. Whatever FN raises is raised here."""
        box, kwargs = {}, kwargs or {}

        def work():
            try:
                box["value"] = fn(*args, **kwargs)
            except BaseException as exc:          # handed back to the caller's thread
                box["error"] = exc

        thread = threading.Thread(target=work, daemon=True, name=what)
        thread.start()
        thread.join(timeout_s)
        if thread.is_alive():
            raise Timeout(f"{what}: no answer within {timeout_s:g} s")
        if "error" in box:
            raise box["error"]
        return box["value"]

    @staticmethod
    def launch(argv: list, cwd, timeout_s: float, env: dict) -> tuple:
        """Run one command to its end: (stdout, what went wrong or None). It runs in a process
        group of its own; when it ends, or past its timeout, the group is killed, so nothing it
        started outlives it."""
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, start_new_session=True, env=env)
        try:
            out, err = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_group(proc.pid)
            proc.communicate()
            raise Timeout(f"{argv[0]}: no end within {timeout_s:g} s") from None
        _kill_group(proc.pid)
        problem = f"exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]}" if proc.returncode else None
        return out.decode(errors="replace"), problem

    def contained(self, argv: list, folder, timeout_s: float, env_names=()) -> tuple:
        """Contained execution, the contract an agent run is granted: it runs in FOLDER, a copy
        holding only its files; it sees PATH, the locale and a temporary folder, plus the
        environment variables in ENV_NAMES and nothing else (HOME is FOLDER unless HOME is named);
        and it runs in a process group of its own, killed whole when it ends or times out. The
        network is not closed here."""
        env = {k: os.environ[k] for k in (*BASE_ENV, *env_names) if k in os.environ}
        env.setdefault("HOME", str(folder))
        return self.launch(argv, folder, timeout_s, env)

    # -- inference

    def infer(self, binding, prompt: str, system: str | None = None, run=None) -> str:
        """One model call for the agent BINDING belongs to, under the model fixed at Create. The
        call is counted before it is sent. Its money is reserved up to what is left under the cap,
        and the command is told that bound; what it cost is settled after, failed or not."""
        where = f"{binding.agent}.infer"
        self.budget.charge("model_calls", 1, where, run)
        model = self.models[binding.model["id"]]
        if self.replies is not None:
            text = self._recorded(binding.agent, prompt)
            self.budget.charge("money_usd", 0.0, where, run)
            return text
        bound = max(self.budget.left("money_usd"), 0.0)
        held = self.budget.reserve("money_usd", bound, where) if bound != float("inf") else 0.0
        cost = 0.0
        try:
            text, cost = self._claude_cli(model, prompt, system, None if bound == float("inf") else bound)
        except ModelFailed as failed:
            cost = getattr(failed, "cost", 0.0)
            raise
        finally:
            self.budget.settle("money_usd", held, cost, where, run)
        return text

    def _recorded(self, agent: str, prompt: str) -> str:
        """The next recorded reply for AGENT. An entry {"when": words, "reply": ...} is used only
        for a prompt that contains those words; any other entry is used in order."""
        queue = self.replies.get(agent) or []
        for i, entry in enumerate(queue):
            conditional = isinstance(entry, dict) and "reply" in entry and "when" in entry
            if conditional and entry["when"] not in prompt:
                continue
            queue.pop(i)
            reply = entry["reply"] if conditional else entry
            return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        raise ModelFailed(f"{agent}: no recorded reply left for this call")

    def _claude_cli(self, model: dict, prompt: str, system: str | None, bound: float | None = None) -> tuple:
        argv = ["claude", "-p", prompt, "--model", model["model"], "--tools", "", "--setting-sources", "",
                "--output-format", "json"]
        if model.get("effort"):
            argv += ["--effort", model["effort"]]
        if system:
            argv += ["--system-prompt", system]
        if bound is not None:                          # the CLI checks it after a turn: one turn can pass it
            argv += ["--max-budget-usd", f"{bound:.4f}"]
        out, problem = self.launch(argv, tempfile.gettempdir(), model["timeout_s"], dict(os.environ))
        try:
            reply = json.loads(out)
        except ValueError:
            raise ModelFailed(f"model {model['id']}: {problem or 'the reply was not JSON'}") from None
        cost = float(reply.get("total_cost_usd") or 0.0) if isinstance(reply, dict) else 0.0
        if not isinstance(reply, dict) or reply.get("is_error") or not isinstance(reply.get("result"), str):
            failed = ModelFailed(f"model {model['id']}: {str(reply.get('result') if isinstance(reply, dict) else reply)[:300]}")
            failed.cost = cost                         # a failed call is paid for too
            raise failed
        return reply["result"], cost

    # -- claims: a status is a claim tied to evidence, and it expires with the evidence

    def _claims(self) -> dict:
        path = self.dir / "claims.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def beat(self, agent: str, run_id: str, stage: str, status: str = "active"):
        claims = self._claims()
        claims[agent] = {"status": status, "run": run_id, "stage": stage, "at": self.clock()}
        (self.dir / "claims.json").write_text(json.dumps(claims))

    def status(self, agent: str) -> dict:
        """What can be said about AGENT now. A claim older than the window says nothing about
        now: the agent counts as absent, not as idle."""
        claim = self._claims().get(agent)
        if claim is None:
            return {"status": "absent", "reason": "no claim on record"}
        age = self.clock() - claim["at"]
        if age > self.window_s:
            return {"status": "absent", "reason": f"last claim is {age:.0f} s old, over the {self.window_s:g} s window",
                    "last_claim": claim}
        return {**claim, "age_s": age}

    # -- probe records: Runtime keeps them; the fleet view is a query over them

    def persist(self, output):
        (self.runs / f"{output.run_id}.json").write_text(
            json.dumps(output.as_dict(), ensure_ascii=False, indent=1, default=str))

    def fleet(self) -> list:
        return [json.loads(p.read_text()) for p in sorted(self.runs.glob("*.json"))]

    # -- regression: Runtime selects the cases and runs them; the agent under test never does

    def cases(self) -> list:
        spec = self.spec["regression"]
        found = json.loads(json.dumps(self.package_cases))
        order = sorted(found, key=lambda c: hashlib.sha256(c["id"].encode()).hexdigest())
        chosen = {c["id"] for c in order[:spec["select"]]}
        self._finish_staged()
        added = [json.loads(p.read_text()) for p in sorted((self.dir / "cases").glob("*.json"))]
        return [c for c in found if c["id"] in chosen] + added

    def case_ids(self) -> set:
        """Every id taken in the regression set: the package's cases, selected or not, and the
        cases added since."""
        return {c["id"] for c in self.package_cases} | {p.stem for p in (self.dir / "cases").glob("*.json")}

    def add_case(self, case: dict):
        """A case that came with an adopted change joins the set for good. Nothing removes one, and
        nothing replaces one: an id already in the set is refused, unless the case is that same case."""
        (self.dir / "cases").mkdir(exist_ok=True)
        path = self.dir / "cases" / f"{case['id']}.json"
        same = next((c for c in self.package_cases if c["id"] == case["id"]), None)
        if same is None and path.exists():
            same = json.loads(path.read_text())
        if same is not None:
            if fingerprint_case(same) != fingerprint_case(case):
                raise PackageError(f"runtime: a case {case['id']!r} is already in the regression set; "
                                   "a case is never replaced")
            return
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(case, ensure_ascii=False, indent=1))
        os.replace(tmp, path)

    # A case that comes with a change is staged before the change is written and joins the set
    # only once the adoption is on record. A stop between the two leaves it staged: the next look
    # at the set finishes it if the adoption landed, and leaves it out if it did not.

    def stage_case(self, case: dict, proposal: str):
        staged = self.dir / "cases-staged"
        staged.mkdir(exist_ok=True)
        (staged / f"{case['id']}.json").write_text(json.dumps({"proposal": proposal, "case": case}, ensure_ascii=False))

    def unstage_case(self, case_id: str):
        (self.dir / "cases-staged" / f"{case_id}.json").unlink(missing_ok=True)

    def _finish_staged(self):
        staged = sorted((self.dir / "cases-staged").glob("*.json")) if (self.dir / "cases-staged").is_dir() else []
        if not staged:
            return
        adopted = {a.get("proposal") for a in self.logged("adoptions")}
        for path in staged:
            entry = json.loads(path.read_text())
            if entry["proposal"] in adopted or (self.landed is not None and self.landed(entry["proposal"])):
                self.add_case(entry["case"])
                path.unlink()

    def run_cases(self, cases: list, overrides: dict | None = None, live: bool = False, run=None) -> list:
        """Each case in a fresh copy of the system as it stands now, with OVERRIDES on top of its
        definitions. A case answers from its recorded replies; LIVE, the models the package names
        answer, and what the copy spent is charged to this system's budget (to RUN, if given).

        Running a case and checking it are two results. A case whose run raised did not run, and it
        has not passed, whatever it expects. A run that ended in anything but `accepted` passes only
        a case that names that status in `expect`: a case expecting a failure says which."""
        if self.rebuild is None:
            raise PackageError("runtime: this system was built without a way to rebuild it for a case")
        ids = [c["id"] for c in cases]
        if len(set(ids)) != len(ids):
            raise PackageError(f"runtime: a regression set has every id once; twice: {sorted({i for i in ids if ids.count(i) > 1})}")
        results = []
        for case in cases:
            replies = case.get("replies") or self.recorded.get(case["id"])
            if not live and replies is None:
                results.append({"id": case["id"], "passed": False, "status": "not run", "execution": "not run",
                                "detail": "", "failed": [], "artifact": None,
                                "problems": ["no recorded replies for this case; run it live, or hand them in"]})
                continue
            with tempfile.TemporaryDirectory(prefix="satec-case-") as tmp:
                world = case_world(Path(tmp), self.world, case)
                unit = self.rebuild(state_dir=Path(tmp) / "state", world=world, overrides=overrides,
                                    replies=None if live else json.loads(json.dumps(replies)),
                                    answers=json.loads(json.dumps(case.get("human") or {})))
                for record in self.logged("calibrations"):   # a judge measured here is not measured again there
                    unit.hurm.runtime.log("calibrations", record)
                try:
                    out, execution = unit.run(dict(case["payload"]), to=case.get("to")).as_dict(), "ok"
                except Exception as exc:              # a case that cannot run has failed
                    out, execution = {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}, "raised"
                if live:
                    spent = unit.hurm.runtime.budget.spent
                    for dimension in ("money_usd", "model_calls"):
                        self.budget.charge(dimension, spent.get(dimension, 0.0), f"case {case['id']}", run)
                expect = case.get("expect") or {}
                problems = mismatches(expect, out)
                if execution != "ok":
                    problems = [f"the case did not run: {out['detail']}"] + problems
                elif out.get("status") != "accepted" and "status" not in expect:
                    problems.append(f"status: the run ended {out.get('status')!r}; a case that expects a run "
                                    "not to be accepted names that status in `expect`")
                results.append({"id": case["id"], "passed": execution == "ok" and not problems, "problems": problems,
                                "execution": execution, "status": out.get("status"), "detail": out.get("detail", ""),
                                "failed": out.get("failed", []), "artifact": out.get("artifact")})
        return results

    def final_check(self, proposal, more: list = (), run=None) -> dict:
        """The report a human reads before authorizing a change: budget, versions, and the
        regression set rerun with the change in place, the cases the change brings (MORE) among
        them. An empty regression set shows nothing, and does not pass. A case that passed with
        this same change in the comparison and fails now has shown it does not give one answer: it
        is unstable. That is an error of its own, written down to be fixed, and it does not count
        against this change; the report names it. A case that fails both times counts."""
        cases = self.cases()
        cases += [c for c in more if c["id"] not in {k["id"] for k in cases}]
        if not cases:
            return {"proposal": proposal.id, "budget": self.budget.snapshot(), "regression": [], "unstable": [],
                    "passed": False, "problem": "the regression set is empty; a change checked against nothing is not checked"}
        results = self.run_cases(cases, {proposal.source: {proposal.name: proposal.text}}, live=self.replies is None, run=run)
        passed_with = set((proposal.evidence or {}).get("passed_with") or [])
        unstable = []
        for case, r in zip(cases, results):
            if not r["passed"] and r["execution"] == "ok" and case["id"] in passed_with:
                unstable.append(case["id"])
                self.record_error({"agent": case.get("to") or self.entry, "case": case, "status": "unstable",
                                   "detail": f"passed with {proposal.source}/{proposal.name} as proposed in "
                                             f"{proposal.id}, then failed with the same text",
                                   "failed": r["failed"] + [{"criterion": "expect", "observation": p} for p in r["problems"]],
                                   "artifact": r["artifact"], "payload": case["payload"]})
        return {"proposal": proposal.id, "budget": self.budget.snapshot(), "regression": results,
                "unstable": unstable, "passed": all(r["passed"] or r["id"] in unstable for r in results)}


def fingerprint_case(case: dict) -> str:
    return json.dumps({k: v for k, v in case.items() if k != "replies"}, sort_keys=True, default=str)


def case_world(tmp: Path, world: Path | None, case: dict) -> Path:
    """A copy of WORLD for one case, with the files the case itself gives laid over it. A case
    never runs on the world itself: what it writes stays in the copy."""
    copy = tmp / "world"
    if world is not None and world.is_dir():
        shutil.copytree(world, copy, symlinks=True)
    else:
        copy.mkdir(parents=True)
    for name, content in (case.get("world") or {}).items():
        path = copy / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
    return copy


def mismatches(expect, actual, path="") -> list:
    """Where ACTUAL does not hold what EXPECT asks for. EXPECT is read as a part: keys it does not
    name are not compared."""
    if isinstance(expect, dict):
        if not isinstance(actual, dict):
            return [f"{path or 'output'}: expected an object, got {actual!r}"]
        found = []
        for k, v in expect.items():
            where = f"{path}.{k}" if path else k
            if k not in actual:                  # a missing key is not a null: `k: null` asks for the key
                found.append(f"{where}: expected {v!r}, and the output has no {k!r}")
            else:
                found += mismatches(v, actual[k], where)
        return found
    return [] if expect == actual else [f"{path}: expected {expect!r}, got {actual!r}"]


SHAPE = {"models": [{"id": "str", "provider": "str", "model": "str", "version": "text", "family": "str",
                     "effort": "str", "timeout_s": "num"}],
         "budget": [{"dimension": "str", "warning": "num", "hard_cap": "num"}],
         "regression": {"select": "int"}, "claim_window_s": "num"}


def check(spec: dict) -> list:
    """What is wrong with runtime.yaml, as a list of sentences. Empty: nothing."""
    if not isinstance(spec, dict):
        return ["runtime.yaml: a mapping of models, budget, regression and claim_window_s"]
    errors = []
    if set(spec) != {"models", "budget", "regression", "claim_window_s"}:
        errors.append("runtime.yaml has exactly these keys: models, budget, regression, claim_window_s")
    for m in spec.get("models", []):
        for key in ("id", "provider", "model", "version", "family", "timeout_s"):
            if not m.get(key):
                errors.append(f"model {m.get('id')!r}: `{key}` is missing")
        if m.get("provider") not in PROVIDERS:
            errors.append(f"model {m.get('id')!r}: provider must be one of {', '.join(PROVIDERS)}")
    if not spec.get("models"):
        errors.append("runtime: no model")
    lines = {b.get("dimension"): b for b in spec.get("budget", [])}
    for dimension, b in lines.items():
        if dimension not in DIMENSIONS:
            errors.append(f"budget: {dimension!r} is not a dimension Runtime charges ({', '.join(DIMENSIONS)})")
        w, cap = b.get("warning"), b.get("hard_cap")
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (w, cap)) or not 0 <= w <= cap:
            errors.append(f"budget {dimension!r}: needs a warning line and a hard cap, warning <= hard_cap")
    for dimension in REQUIRED:
        if dimension not in lines:
            errors.append(f"budget: no line for {dimension!r}")
    reg = spec.get("regression") or {}
    if set(reg) != {"select"} or not isinstance(reg.get("select"), int) or isinstance(reg["select"], bool) or reg["select"] < 1:
        errors.append("runtime: regression is {select: N}, how many of the cases in cases.yaml run")
    if not isinstance(spec.get("claim_window_s"), (int, float)) or spec["claim_window_s"] <= 0:
        errors.append("runtime: claim_window_s must be a positive number of seconds")
    return errors


def build(spec: dict, cases: list, state_dir, human, replies=None, **more) -> Runtime:
    return Runtime(spec, cases, state_dir, human, replies, **more)
