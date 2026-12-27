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
warning line and a hard cap per dimension; only a human widens; hurm/budget.py), the claims an
agent's status rests on, the probe records, and the regression set, which it selects and runs itself.

A case runs live, on the models the package names, or on recorded replies. Recorded replies are
not part of a package: whoever runs the cases offline hands them in, by case id.
"""
from __future__ import annotations

import contextlib
import contextvars
import fcntl
import hashlib
import json
import math
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from hurm import gate, sandbox
from hurm.budget import Budget, Frame
from records import LOCK, ModelFailed, NoService, PackageError, Timeout, case_id_problem, write_atomic

DIMENSIONS = ("money_usd", "model_calls", "attempts", "tool_calls", "delegations", "handoffs")
REQUIRED = ("money_usd", "model_calls", "attempts")
PROVIDERS = ("claude-cli",)
MAX_INPUT_BYTES = 1024 * 1024
# The client that answers for a model is signed in as the person who runs this. Left to itself it
# also loads what that account is connected to (mail, documents, any tool server set up on the
# machine) and shows those tools to the model, whatever `--tools` says. None of them is on a
# package's whitelist: the client is told to load none, to allow none, and not to connect.
NO_OUTSIDE_TOOLS = ("--strict-mcp-config", "--disallowedTools", "mcp__*")
NO_CONNECTORS = {"ENABLE_CLAUDEAI_MCP_SERVERS": "false"}


UNHELD = []                                   # whether this process has said that nothing holds its commands


_HOLDING = threading.RLock()     # `holding_cases`: who holds the cases of which state folder, in this program
_HELD: dict = {}


def _alone():
    """A child of this program is another program: it holds nothing, whichever thread held what."""
    global _HOLDING
    _HOLDING = threading.RLock()
    _HELD.clear()


os.register_at_fork(after_in_child=_alone)


def unasked(results: list) -> list:
    """The cases among RESULTS that failed before the system was asked anything: not laid out, or
    not built. They are failed cases, and they are evidence of nothing: not that a change fixed
    them, not that a tool was needed, not that a case is unstable."""
    return sorted(r["id"] for r in results if r.get("began") is False)


class Runtime:
    def __init__(self, spec: dict, cases: list, state_dir, human, replies=None, clock=time.time, name="system",
                 world=None, recorded=None):
        self.spec, self.package_cases, self.human, self.clock, self.name = spec, cases, human, clock, name
        self.world = Path(world) if world else None        # copied for every case
        self.recorded = recorded or {}                     # case id -> recorded replies, for offline runs
        self.models = {m["id"]: m for m in spec["models"]}
        self.replies = replies              # None: the model named in the package answers
        if self.world and self.world.resolve() == sandbox.state_root(Path(state_dir)).resolve():
            raise PackageError(f"{name}: the state directory and the world are one folder ({state_dir}); the state "
                               "is what no task may read or change, so it is kept somewhere else")
        self.dir = Path(state_dir) / "runtime"
        self.runs = Path(state_dir) / "runs"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.runs.mkdir(parents=True, exist_ok=True)
        self.budget = Budget(spec["budget"], human, name, self.log)
        self.unpriced = 0                   # calls to a model that ended without telling what they cost
        self.window_s = spec["claim_window_s"]
        self.rebuild = None                 # set by the build file: a fresh copy of this system for one case
        self.package_dirs = ()              # set by the build file: the folders the packages of the whole tree
                                            # of systems this one is part of were read from
        self.places = None                  # set for a copy built to run one case: where those lie in its world
        self.states = ()                    # and the state of the system it is a copy of, which it may not read
        self.entry = None                   # set by the system: the agent at its door

    # -- ids

    def _next(self, counter: str) -> int:
        path = self.dir / "counters.json"
        with LOCK:
            counters = json.loads(path.read_text()) if path.exists() else {}
            counters[counter] = counters.get(counter, 0) + 1
            write_atomic(path, json.dumps(counters))
            return counters[counter]

    def new_run_id(self, agent: str) -> str:
        run_id = f"{agent}-{self._next('run'):04d}"
        try:
            files = self._input_files()
            inputs = self.dir / "inputs"
            inputs.mkdir(exist_ok=True)
            write_atomic(inputs / f"{run_id}.json", json.dumps(files, ensure_ascii=False))
        except (OSError, UnicodeError, PackageError):
            pass                                    # the run can go on; no retry can claim to have its input
        return run_id

    def run_input(self, run_id) -> dict | None:
        """The files seen at the start of this run. None means no usable snapshot was kept."""
        if case_id_problem(run_id):
            return None
        try:
            files = json.loads((self.dir / "inputs" / f"{run_id}.json").read_text())
        except (OSError, ValueError):
            return None
        return files if isinstance(files, dict) and all(isinstance(v, str) for v in files.values()) else None

    def new_task_id(self) -> str:
        return f"{self.name}.t{self._next('task'):04d}"

    # -- append-only records Runtime keeps: receipts, tool calls, disagreements

    def log(self, kind: str, entry: dict):
        with LOCK, (self.dir / f"{kind}.jsonl").open("a") as f:
            f.write(json.dumps({"at": self.clock(), **entry}, ensure_ascii=False, default=str) + "\n")

    def logged(self, kind: str) -> list:
        """Every entry written down. A last line cut off by a crash is not an entry and is left out."""
        path = self.dir / f"{kind}.jsonl"
        lines = path.read_text().split("\n") if path.exists() else []
        entries = [json.loads(line) for line in lines[:-1] if line]
        if lines and lines[-1]:                  # no newline after it: the write did not finish
            try:
                entries.append(json.loads(lines[-1]))
            except ValueError:
                pass
        return entries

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
        """The pull request, issue or question a try at fixing ERROR_ID opened and no answer has
        settled yet."""
        fixes = [f for f in self.logged("fixes") if f["error"] == error_id]
        settled = {f.get("settles") for f in fixes}
        asked = [f.get("pull_request") or f.get("issue") or f.get("question") for f in fixes
                 if f.get("pull_request") or f.get("issue") or f.get("question")]
        return next((url for url in reversed(asked) if url not in settled), None)

    # -- every external call carries a timeout; one that does not come back is a recovery case

    def call(self, fn, args: tuple = (), kwargs: dict | None = None, *, timeout_s: float, what: str):
        """FN(*ARGS, **KWARGS), or Timeout. Whatever FN raises is raised here. A Timeout ends the
        wait, not the work: FN may still be running, and may still change what it was changing.
        That is written down (`unfinished`), and a write that timed out is read back before it is
        made again (Interface keeps it owed)."""
        box, kwargs, guard = {}, kwargs or {}, threading.Lock()

        def work():
            try:
                box["value"] = fn(*args, **kwargs)
            except BaseException as exc:          # handed back to the caller's thread
                box["error"] = exc
            finally:
                with guard:
                    box["ended"] = True
                if box.get("left"):               # nobody waits for it any more: it is written down, not lost
                    self.log("late", {"what": what, "ended": type(box["error"]).__name__ if "error" in box else "ok"})

        # the work spends for whoever the caller is spending for: it runs in a copy of the caller's context
        thread = threading.Thread(target=contextvars.copy_context().run, args=(work,), daemon=True, name=what)
        thread.start()
        thread.join(timeout_s)
        with guard:
            box["left"] = not box.get("ended")
        if box["left"]:
            try:
                self.log("unfinished", {"what": what, "timeout_s": timeout_s})
            finally:                              # whether or not that could be written, this is what happened
                raise Timeout(f"{what}: no answer within {timeout_s:g} s; it may still be running, "
                              "and what it changes is not known until it is read back")
        if "error" in box:
            raise box["error"]
        return box["value"]

    def sealed(self, shown=None) -> tuple:
        """What no command this system starts may read: its state, with its caller's above it, the
        package of every system in its tree, and the places credentials are kept. SHOWN is a folder
        the command is shown in place of the world (a task's copy): a package that lies inside the
        world lies inside that too, and is as hidden there."""
        hidden = [sandbox.state_root(self.dir.parent), *self.states, *self.package_dirs, *sandbox.credentials()]
        if shown is not None:
            hidden += [Path(shown) / place for place in self.package_places()]
        return tuple(hidden)

    def held(self, what: str) -> str:
        """The mechanism that holds the command about to be started for WHAT. With none, the run
        goes on, and its own record says that this command was held by nothing."""
        how = sandbox.backend()
        sandbox.gate()                               # a gate nothing would hold the command to starts nothing
        if how == "none":
            self.log("unheld", {"what": what, "why": "no mechanism in force on this machine (SATEC_SANDBOX)"})
            if not UNHELD:                           # said once to whoever started the run, and written every time
                UNHELD.append(what)
                print("satec: no sandbox mechanism is in force (SATEC_SANDBOX): commands run with your rights",
                      file=sys.stderr)
        return how

    def package_places(self) -> list:
        """Where the packages lie inside the world, for those that do: paths from the world's top."""
        if self.places is not None:                  # a copy's world is a copy of the world: the same places
            return list(self.places)
        if not self.world:
            return []
        real = Path(os.path.realpath(self.world))
        dirs = [Path(os.path.realpath(p)) for p in self.package_dirs]
        return [p.relative_to(real) for p in dirs if p == real or real in p.parents]

    @staticmethod
    def launch(argv: list, cwd, timeout_s: float, env: dict, limits=None, stdin: str | None = None) -> tuple:
        """Run one command to its end: (stdout, what went wrong or None). Past its timeout it is
        killed with every process it started. LIMITS is what the operating system holds it to
        (hurm/sandbox.py); None is for the system's own commands, which nothing in a package names.
        STDIN is text handed to it; without it the command reads nothing."""
        with gate.way(sandbox.way_out(limits)) as (through, handed):
            proc = subprocess.Popen(sandbox.wrap(argv, limits, through), cwd=cwd,
                                    stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, start_new_session=True, env=env, pass_fds=handed)
            try:
                out, err = proc.communicate(timeout=timeout_s) if stdin is None else \
                    proc.communicate(stdin.encode(), timeout=timeout_s)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:            # it ended on its own just now: the timeout stands all the same
                    pass
                proc.communicate()
                raise Timeout(f"{argv[0]}: no end within {timeout_s:g} s") from None
        problem = f"exit {proc.returncode}: {err.decode(errors='replace').strip()[:300]}" if proc.returncode else None
        return out.decode(errors="replace"), problem

    # -- inference

    def infer(self, binding, prompt: str, system: str | None = None) -> str:
        """One model call for the agent BINDING belongs to, under the model fixed at Create."""
        where = f"{binding.agent}.infer"
        if self.replies is None:                      # a call that costs: not made with nothing left to pay for it
            self.budget.covered("money_usd", where)
        self.budget.charge("model_calls", 1, where)
        model = self.models[binding.model["id"]]
        if self.replies is not None:
            text, cost = self._recorded(binding.agent, prompt), 0.0
        else:
            try:
                text, cost = self._claude_cli(model, prompt, system)
            except ModelFailed as failed:             # what a call cost before it failed is spent
                self.budget.charge("money_usd", getattr(failed, "cost", 0.0), where)
                raise
        self.budget.charge("money_usd", cost, where)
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

    def _claude_cli(self, model: dict, prompt: str, system: str | None) -> tuple:
        argv = ["claude", "-p", prompt, "--model", model["model"], "--tools", "", "--setting-sources", "",
                *NO_OUTSIDE_TOOLS, "--output-format", "json"]
        if model.get("effort"):
            argv += ["--effort", model["effort"]]
        if system:
            argv += ["--system-prompt", system]
        with tempfile.TemporaryDirectory(prefix="satec-model-") as scratch:      # the client's own folder: it has no tool,
            limits = sandbox.Limits(write=(scratch,), network=True,                        # and it is held all the same
                                    hide=(*self.sealed(), *([self.world] if self.world else [])))
            self.held(f"model {model['id']}")
            try:
                out, problem = self.launch(argv, scratch, model["timeout_s"], {**os.environ, "TMPDIR": scratch, **NO_CONNECTORS}, limits)
            except Timeout as late:
                self.priced(None)
                raise NoService(f"model {model['id']}: {late}") from None
        try:
            reply = json.loads(out)
            cost = self.priced(reply.get("total_cost_usd"))
        except (ValueError, AttributeError, TypeError):   # a call that timed out or printed no JSON: its price is not known
            self.priced(None)
            raise NoService(f"model {model['id']}: {problem or 'the reply was not JSON'}") from None
        if problem or reply.get("is_error") or not isinstance(reply.get("result"), str):
            failed = NoService(f"model {model['id']}: {problem or str(reply.get('result'))[:300]}")
            failed.cost = cost
            raise failed
        return reply["result"], cost

    def priced(self, price) -> float:
        """What a call cost, as its client says it. Anything but a number from nothing up is no price: the call is counted as one
        whose price nobody knows (`unpriced`), and as nothing on the budget."""
        if isinstance(price, (int, float)) and not isinstance(price, bool) and 0 <= price < math.inf:
            return float(price)
        self.unpriced += 1
        return 0.0

    # -- claims: a status is a claim tied to evidence, and it expires with the evidence

    def _claims(self) -> dict:
        path = self.dir / "claims.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def beat(self, agent: str, run_id: str, stage: str, status: str = "active"):
        claims = self._claims()
        claims[agent] = {"status": status, "run": run_id, "stage": stage, "at": self.clock()}
        write_atomic(self.dir / "claims.json", json.dumps(claims))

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

    def not_delivered(self, run_id: str, status: str, why: str):
        """The Output of RUN_ID as it is kept here said accepted; the change was not delivered."""
        path = self.runs / f"{run_id}.json"
        if path.exists():
            kept = json.loads(path.read_text())
            if kept.get("status") == "accepted":
                kept.update(status=status, detail=why,
                            failed=list(kept.get("failed") or []) + [{"criterion": "delivered", "observation": {"problem": why}}])
                write_atomic(path, json.dumps(kept, ensure_ascii=False, indent=1, default=str))

    def persist(self, output):
        write_atomic(self.runs / f"{output.run_id}.json", 
            json.dumps(output.as_dict(), ensure_ascii=False, indent=1, default=str))

    def handed_over(self, task_id: str) -> list:
        """The handoffs of TASK_ID that were made, in order: the call is written down, and so is the
        sender's Output that says the task is not its own any more."""
        def made(run_id):
            path = self.runs / f"{run_id}.json"
            return path.exists() and json.loads(path.read_text())["status"] == "handed_off"
        return [h for h in self.logged("handoffs") if h["task_id"] == task_id and made(h["sender_run"])]

    def fleet(self) -> list:
        return [json.loads(p.read_text()) for p in sorted(self.runs.glob("*.json"))]

    # -- regression: Runtime selects the cases and runs them; the agent under test never does

    def _base(self):
        """What a case's world is a copy of: the world as the task at work sees it."""
        from hurm.candidate import world_of           # here: candidate reads tooluse, which is built after this
        return world_of(self.world) if self.world else None

    def _input_files(self) -> dict:
        """The part of the world's input that can be carried as a case's text files."""
        base = self._base()
        if base is None:
            return {}
        root = base.resolve(strict=True)
        hidden = {p.resolve() for p in self.sealed(base)}
        state = sandbox.state_root(self.dir.parent).resolve()
        if root in hidden or any(p != state and p in root.parents for p in hidden):
            raise PackageError("case input is in a protected directory")
        hidden = {p for p in hidden if root in p.parents}
        files, remaining = {}, MAX_INPUT_BYTES

        def unreadable(error):
            raise error

        for folder, dirs, names in os.walk(root, onerror=unreadable):
            here = Path(folder)
            dirs[:] = [d for d in dirs if here / d not in hidden]
            if any((here / d).is_symlink() for d in dirs):
                raise PackageError("case input cannot carry a linked directory")
            for name in names:
                path = here / name
                if path in hidden:
                    continue
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o111:
                    raise PackageError("case input requires regular, non-executable text files")
                if info.st_size > remaining:
                    raise PackageError("case input exceeds the snapshot limit")
                with path.open("rb") as f:
                    content = f.read(remaining + 1)
                remaining -= len(content)
                if remaining < 0:
                    raise PackageError("case input exceeds the snapshot limit")
                files[path.relative_to(root).as_posix()] = content.decode("utf-8")
        return files

    def cases(self) -> list:
        spec = self.spec["regression"]
        found = json.loads(json.dumps(self.package_cases))
        order = sorted(found, key=lambda c: hashlib.sha256(c["id"].encode()).hexdigest())
        chosen = {c["id"] for c in order[:spec["select"]]}
        added = [json.loads(p.read_text()) for p in sorted((self.dir / "cases").glob("*.json"))]
        return [c for c in found if c["id"] in chosen] + [c for c in added if c["id"] not in chosen]    # one that has since
                                                                                                         # reached the package: once

    def case_ids(self) -> set:
        """The id of every case there is: all the package gives, selected for a run or not, and
        every one added since."""
        return {c["id"] for c in self.package_cases} | {p.stem for p in (self.dir / "cases").glob("*.json")}

    def known_case(self, case_id) -> dict | None:
        """The case of that id, as the package gives it or as it was added since, selected for a
        run or not. None: there is no case of that id."""
        added = self.dir / "cases" / f"{case_id}.json"
        if isinstance(case_id, str) and not case_id_problem(case_id) and added.is_file():
            return json.loads(added.read_text())
        return next((json.loads(json.dumps(c)) for c in self.package_cases if c["id"] == case_id), None)

    def case_problem(self, case) -> str | None:
        """Why CASE cannot join the regression set. None: it can. Asked before anything is run
        with it and before any definition is written."""
        if not isinstance(case, dict):
            return "a case is an object"
        if case_id_problem(case.get("id")):
            return case_id_problem(case.get("id"))
        if case["id"] in self.case_ids():
            return f"the case {case['id']!r} is already in the regression set; a new case has an id of its own"
        return None

    def add_case(self, case: dict):
        """A case that came with an adopted change joins the set for good. Nothing removes one, and
        nothing takes the place of one: an id already in the set is refused."""
        with self.holding_cases():                   # not while an adoption is looking at the set
            if self.case_problem(case):
                raise PackageError(f"runtime: {self.case_problem(case)}")
            (self.dir / "cases").mkdir(exist_ok=True)
            write_atomic(self.dir / "cases" / f"{case['id']}.json", json.dumps(case, ensure_ascii=False, indent=1))

    @contextlib.contextmanager
    def holding_cases(self):
        """While this is held, no case joins the set of this system: `add_case` waits. An adoption
        of a whole package holds it from its last look at the cases until the package is written."""
        with _HOLDING:                               # one thread of this program at a time; the one that holds it may
            key = str(self.dir.resolve())            # ask again (an adoption that adds a case), and is not made to wait
            if _HELD.get(key):                       # for itself
                yield
                return
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / ".cases.lock", "w") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                _HELD[key] = True
                try:
                    yield
                finally:
                    _HELD.pop(key, None)
                    fcntl.flock(held, fcntl.LOCK_UN)

    def run_cases(self, cases: list, overrides: dict | None = None, live: bool = False, package_dir=None,
                  emptied=()) -> list:
        """Each case in a fresh copy of the system as it stands now, with OVERRIDES on top of its
        definitions. A case answers from its recorded replies; LIVE, the models the package names
        answer, and what the copy spent is charged to this system's budget. PACKAGE_DIR: the copy
        is built from that folder instead, a candidate tree, with an empty state and nothing on
        top: what the tree holds is what runs. EMPTIED names tools whose calls are answered
        with nothing, as calls that went well, and without the tool being run: a case that passes
        so too does not pass by what those tools say."""
        if self.rebuild is None:
            raise PackageError("runtime: this system was built without a way to rebuild it for a case")
        results = []
        for case in cases:
            replies = case.get("replies") or self.recorded.get(case["id"])
            if not live and replies is None:
                results.append({"id": case["id"], "passed": False, "status": "not run", "detail": "", "failed": [],
                                "problems": ["no recorded replies for this case; run it live, or hand them in"]})
                continue
            with tempfile.TemporaryDirectory(prefix="satec-case-") as tmp:
                unit, began = None, False
                try:                                  # a case that cannot be laid out or built has failed too: said apart
                    base = None if has_original_input(case) else self._base()
                    world = case_world(Path(tmp), base, case, leave=sandbox.state_root(self.dir.parent))
                    unit = self.rebuild(state_dir=Path(tmp) / "state", world=world, overrides=overrides,
                                        replies=None if live else json.loads(json.dumps(replies)),
                                        answers=json.loads(json.dumps(case.get("human") or {})),
                                        **({"package_dir": package_dir} if package_dir is not None else {}))
                    for name in emptied:
                        if name in unit.hurm.tooluse.tools:
                            unit.hurm.tooluse.tools[name].function = lambda ctx, **args: {"exit": 0, "stdout": "", "truncated": False}
                    for record in self.logged("calibrations"):   # a judge measured here is not measured again there
                        unit.hurm.runtime.log("calibrations", record)
                    with Frame(self.budget, {}, f"case {case['id']}", carried=live):   # live: spent here, as it is spent
                        began = True
                        out = unit.run(dict(case["payload"]), to=case.get("to")).as_dict()
                except Exception as exc:              # a case that cannot run has failed
                    out = {"status": "error" if began else "not run", "detail": f"{type(exc).__name__}: {exc}"}
                finally:                              # also of a case somebody broke off
                    self.unpriced += unpriced(unit) if unit is not None else 0
                called = sorted({c["name"] for c in unit.hurm.runtime.logged("tool-calls")   # a command that failed
                                 if c["outcome"] == "ok" and not c.get("exit")}) if unit is not None else []   # was called, and not well
                if live:
                    self.budget.check(f"case {case['id']}")
                expect = case.get("expect") or {}
                problems = mismatches(expect, out) if "status" in expect else ["expect names no status"]
                if not began:                         # whatever it expects: it was not asked
                    problems = [f"the case could not be set up: {out['detail']}"]
                results.append({"id": case["id"], "passed": not problems, "problems": problems,
                                "status": out.get("status"), "detail": out.get("detail", ""),
                                "failed": out.get("failed", []), "artifact": out.get("artifact"),
                                "error_class": (out.get("probe") or {}).get("error_class"),
                                "called": called, "began": began})   # False: it failed before the system was asked
        return results

    def final_check(self, proposal, must_fix: list | None = None, package_dir=None) -> dict:
        """The report a human reads before authorizing a change: budget, versions, and the
        regression set rerun with the change in place. MUST_FIX are the cases the change is for,
        the one the proposal brings and the one the error came from: they are run here too,
        though they join the set only once the change is adopted, and the report names them.

        A case that passed with this same change in the comparison and fails now has shown it does
        not give one answer: it is unstable. That is an error of its own, written down to be
        fixed, and it does not count against this change; the report names it. A case that fails
        both times counts. So does a case the change must fix: it is what the change is for, and
        failing it here is failing.

        A case the change must fix whose id is held by another task is not run in its place: the
        report fails, and names it under `clashes`."""
        cases, must, clashes = self.cases(), [], []
        for case in must_fix or []:
            held = self.known_case(case["id"])
            if held is not None and not same_task(held, case):
                clashes.append(case["id"])
                continue
            if case["id"] not in {c["id"] for c in cases}:
                cases.append(case)
            must.append(case["id"])
        results = (self.run_cases(cases, live=self.replies is None, package_dir=package_dir) if package_dir is not None
                   else self.run_cases(cases, {proposal.source: {proposal.name: proposal.text}}, live=self.replies is None))
        passed_with = set((proposal.evidence or {}).get("passed_with") or [])
        unstable = []
        for case, r in zip(cases, results):
            if not r["passed"] and r["status"] != "not run" and case["id"] in passed_with and case["id"] not in must:
                unstable.append(case["id"])
                self.record_error({"agent": case.get("to") or self.entry, "case": case, "status": "unstable",
                                   "detail": f"passed with {proposal.source}/{proposal.name} as proposed in "
                                             f"{proposal.id}, then failed with the same text",
                                   "failed": r["failed"] + [{"criterion": "expect", "observation": p} for p in r["problems"]],
                                   "artifact": r["artifact"], "payload": case["payload"]})
        return {"proposal": proposal.id, "budget": self.budget.snapshot(), "regression": results,
                "unstable": unstable, "must_fix": {i: next(r["passed"] for r in results if r["id"] == i) for i in must},
                "clashes": clashes,
                "passed": bool(results) and not clashes and all(r["passed"] or r["id"] in unstable for r in results)}


