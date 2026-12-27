"""One system: agents on one HURM base, with one of them at the door.

Whatever its inside, a system is used one way: hand it a payload, get an Output back. That is
also how one system uses another, which is all recursion is here.
"""
from __future__ import annotations

import itertools
from dataclasses import replace
from types import SimpleNamespace

from hurm import candidate
from hurm.runtime import mismatches
from records import Assignment, Output, PackageError, fingerprint
from sate import improve, recreate

HANDED_OVER = "handoff"                              # the key of a payload that says who had the task before, and what they said
OUTSIDE = "outside"                                  # the criterion of an error nothing inside saw: someone outside said so
NOTHING_EXPECTED = ("said wrong with nothing expected of the answer: there is no task a built tool could be shown to fix, "
                    "so no builder was asked")


class System:
    def __init__(self, name: str, package: dict, hurm, agents: dict, contact, children: dict):
        self.name, self.package, self.hurm = name, package, hurm
        self.agents, self.contact, self.children = agents, contact, children
        self.entry = package["entry"]
        hurm.runtime.entry = self.entry

    def run(self, payload: dict, task_id: str | None = None, budget: dict | None = None,
            sender: str = "human", to: str | None = None, conversation: str | None = None) -> Output:
        """One task from outside. BUDGET is what the caller allows it; it can lower this system's
        own caps and never raise them. If anything in the system can write, the task works on a
        copy of the world, and the world gets what changed only when the Output is accepted.

        The task starts at TO, or at the agent that has CONVERSATION (a plain word that names several
        tasks as one exchange), or at the entry agent."""
        if (to or self.entry) not in self.agents:
            raise PackageError(f"{self.name}: no agent {to!r}")
        runtime, kept = self.hurm.runtime, None
        if conversation is not None:
            kept = recreate.owner(self.hurm, conversation, task_id, self.agents, to)
        begins = to or (kept or {}).get("agent") or self.entry
        assignment = Assignment(task_id or runtime.new_task_id(), begins, sender, payload, budget=budget or {})
        runtime.log("tasks", {"task_id": assignment.task_id, "to": assignment.to, "sender": sender, "payload": payload})
        # The task's own ledger; what it spends is its caller's too. A task that goes on has the hops it made on it:
        with runtime.budget.reset(budget, {"handoffs": (kept or {}).get("hops", 0)}):       # their cap is the task's
            held = candidate.for_task(self, assignment.task_id)
            if held is None:                          # nothing here writes, or the caller's copy is this one's too
                return self._pass_on(assignment, conversation, kept)
            with held:
                held.go_on_from((kept or {}).get("run"))
                output = self._pass_on(assignment, conversation, kept)
                if held.settle(output):               # accepted on the way, and not delivered: the record of every
                    stuck = improve.not_delivered(held.accepted, output)      # such run of the task says so too
                    if stuck:
                        output.detail += f"; the run's record still says accepted and could not be put right in: {', '.join(stuck)}"
                        runtime.persist(output)
                return output

    def _pass_on(self, assignment: Assignment, conversation: str | None, kept: dict | None) -> Output:
        """Run the task at the agent it is addressed to, and at each agent it is handed to after that,
        until one ends it: that Output is the task's. All of it is one task: one budget, one copy of
        the world. Whoever takes over gets the task as it was given, with HANDED_OVER added: who had
        it and what they said. So no agent can rewrite the task it passes on."""
        task, memory, handed = assignment.payload, self.hurm.memory, (kept or {}).get("handoff")
        hops, by = (kept or {}).get("hops", 0), (kept or {}).get("run")
        if handed:                                    # cut off under way: it goes on from the last handoff
            assignment = replace(assignment, sender=handed["from"], payload={**task, HANDED_OVER: handed}, had=kept["had"])
        while True:
            if conversation is not None:
                memory.set_owner(conversation, {"agent": assignment.to, "task_id": assignment.task_id, "handoff": handed,
                                                "had": assignment.had, "hops": hops, "run": by,
                                                "past": len(self.hurm.runtime.handed_over(assignment.task_id))})
            output = self.agents[assignment.to].run(assignment)
            if output.handoff is None:
                if conversation is not None:          # the task is over; who has the conversation stays
                    memory.set_owner(conversation, {"agent": output.agent})
                return output
            handed, hops, by = {"from": output.agent, "said": output.handoff.said}, hops + 1, output.run_id
            assignment = replace(assignment, to=output.handoff.to, sender=output.agent, had=[*assignment.had, output.agent],
                                 payload={**task, HANDED_OVER: handed})

    def received(self, task_id: str) -> bool:
        return any(r["task_id"] == task_id for r in self.hurm.runtime.logged("receipts"))

    def wrong(self, run_id: str, why: str, expect: dict | None = None, by: str = "human") -> dict:
        """Someone outside says an answer this system accepted is wrong: WHY, and, if they can say
        it, what the output should have held (EXPECT, read as a case's `expect` is). Nothing
        inside saw a failure, so nothing was written down; this writes the error down, at the
        agent that answered and for the task it was given. With EXPECT the task comes with it as a
        case, which a change is then held to like the case of any error; it joins the regression
        set with the change that passes it. No agent can call this: it is the word of BY, a person
        or a judge the system does not carry. The same run said wrong again is the same error.

        What is expected is kept in the case and nowhere else. The error says which parts of the
        output did not hold, not what they should have been, because what an error says failed is
        handed to whoever fixes it, a builder among them, and a builder is shown no case. WHY is
        handed on as written."""
        runtime = self.hurm.runtime
        if not isinstance(why, str) or not why.strip():
            raise PackageError(f"{self.name}: say what was wrong with {run_id}")
        if expect is not None and not isinstance(expect, dict):
            raise PackageError(f"{self.name}: what is expected of {run_id} is an object, as the `expect` of a case is")
        said = next((e for e in runtime.logged("errors") if e.get("run") == run_id and from_outside(e)), None)
        if said is not None:
            if expect is not None and {"status": "accepted", **expect} != (said.get("case") or {}).get("expect"):
                raise PackageError(f"{self.name}: {run_id} was said wrong already ({said['id']}); "
                                   "what is expected of it stays as it was given then")
            return {k: v for k, v in said.items() if k != "at"}
        run = next((r for r in runtime.fleet() if r.get("run_id") == run_id), None)
        if run is None:
            raise PackageError(f"{self.name}: no run {run_id!r} is on record here")
        if run["status"] != "accepted":
            raise PackageError(f"{self.name}: {run_id} was {run['status']}; only an accepted answer is said wrong")
        agent = self.agents.get(run["agent"])
        if agent is None:
            raise PackageError(f"{self.name}: {run_id} is a run of {run['agent']!r}, which is no agent of this system")
        if agent.role.name == "evolver":             # what came of a proposal is written down as the try at a fix
            raise PackageError(f"{self.name}: {run_id} is an Evolver's run, not an answer to a task")
        task = next((t for t in runtime.logged("tasks") if t["task_id"] == run["task_id"]), None)
        if task is None:                             # an agent asked by another, or a state from before tasks were kept
            raise PackageError(f"{self.name}: the task of {run_id} is not on record here, so it cannot be asked again")
        first = next((h["sender_run"] for h in runtime.logged("handoffs") if h["task_id"] == run["task_id"]), run_id)
        observation = {"by": by, "why": why}
        entry = {"agent": run["agent"], "run": run_id, "task": run["task_id"], "status": run["status"], "detail": why,
                 "artifact": run.get("artifact"), "payload": task["payload"],
                 "tool_calls": [f"{c.get('name')}: {c.get('outcome')}" for c in (run.get("probe") or {}).get("tool_calls") or []]}
        if expect is not None:
            expect = {"status": "accepted", **expect}
            problems = mismatches(expect, run)
            if not problems:                         # nothing a change could be held to: the answer passes it as it is
                raise PackageError(f"{self.name}: what {run_id} said already holds what is expected of it")
            observation["does_not_hold"] = sorted({p.split(": expected", 1)[0] for p in problems})   # where, and not what
            case_id = next(i for i in (f"wrong-{run_id}" + (f"-{n}" if n > 1 else "") for n in itertools.count(1))
                           if runtime.known_case(i) is None)      # run ids start again in every new state
            entry["case"] = {"id": case_id, "payload": task["payload"], "to": task["to"], "expect": expect}
            original = runtime.run_input(first)      # the world as the task found it, before any agent that handed it over
            if original is not None:
                entry["case"].update(world=original, input="saved")
        return runtime.record_error({**entry, "failed": [{"criterion": OUTSIDE, "observation": observation}]})

    def regress(self, live: bool = False) -> list:
        """The regression set, selected and run by Runtime: on recorded replies, or LIVE on the
        models the package names. A case that fails is an error, and is written down."""
        runtime = self.hurm.runtime
        cases = runtime.cases()
        results = runtime.run_cases(cases, live=live)
        for case, result in zip(cases, results):
            if not result["passed"] and result["status"] != "not run":
                runtime.record_error({"agent": case.get("to") or self.entry, "case": case, "status": result["status"],
                                      "detail": result["detail"], "failed": result["failed"] + [
                                          {"criterion": "expect", "observation": p} for p in result["problems"]],
                                      "artifact": result["artifact"], "payload": case["payload"]})
        return results

    def fix(self) -> list:
        """First what the human decided since: a merged pull request closes its error, a closed one
        reopens it, a closed issue is done with. Then each open error that waits for nobody, handed
        once to the Evolver of the agent it happened at (or, if that agent has none, to the entry
        agent's). An error like one already handed over in this pass (same agent, status and first
        failure, and the same case or task and saved input) waits for that one. An error whose
        approved candidate turned out not to be what was asked about is frozen: it is handed to
        nobody until a human deals with it. What came of each is written down."""
        runtime, tried, handed = self.hurm.runtime, [], {}
        for error in runtime.open_errors():
            url = runtime.waiting(error["id"])
            decision = self.hurm.human.answered(url) if url else None
            if decision is not None:
                record = {"settles": url, "adopted": decision.choice == "approve",
                          "closed": decision.choice == "closed", "why": decision.note}
                asked = next((f for f in runtime.logged("fixes") if f["error"] == error["id"]
                              and url in (f.get("question"), f.get("pull_request"), f.get("issue"))), {})
                if "original_input" in asked:
                    record["original_input"] = asked["original_input"]
                promoted = asked if asked.get("question") and asked.get("candidate") else None
                if decision.choice == "approve" and promoted:     # asked as a file: the write is made here,
                    record.update(candidate=promoted["candidate"],          # of what was asked about and nothing else
                                  **improve.adopt_promoted(self.hurm, promoted, decision.by))
                runtime.record_fix(error["id"], record)
                tried.append({"error": error["id"], **record})
        for error in runtime.open_errors():
            if runtime.waiting(error["id"]) or frozen(runtime, error["id"]):
                continue
            if not error.get("agent"):               # a run no agent is named for was the entry agent's: the
                error = {**error, "agent": self.entry}                # one it is handed for, and the one a builder may change
            case = error.get("case")
            sign = (*signature(error), fingerprint(case if case is not None else
                                                    (error.get("payload"), runtime.run_input(error.get("run")))))
            if sign in handed:
                runtime.record_fix(error["id"], {"same_as": handed[sign], "adopted": False})
                continue
            handed[sign] = error["id"]
            agent = self.agents.get(error["agent"])
            owner = next((a for a in (agent, self.agents[self.entry]) if a and a.improve.n > 1), None)
            if owner is None:
                tried.append({"error": error["id"], "adopted": False, "why": "no Evolver here"})
                continue
            by = owner.improve.by

            def evolver(tool, error=error):
                out = self.run({"target": error["agent"], "status": error["status"], "artifact": error.get("artifact"),
                                "failed": error["failed"], "tool_calls": error.get("tool_calls", []), "task": error["payload"],
                                "error": {k: error[k] for k in ("id", "case", "run") if k in error}},
                               to=self.hurm.tooluse.get(tool).spec["agent"], sender="runtime")
                return {"status": out.status, "detail": out.detail, "artifact": out.artifact}
            if improve.is_builder(self.hurm, by):     # a child system: it works on a copy of the package
                shown = not from_outside(error) or isinstance(error.get("case"), dict)
                if not shown:                         # said wrong, with nothing expected: the task is accepted as things
                    back = {"status": "not_accepted", "detail": NOTHING_EXPECTED,      # stand, so no tool could be shown
                            "artifact": {"outcome": "nothing_expected", "adopted": False}}    # to fix it. Nobody builds
                else:
                    asked = SimpleNamespace(run_id=f"fix-{error['id']}", tool_calls=[])   # no run of an agent asks: the system does
                    with runtime.budget.reset(None):     # its own ledger, as the task handed to an Evolver has
                        back = improve.build_change(self.hurm, by, error, lambda tool, unit, task: improve.asked(
                            owner.interface, asked, tool, unit, task))    # the same assignment, in the same log
                if owner.improve.then and (not shown or improve.goes_on(back, owner.improve.then)):   # the error goes on to the Evolver
                    record = {**improve.fix_record(self.hurm, by, back, False, improve.came_of(back)[2], error),
                              "handed_on": owner.improve.then}
                    runtime.record_fix(error["id"], record)
                    tried.append({"error": error["id"], **record})
                    by, back = owner.improve.then, evolver(owner.improve.then)
            else:
                back = evolver(by)
            _, adopted, why = improve.came_of(back)
            record = improve.fix_record(self.hurm, by, back, adopted, why, error)
            runtime.record_fix(error["id"], record)
            tried.append({"error": error["id"], **record})
        return tried


def frozen(runtime, error_id: str) -> bool:
    """The last try at fixing ERROR_ID found its candidate tampered with: a human is asked, and
    nothing is tried again before they have answered (a later record for the error)."""
    fixes = [f for f in runtime.logged("fixes") if f["error"] == error_id]
    return bool(fixes) and bool(fixes[-1].get("frozen"))


def from_outside(error: dict) -> bool:
    return any(f.get("criterion") == OUTSIDE for f in error.get("failed") or [] if isinstance(f, dict))


def signature(error: dict) -> tuple:
    first = (error.get("failed") or [{}])[0]
    if from_outside(error):                          # each has a task of its own a change is held to: none is "the same"
        return error.get("agent"), error.get("status"), f"{OUTSIDE}: {error.get('run')}"
    return error.get("agent"), error.get("status"), first.get("criterion") or str(first.get("blocker", ""))[:80]
