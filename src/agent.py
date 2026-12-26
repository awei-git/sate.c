"""One agent: the four stages joined into one lifecycle, bound to one role.

    Input -> Create -> Act <-> Evaluate -> Output -> Deliver
               ^                              |  an error, when improve.n > 1
               +---- refresh <- Adopt <- Improve

An Output that is not accepted, blocked, or ended in an error is an error: Runtime writes it down
before anything else happens to it. Improve starts only from an error; an accepted Output goes
straight to Deliver. An agent that hands its task to another in the middle of Act has no candidate:
its Output is `handed_off`, it is no error, and Evaluate runs at the agent that finishes the task.

Every agent in every role runs exactly this. A role changes what the stages work on and who may
write what; it adds no stage. There is one class here and no subclass of it anywhere.
"""
from __future__ import annotations

from records import Assignment, Blocked, Failure, HardCap, HumanStop, Output, Stop

STAGES = ("create", "act", "eval", "output", "improve", "adopt", "promote", "no-gain", "deliver")


def left_scope(output: Output) -> bool:
    return any(f.get("criterion") == "within-scope" for f in output.failed)


class Agent:
    def __init__(self, name: str, role, recreate, act, evaluate, improve, interface):
        self.name, self.role, self.interface = name, role, interface
        self.recreate, self.act, self.evaluate, self.improve = recreate, act, evaluate, improve

    def run(self, assignment: Assignment) -> Output:
        iface, hurm = self.interface, self.interface.hurm
        iface.admit(assignment)                       # the receipt: now the work has been handed over
        run, output = None, None
        for step in range(self.improve.n):
            run, output = self._task_loop(assignment)
            error = self._record_error(run, output, assignment)
            if error is None or step + 1 == self.improve.n or output.probe.error_class or left_scope(output):
                break                                 # a run that left its scope is an error, and it does not go again
            try:                                      # E: only from an error the task loop produced
                run.stages.append("improve")
                if not self.improve.run(self, run, output, error):
                    break                             # no gain, or stop: deliver what there is
            except Stop as stop:                      # the improvement step itself stopped: say why
                output.detail = f"{output.detail}; improve: {stop}".lstrip("; ")
                break
            finally:
                output.stages = list(run.stages)
                hurm.runtime.persist(output)
        run.stages.append("deliver")
        output.stages = list(run.stages)
        hurm.runtime.persist(output)
        if output.status in ("accepted", "handed_off"):    # nothing is owed any more, or not by this agent
            hurm.memory.set_restore_point(self.name, assignment.task_id, None)
        hurm.runtime.beat(self.name, run.run_id, "deliver", status="idle")
        return output

    def _record_error(self, run, output, assignment):
        """Write the error down, if this Output is one. An Evolver's own run is not: what came of
        its proposal is written down as the try at a fix."""
        if output.status not in ("not_accepted", "blocked", "error") or self.role.name == "evolver":
            return None
        return self.interface.hurm.runtime.record_error({
            "agent": self.name, "run": run.run_id, "task": assignment.task_id, "status": output.status,
            "detail": output.detail, "failed": output.failed, "artifact": output.artifact,
            "tool_calls": [f"{c.name}: {c.outcome}" for c in run.tool_calls],          # what the run did, in order
            "payload": assignment.payload, "definitions": run.binding.definitions if run.binding else None})

    def _task_loop(self, assignment):
        """Create, then Act and Evaluate until the candidate is accepted or the loop must stop,
        then Output. A stop of any kind is an Output too."""
        iface, hurm = self.interface, self.interface.hurm
        run, candidate, verdict, feedback, attempt = iface.open(assignment), None, None, [], 0
        try:
            run.stages.append("create")
            run.binding = self.recreate.run(self, run)
            while True:
                attempt += 1
                hurm.human.check_stop(f"{self.name}, attempt {attempt}")
                hurm.runtime.budget.charge("attempts", 1, f"{self.name}, attempt {attempt}")
                run.stages.append("act")
                candidate = self.act.run(self, run, feedback)
                if candidate.handoff is not None:     # nothing to evaluate here: the agent that finishes it is evaluated
                    run.stages.append("output")
                    return run, iface.stamp(run, "handed_off", None, None, None, f"handed to {candidate.handoff.to}",
                                            candidate.handoff)
                run.stages.append("eval")
                verdict = self.evaluate.run(self, run, candidate, attempt)
                run.failed = verdict.feedback
                if verdict.route != "revise":
                    break
                feedback = verdict.feedback
            run.stages.append("output")
            artifact, detail = candidate.artifact, ""
            if verdict.route == "accept":
                status = "accepted"
                artifact = self.role.settle(self, run, candidate, verdict)
            elif candidate.blockers:
                status, detail = "blocked", "; ".join(candidate.blockers)
            else:
                undecided = any(c.counts and c.passed is None for c in verdict.checks)
                failed = any(c.counts and c.passed is False for c in verdict.checks)
                status = "abstained" if undecided and not failed else "not_accepted"
                detail = "; ".join(str(f.get("criterion")) for f in verdict.feedback)
            return run, iface.stamp(run, status, artifact, verdict, None, detail)
        except Exception as failure:                  # whatever ended the run, it ends in an Output with a probe
            stop = failure if isinstance(failure, Stop) else Failure(f"{self.name}: {type(failure).__name__}: {failure}")
            if "output" not in run.stages[-1:]:
                run.stages.append("output")
            status = "stopped" if isinstance(stop, (HumanStop, HardCap)) else "blocked" if isinstance(stop, Blocked) else "error"
            return run, iface.stamp(run, status, None, verdict, stop)

    def received(self, task_id: str) -> bool:
        return any(r["task_id"] == task_id and r["owner"] == self.name
                   for r in self.interface.hurm.runtime.logged("receipts"))