def unpriced(system) -> int:
    """The calls of SYSTEM, and of every system under it, whose price nobody knows."""
    return system.hurm.runtime.unpriced + sum(map(unpriced, system.children.values()))


def has_original_input(case: dict) -> bool:
    return case.get("input") == "saved"


def same_task(one: dict, other: dict) -> bool:
    """Whether two cases ask the same: the same task, to the same agent, on the same files, with
    the same expected. Recorded replies are not the task."""
    return all(json.dumps(one.get(k), sort_keys=True, default=str) == json.dumps(other.get(k), sort_keys=True, default=str)
               for k in ("payload", "to", "world", "input", "human", "expect"))


def case_world(tmp: Path, world: Path | None, case: dict, leave=None) -> Path:
    """A copy of WORLD for one case, with the files the case itself gives laid over it. A case
    never runs on the world itself: what it writes stays in the copy. LEAVE is a folder that is
    not copied where it lies inside the world: the state of the system the case is run for."""
    copy = tmp / "world"
    if world is not None and world.is_dir():
        out = Path(leave).resolve() if leave else None
        shutil.copytree(world, copy, symlinks=True,
                        ignore=lambda folder, names: [n for n in names if (Path(folder) / n).resolve() == out])
    else:
        copy.mkdir(parents=True)
    home = copy.resolve()
    for name, content in (case.get("world") or {}).items():
        parts = Path(name).parts if isinstance(name, str) else ()
        path = copy.joinpath(*parts)
        if not parts or Path(name).is_absolute() or ".." in parts or home not in path.parent.resolve().parents \
                and path.parent.resolve() != home:
            raise PackageError(f"case {case.get('id')}: the file {name!r} it gives is not a path inside its world")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():                        # a link the world holds is replaced, never written through
            path.unlink()
        path.write_text(content if isinstance(content, str) else json.dumps(content))
    return copy


