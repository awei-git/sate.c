"""Show that the invariant tests bite: break one mechanism at a time and see its tests fail.

    python tests/break_the_code.py            every break, one after another
    python tests/break_the_code.py I-9        only the breaks of one invariant

Each break is one edit to one source file, made in a throwaway copy of the repository. The tests
named beside it are run there. A break that leaves all of them passing means those tests would
not notice the mechanism going missing; this script then exits 1.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (invariant, what is taken out, file, text to find, text to put, tests that must fail)
BREAKS = [
    ("I-1", "a write needs no ticket", "src/hurm/memory.py",
     "        if not isinstance(ticket, Ticket):\n            raise Blocked(f\"memory: a write to",
     "        if False:\n            raise Blocked(f\"memory: a write to", "test_i1_a_write_with_no_ticket"),
    ("I-1", "a ticket of any kind can be minted", "src/hurm/memory.py",
     "    if kind not in KINDS or not authorized_by:", "    if False:", "test_i1_only_adopt_change_mints"),
    ("I-2", "memory takes a write to the protected criteria", "src/hurm/memory.py",
     "        if sid in self.protected:\n            raise Blocked(f\"memory: {sid!r} holds the protected criteria; a human",
     "        if False:\n            raise Blocked(f\"memory: {sid!r} holds the protected criteria; a human",
     "test_i2_a_proposal_against"),
    ("I-2", "Adopt change lets a proposal through the fence", "src/sate/improve.py",
     "    if proposal.source in hurm.human.protected:", "    if False:", "test_i2_a_proposal_against"),
    ("I-2", "a package may put the protected criteria in an agent's writes", "src/package.py",
     "                    found.append(f\"{name}: {sid!r} holds the protected criteria and is in its writes\")",
     "                    pass", "test_i2_the_protected_criteria_in_an_agents_write_scope"),
    ("I-3", "the hard cap stops nothing", "src/hurm/runtime.py",
     "            if spent > line[\"hard_cap\"]:\n                self.events.append(",
     "            if False:\n                self.events.append(", "test_i3_at_the_hard_cap or test_i3_a_widen_that"),
    ("I-3", "an answer that comes after the warning is never looked at", "src/hurm/runtime.py",
     "            self._decided(dimension, self._answer(dimension))        # an answer that came since", "            pass",
     "test_i3_the_warning_asks"),
    ("I-3", "the run waits for the human at a warning line", "src/hurm/runtime.py",
     "\"warning\": line[\"warning\"], \"hard_cap\": line[\"hard_cap\"]}, wait=False)",
     "\"warning\": line[\"warning\"], \"hard_cap\": line[\"hard_cap\"]})", "test_i3_the_warning_asks"),
    ("I-3", "what a live case spends is charged to nobody", "src/hurm/runtime.py",
     "                        self.budget.charge(dimension, spent.get(dimension, 0.0), f\"case {case['id']}\", run)",
     "                        pass", "test_live_regression or test_a_live_judge"),
    ("I-3", "a caller can raise a cap", "src/hurm/runtime.py",
     "            if dimension in self.lines and most < self.lines[dimension][\"hard_cap\"]:",
     "            if dimension in self.lines:", "test_i3_a_caller_can_lower"),
    ("I-3", "a widen with no new cap is taken as an answer", "src/hurm/human.py",
     "        if answer[\"choice\"] == \"widen\":", "        if False:", "test_i3_a_widen_that"),
    ("I-3", "nobody is asked at the warning line", "src/hurm/runtime.py",
     "        if spent > line[\"warning\"] and dimension not in self.warned:", "        if False:",
     "test_i3_at_the_hard_cap or test_i3_only_a_humans_answer"),
    ("I-4", "Create accepts a package with a lock left open", "src/sate/recreate.py",
     "            errors.append(f\"{agent}.recreate: `{key}` is missing; Create fixes it for the whole run\")",
     "            pass", "test_i4_create_refuses"),
    ("I-4", "the binding follows the model as it changes", "src/sate/recreate.py",
     "            model={\"id\": model[\"id\"], \"model\": model[\"model\"], \"version\": model[\"version\"],\n"
     "                   \"family\": model[\"family\"],\n"
     "                   \"served\": \"recorded\" if hurm.runtime.replies is not None else model[\"provider\"]},\n",
     "            model=model,\n", "test_i4_what_create_fixed"),
    ("I-5", "the probe takes the cost the agent reports", "src/interface.py",
     "            cost=cost,", "            cost=artifact.get(\"cost\", cost) if isinstance(artifact, dict) else cost,",
     "test_i5_the_probe"),
    ("I-6", "Act is offered the tools Evaluate and Improve use, and may start those stages itself", "src/sate/act.py",
     "                 for n in iface.tools if n not in mine for t", "                 for n in iface.tools for t",
     "test_act_is_offered_its_own_tools"),
    ("I-6", "Act may call its Evolver or its judge in the middle of the work", "src/sate/act.py",
     "                if call[\"tool\"] in self.reserved(agent):", "                if False:",
     "test_act_cannot_call_its_judge"),
    ("I-5", "a failure inside a run leaves no Output and no probe", "src/agent.py",
     "        except Exception as failure:", "        except Stop as failure:", "test_whatever_ends_a_run"),
    ("I-5", "a run with nothing delivered is not marked", "src/interface.py",
     "            no_output=artifact is None)", "            no_output=False)", "test_i5_nothing_delivered"),
    ("I-6", "one role runs a stage of its own", "src/agent.py",
     "            run.stages.append(\"create\")\n",
     "            run.stages.append(\"create\")\n            if self.role.name == \"evaluator\":\n"
     "                run.stages.append(\"reflect\")\n", "test_i6_every_agent"),
    ("I-7", "the Evolver picks the cases its change is compared on", "src/satec/evolver.py",
     "    cases = hurm.runtime.cases() + own", "    cases = (a[\"cases\"] if \"cases\" in a else hurm.runtime.cases()) + own",
     "test_i7_runtime_chooses"),
    ("I-7", "a case runs on the package as shipped, not on the definitions as they stand", "src/build_agent.py",
     "        now = hurm.memory.definitions()", "        now = {}", "test_a_case_runs_on_the_definitions"),
    ("I-7", "a change counts as a gain whatever the comparison shows", "src/satec/evolver.py",
     "bool(gained) and not evidence[\"regressions\"], evidence, by=NAME)", "True, evidence, by=NAME)",
     "test_i7_a_change_that_breaks or test_a_proposal_whose_own_case_passes"),
    ("I-8", "an evaluator may hold an act tool", "src/satec/evaluator.py",
     "        errors.append(f\"{name}: an evaluator has no act tool; it reads the candidate and cannot change it\")",
     "        pass", "test_i8_an_evaluator_with_a_way"),
    ("I-8", "an evaluator may write definitions", "src/satec/evaluator.py",
     "        errors.append(f\"{name}: an evaluator writes its evaluation record and nothing else\")",
     "        pass", "test_i8_an_evaluator_that_writes"),
    ("I-8", "a verdict with no evidence is taken", "src/satec/evaluator.py",
     "    ok = verdict in VERDICTS and (verdict == \"abstain\" or (isinstance(evidence, list) and len(evidence) > 0))",
     "    ok = verdict in VERDICTS", "test_i8_rejection_and_abstention"),
    ("I-9", "every judge counts as calibrated", "src/satec/interaction.py",
     "        \"\"\"Whether this judge's rejection may fail a candidate.\"\"\"\n",
     "        \"\"\"Whether this judge's rejection may fail a candidate.\"\"\"\n        return True\n",
     "test_i9_an_uncalibrated or test_i9_a_judge_that_disagrees"),
    ("I-9", "calibration passes at any agreement", "src/satec/evaluator.py",
     "\"calibrated\": agreement >= spec[\"min_agreement\"]}", "\"calibrated\": True}", "test_i9_a_judge_that_disagrees"),
    ("I-9", "a live judge is measured on its recorded replies", "src/satec/evaluator.py",
     "    results = hurm.runtime.run_cases(cases, live=live, run=run)", "    results = hurm.runtime.run_cases(cases, run=run)",
     "test_a_live_judge"),
    ("I-9", "a judge may read the cases it is calibrated on", "src/satec/evaluator.py",
     "            errors.append(f\"{name}: the references it is calibrated on must not be in its own reads\")",
     "            pass", "test_i9_the_references"),
    ("I-10", "an agent may call any tool the package has", "src/interface.py",
     "        if tool is None or name not in self.tools:", "        if tool is None:", "test_i10_a_tool_the_package_has"),
    ("I-10", "a blocked tool is not held for a human", "src/interface.py",
     "            hurm.human.hold(\"unlisted_tool_request\", {\"agent\": self.agent, \"tool\": name, \"run\": run.run_id})\n",
     "", "test_i10_a_tool_the_package_does_not_have"),
    ("I-10", "a blocked tool is not logged", "src/interface.py",
     "            self._log(run, ToolCall(name, tool.mode if tool else \"unlisted\", fingerprint(args), \"blocked\"))\n",
     "", "test_i10_a_tool_the_package_does_not_have"),
    ("I-10", "an agent reads outside its scope", "src/interface.py",
     "        if source not in self.reads:", "        if False:", "test_i10_a_read_outside"),
    ("I-10", "a file tool reaches outside its paths", "src/hurm/tooluse.py",
     "        if \"..\" in parts or not self.allows(Path(*parts).as_posix()):",
     "        if False:", "test_read_file_refuses or test_a_write_outside"),
    ("I-10", "a command takes any argument", "src/hurm/tooluse.py",
     "            if not isinstance(value, str) or value.startswith(\"-\") or not re.fullmatch(patterns[name], value):",
     "            if not isinstance(value, str):", "test_run_refuses"),
    ("I-11", "an assignment counts as sent with no receipt", "src/satec/interaction.py",
     "        if not unit.received(task_id):", "        if False:", "test_i11_work_that_was_never"),
    ("I-11", "an agent admits work addressed to another", "src/interface.py",
     "        if assignment.to != self.agent:", "        if False:", "test_i11_an_assignment_addressed"),
    ("I-12", "an old claim still counts", "src/hurm/runtime.py",
     "        if age > self.window_s:", "        if False:", "test_i12_a_claim_older"),
    ("I-12", "a package need not state the window", "src/hurm/runtime.py",
     "        errors.append(\"runtime: claim_window_s must be a positive number of seconds\")", "        pass",
     "test_i12_a_package_states"),
    ("I-13", "a write that does not read back goes through", "src/interface.py",
     "        if not call.readback:", "        if False:", "test_i13_a_write_that_does_not"),
    ("I-13", "memory does not read its write back", "src/hurm/memory.py",
     "        if landed is None or landed[\"current\"] != version or landed[\"versions\"][version][\"text\"] != text:\n"
     "            raise ReadbackMismatch(f\"memory: {sid}/{name} {version} was written",
     "        if False:\n            raise ReadbackMismatch(f\"memory: {sid}/{name} {version} was written",
     "test_i13_a_memory_write"),
    ("I-13", "a file write reads back whatever is there", "src/hurm/tooluse.py",
     "        return target.is_file() and target.read_text() == args[\"text\"]", "        return True",
     "test_i13_a_write_that_does_not_read_back"),
    ("I-14", "a change to the Human support is adopted like any other", "src/sate/improve.py",
     "    if proposal.source == HUMAN_SUPPORT:", "    if False:", "test_i14_a_change_to_the_human_support"),
    ("I-14", "a proposal outside the proposer's authority is adopted", "src/sate/improve.py",
     "    if proposal.source not in writes:", "    if False:", "test_i14_a_proposal_outside"),
    ("I-15", "a tool may come with no timeout", "src/hurm/tooluse.py",
     "            errors.append(f\"tool {name!r}: every tool carries a timeout (`timeout_s`, seconds)\")", "            pass",
     "test_i15_a_tool_with_no_timeout"),
    ("I-15", "a tool call is waited for without end", "src/hurm/runtime.py",
     "        thread.join(timeout_s)", "        thread.join()", "test_i15_a_tool_that_does_not"),
    ("I-15", "a command is waited for without end", "src/hurm/runtime.py",
     "            out, err = proc.communicate(timeout=timeout_s)", "            out, err = proc.communicate()",
     "test_i15_a_command_past"),
    ("I-16", "agreement inside one family is not marked", "src/satec/interaction.py",
     "correlated=len(families) == 1 and len(judgments) > 1)", "correlated=False)", "test_i16_judges_of_one_family"),
    ("I-17", "a judgment point may leave out its cap, timeout or default", "src/hurm/human.py",
     "                errors.append(f\"judgment point {name!r}: `{key}` is missing\")", "                pass",
     "test_i17_a_judgment_point_with_a_gap"),
    ("I-17", "a rule may adopt, widen or admit a tool", "src/hurm/human.py",
     "                errors.append(f\"judgment point {name!r}: a rule cannot decide this; it freezes or escalates\")",
     "                pass", "test_i17_a_rule_never"),
    ("I-17", "the daily cap is not counted", "src/hurm/human.py",
     "        over_cap = self._count(point) >= p[\"daily_cap\"]", "        over_cap = False", "test_i17_past_the_daily_cap"),
    ("I-17", "an unanswered question counts as approval", "src/hurm/human.py",
     "            decision = Decision(\"freeze\", \"nobody\", record[\"how\"],",
     "            decision = Decision(\"approve\", \"nobody\", record[\"how\"],",
     "test_i17_a_question_nobody or test_i17_an_escalation or test_i17_an_adoption_nobody"),
    ("I-17", "an adoption goes through without the human's approval", "src/sate/improve.py",
     "    if decision.choice != \"approve\":                 # rejected, or nobody answered: nothing is written",
     "    if False:", "test_i17_an_adoption_nobody"),
    ("I-13", "what a coding agent changed is written to the world past its write tool", "src/sate/act.py",
     "            iface.call(run, tool, path=name, text=text)", "            (world / name).write_text(text)",
     "test_what_the_command_changed_is_written_to_the_world"),
    ("I-9", "a judge stays calibrated after the rubric it reads has changed", "src/satec/evaluator.py",
     "    stamp = fingerprint([agent.recreate.spec, reads, references, live])",
     "    stamp = fingerprint([agent.recreate.spec, references, live])", "test_a_judge_is_measured_again"),
    ("I-7", "a case that passes with and without a change counts as fixed by it", "src/satec/evolver.py",
     "    gained = all(c in evidence[\"fixed\"] for c in must) if must else bool(evidence[\"fixed\"])",
     "    gained = bool(evidence[\"fixed\"])", "test_a_proposal_whose_own_case or test_a_fix_that_leaves"),
    ("I-6", "an Evolver changes things after a run that was accepted", "src/agent.py",
     "                if output.status == \"accepted\":       # settled: nothing about it is ever run again\n"
     "                    break\n"
     "                error = self._record_error(run, output, assignment)\n"
     "                if error is None or step + 1 >= self.improve.n or output.probe.error_class:",
     "                error = self._record_error(run, output, assignment)\n"
     "                if step + 1 >= self.improve.n or output.probe.error_class:", "test_an_accepted_run_is_no_error"),
    ("I-1", "an error is not written down", "src/agent.py",
     "        return self.interface.hurm.runtime.record_error({", "        return dict({\"id\": \"e0000\", ",
     "test_an_error_is_written_down or test_an_error_nobody"),
    ("I-7", "a failed regression case is not written down", "src/system.py",
     "            if not result[\"passed\"] and result[\"status\"] != \"not run\":", "            if False:",
     "test_a_failed_regression_case_is_written"),
    ("I-1", "a change asked by pull request is written to memory before anyone merged it", "src/sate/improve.py",
     "    if decision.how == \"submitted\":                  # the pull request is the question; its merge is the write",
     "    if False:", "test_a_fix_goes_as_a_pull_request"),
    ("I-17", "a closed pull request counts as an approval", "src/hurm/human.py",
     "            return Decision(\"reject\" if kind == \"pr\" else \"closed\", owner, \"answered\", \"closed\", question=url)",
     "            return Decision(\"approve\" if kind == \"pr\" else \"closed\", owner, \"answered\", \"closed\", question=url)",
     "test_a_closed_pull_request"),
    ("I-7", "a case that fails both times is let through as unstable", "src/hurm/runtime.py",
     "            if not r[\"passed\"] and r[\"execution\"] == \"ok\" and case[\"id\"] in passed_with:",
     "            if not r[\"passed\"] and r[\"execution\"] == \"ok\":", "test_a_case_that_flips"),
    ("I-1", "an unstable case is let through and nobody is told", "src/hurm/runtime.py",
     "                self.record_error({\"agent\": case.get(\"to\") or self.entry, \"case\": case, \"status\": \"unstable\",",
     "                dict({\"agent\": case.get(\"to\") or self.entry, \"case\": case, \"status\": \"unstable\",",
     "test_a_case_that_flips"),
    ("I-13", "a change written into the package is not read back", "src/sate/improve.py",
     "    if got != text:", "    if False:", "test_a_change_that_does_not_read_back"),
    ("I-7", "a fix for an error from a run needs no case that shows it", "src/satec/evolver.py",
     "    if error is not None and not own and not isinstance(error.get(\"case\"), dict):", "    if False:",
     "test_a_fix_for_an_error_from_a_run"),
    # the contracts of review batch 1 (tests/test_contracts.py)
    ("I-11", "a later accepted return hides an earlier one that was not", "src/satec/orchestrator.py",
     "    open_ = {t: e for t, e in ledger.items() if e[\"status\"] != \"accepted\" and \"retried_by\" not in e}",
     "    open_ = {t: e for t, e in ledger.items() if e[\"status\"] != \"accepted\" and not any(\n"
     "        o[\"to\"] == e[\"to\"] and o[\"status\"] == \"accepted\" for o in ledger.values())}",
     "test_review_1"),
    ("I-11", "an assignment that never came back counts as accounted for", "src/satec/orchestrator.py",
     "back[a[\"task_id\"]][\"status\"] if a[\"task_id\"] in back else \"no return\"",
     "back[a[\"task_id\"]][\"status\"] if a[\"task_id\"] in back else \"accepted\"", "test_an_assignment_that_never"),
    ("I-7", "a proposal's case may take the id of a case already in the set", "src/satec/evolver.py",
     "    if own and own[0][\"id\"] in hurm.runtime.case_ids():", "    if False:", "test_review_2"),
    ("I-7", "a case in the set can be replaced", "src/hurm/runtime.py",
     "            if fingerprint_case(same) != fingerprint_case(case):", "            if False:", "test_a_case_already_in_the_set"),
    ("I-7", "a case whose run raised can pass", "src/hurm/runtime.py",
     "\"passed\": execution == \"ok\" and not problems,", "\"passed\": not problems or execution != \"ok\",",
     "test_review_5"),
    ("I-7", "a run that was not accepted passes a case that does not name its status", "src/hurm/runtime.py",
     "                elif out.get(\"status\") != \"accepted\" and \"status\" not in expect:", "                elif False:",
     "test_a_run_that_was_not_accepted_passes_only"),
    ("I-7", "a change checked against no case passes", "src/hurm/runtime.py",
     "        if not cases:\n            return {\"proposal\": proposal.id,", "        if False:\n            return {\"proposal\": proposal.id,",
     "test_a_change_checked_against_an_empty_set"),
    ("I-3", "one task's caps leak into the next", "src/hurm/runtime.py",
     "        self.lines = {d: dict(line) for d, line in self.base.items()}",
     "        self.lines = getattr(self, \"lines\", None) or {d: dict(line) for d, line in self.base.items()}", "test_review_4"),
    ("I-3", "a widened cap never warns again", "src/hurm/runtime.py",
     "            self.warned.pop(dimension, None)", "            self.warned[dimension] = \"\"", "test_a_widened_cap_moves"),
    ("I-3", "a model call is sent with nothing left to pay for it", "src/hurm/runtime.py",
     "            if over():\n                self.events.append(", "            if False:\n                self.events.append(",
     "test_money_is_reserved"),
    ("I-17", "a question put without waiting goes to every holder at once", "src/hurm/human.py",
     "        if not wait:\n            self._next_stage(record)", "        if False:\n            self._next_stage(record)",
     "test_review_6"),
    ("I-17", "an answer that was refused once is refused for good", "src/hurm/human.py",
     "                if answer is not None and answer != refused:", "                if answer is not None and refused is None:",
     "test_an_answer_that_cannot_be_acted_on_can_be_corrected"),
    ("I-10", "a command sees the whole environment of the caller", "src/hurm/runtime.py",
     "        env = {k: os.environ[k] for k in (*BASE_ENV, *env_names) if k in os.environ}", "        env = dict(os.environ)",
     "test_the_command_sees_only"),
    ("I-10", "a written-once ledger entry can be written over", "src/hurm/tooluse.py",
     "            if not once:", "            if True:", "test_a_ledger_entry_is_written_once"),
    ("I-10", "billing is reached before the answer was accepted", "src/satec/interaction.py",
     "            if not any(a[\"to\"] == target and back.get(a[\"task_id\"]) == \"accepted\" for a in mine):",
     "            if False:", "test_billing_is_not_reached"),
    ("I-4", "a value of the wrong type reaches the checks that read it", "src/package.py",
     "    return [] if _SCALARS[spec](value) else", "    return [] if True else", "test_a_value_of_the_wrong_type"),

]


def run(only=None):
    chosen = [b for b in BREAKS if only is None or b[0] == only]
    missed = []
    for invariant, what, file, find, put, tests in chosen:
        source = (ROOT / file).read_text()
        if source.count(find) != 1:
            print(f"  ??   {invariant}  {what}: the text to break is in {file} {source.count(find)} times, not once")
            missed.append(what)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            for part in ("src", "projects", "tests"):
                shutil.copytree(ROOT / part, Path(tmp) / part, ignore=shutil.ignore_patterns("__pycache__"))
            (Path(tmp) / file).write_text(source.replace(find, put))
            done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", "-k", tests],
                                  cwd=tmp, capture_output=True, text=True, timeout=300)
        last = (done.stdout.strip().splitlines() or done.stderr.strip().splitlines() or ["no output"])[-1]
        if done.returncode == 1:                      # tests ran and at least one failed
            print(f"  ok   {invariant}  {what}: {last}")
        else:
            print(f"  MISS {invariant}  {what}: {last}")
            missed.append(what)
    seen = {b[0] for b in chosen}
    print(f"{len(chosen) - len(missed)} of {len(chosen)} breaks are caught, across {len(seen)} invariants")
    return 1 if missed or not chosen else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else None))