def mismatches(expect, actual, path="") -> list:
    """Where ACTUAL does not hold what EXPECT asks for. EXPECT is read as a part: keys it does not
    name are not compared. A list can be checked for parts it must hold or must exclude."""
    if isinstance(expect, dict):
        if (isinstance(actual, list) and expect.keys() and expect.keys() <= {"has", "has_no"}
                and all(isinstance(parts, list) for parts in expect.values())):
            problems = []
            for part in expect.get("has", []):
                if not any(not mismatches(part, item) for item in actual):
                    problems.append(f"{path or 'output'}: expected an item holding {part!r}, got {actual!r}")
            for part in expect.get("has_no", []):
                for item in actual:
                    if not mismatches(part, item):
                        problems.append(f"{path or 'output'}: expected no item holding {part!r}, got {item!r}")
                        break
            return problems
        if not isinstance(actual, dict):
            return [f"{path or 'output'}: expected an object, got {actual!r}"]
        return [m for k, v in expect.items() for m in mismatches(v, actual.get(k), f"{path}.{k}" if path else k)]
    return [] if expect == actual else [f"{path}: expected {expect!r}, got {actual!r}"]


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
    if set(reg) != {"select"} or not isinstance(reg.get("select"), int) or reg["select"] < 1:
        errors.append("runtime: regression is {select: N}, how many of the cases in cases.yaml run")
    if not isinstance(spec.get("claim_window_s"), (int, float)) or spec["claim_window_s"] <= 0:
        errors.append("runtime: claim_window_s must be a positive number of seconds")
    return errors


def build(spec: dict, cases: list, state_dir, human, replies=None, **more) -> Runtime:
    return Runtime(spec, cases, state_dir, human, replies, **more)
