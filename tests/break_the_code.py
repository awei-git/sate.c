"""Show that the invariant tests bite: break one mechanism at a time and see its tests fail.

    python tests/break_the_code.py            every break, one after another
    python tests/break_the_code.py I-9        only the breaks of one invariant

First run the unmodified test suite. Each break is then one edit to one source file, made in a
throwaway copy of the repository. A break is caught only if pytest reports a failure for one of
the tests named beside it. The script exits 1 if the baseline fails or any break is missed.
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
    ("I-3", "the hard cap stops nothing", "src/hurm/budget.py",
     "        if spent + held > line[\"hard_cap\"] + ROUNDING:\n            self._decided(",
     "        if False:\n            self._decided(", "test_i3_at_the_hard_cap or test_i3_a_widen_that"),
    ("I-3", "an answer that comes after the warning is never looked at", "src/hurm/budget.py",
     "            self._decided(dimension, self.human.answered(self.warned.get(dimension)))    # an answer that came since",
     "            pass    # an answer that came since",
     "test_i3_the_warning_asks"),
    ("I-3", "the run waits for the human at a warning line", "src/hurm/budget.py",
     "\"warning\": line[\"warning\"], \"hard_cap\": line[\"hard_cap\"]}, wait=False)",
     "\"warning\": line[\"warning\"], \"hard_cap\": line[\"hard_cap\"]})", "test_i3_the_warning_asks"),
    ("I-3", "what a live case spends is charged to nobody", "src/hurm/runtime.py",
     "f\"case {case['id']}\", carried=live):", "f\"case {case['id']}\", carried=False):",
     "test_live_regression or test_a_live_judge"),
    ("I-3", "a caller can raise a cap", "src/hurm/budget.py",
     "            if dimension in self.lines and most < self.lines[dimension][\"hard_cap\"]:",
     "            if dimension in self.lines:", "test_i3_a_caller_can_lower"),
    ("I-3", "a widen with no new cap is taken as an answer", "src/hurm/human.py",
     "        if answer[\"choice\"] == \"widen\":", "        if False:", "test_i3_a_widen_that"),
    ("I-3", "nobody is asked at the warning line", "src/hurm/budget.py",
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
     "test_a_proposal_whose_own_case_passes_without_it"),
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
     "    results = hurm.runtime.run_cases(cases, live=live)", "    results = hurm.runtime.run_cases(cases)",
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
     "        if not all(self.allows(n) for n in names): ",
     "        if False: ", "test_read_file_refuses or test_a_write_outside"),
    ("I-10", "a command takes any argument", "src/hurm/tooluse.py",
     "        if not isinstance(value, str) or value.startswith(\"-\") or not re.fullmatch(patterns[name], value):",
     "        if not isinstance(value, str):", "test_run_refuses"),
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
     "            decision = Decision(\"freeze\", \"nobody\", how,", "            decision = Decision(\"approve\", \"nobody\", how,",
     "test_i17_a_question_nobody or test_i17_an_escalation or test_i17_an_adoption_nobody"),
    ("I-17", "an adoption goes through without the human's approval", "src/sate/improve.py",
     "    if decision.choice != \"approve\":                 # rejected, or nobody may be asked today: nothing is written",
     "    if False:", "test_i17_an_adoption_nobody or test_a_change_the_owner_rejects"),
    ("I-13", "what a coding agent changed is written to the world past its write tool", "src/sate/act.py",
     "            iface.call(run, tool, path=name, text=text)", "            (world / name).write_text(text)",
     "test_what_the_command_changed_is_written_to_the_world"),
    ("I-9", "a judge stays calibrated after the rubric it reads has changed", "src/satec/evaluator.py",
     "    stamp = fingerprint([agent.recreate.spec, served, reads, references, live])",
     "    stamp = fingerprint([agent.recreate.spec, served, references, live])", "test_a_judge_is_measured_again"),
    ("I-7", "a case that passes with and without a change counts as fixed by it", "src/satec/evolver.py",
     "    gained = all(c in evidence[\"fixed\"] for c in must) if must else bool(evidence[\"fixed\"])",
     "    gained = bool(evidence[\"fixed\"])", "test_a_proposal_whose_own_case or test_a_fix_that_leaves"),
    ("I-6", "an Evolver changes things after a run that was accepted", "src/agent.py",
     "            if error is None or step + 1 == self.improve.n or output.probe.error_class or left_scope(output):",
     "            if step + 1 == self.improve.n or output.probe.error_class or left_scope(output):", "test_an_accepted_run_is_no_error"),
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
     "            if not r[\"passed\"] and r[\"status\"] != \"not run\" and case[\"id\"] in passed_with and case[\"id\"] not in must:",
     "            if not r[\"passed\"] and r[\"status\"] != \"not run\" and case[\"id\"] not in must:", "test_a_case_that_flips"),
    ("I-1", "an unstable case is let through and nobody is told", "src/hurm/runtime.py",
     "                self.record_error({\"agent\": case.get(\"to\") or self.entry, \"case\": case, \"status\": \"unstable\",",
     "                dict({\"agent\": case.get(\"to\") or self.entry, \"case\": case, \"status\": \"unstable\",",
     "test_a_case_that_flips"),
    ("I-13", "a change written into the package is not read back", "src/sate/improve.py",
     "    if got != text:", "    if False:", "test_a_change_that_does_not_read_back"),
    ("I-7", "a fix for an error from a run needs no case that shows it", "src/satec/evolver.py",
     "    if error is not None and not own and not isinstance(error.get(\"case\"), dict):", "    if False:",
     "test_a_fix_for_an_error_from_a_run"),
    ('I-3', 'a task keeps the caps the task before it was given', 'src/hurm/budget.py', '        self.lines = {d: dict(line) for d, line in self.base.items()}\n', "        self.lines = getattr(self, 'lines', None) or {d: dict(line) for d, line in self.base.items()}\n", 'test_a_task_starts_from_the_packages_budget'),
    ('I-3', 'what a failed agent run spent is not charged', 'src/sate/act.py', '                if problem:                          # what it spent before it failed is spent\n                    runtime.budget.charge("money_usd", cost, f"{agent.name}.agent_run")\n', '                if problem:                          # what it spent before it failed is spent\n                    pass\n', 'test_what_a_failed_run_spent_is_charged'),
    ('I-11', 'a later piece of work to the same agent covers a failed one', 'src/satec/interaction.py', '        return mine[-1]["task_id"] if feedback or mine[-1].get("work") == work else None', '        return mine[-1]["task_id"]', 'test_a_retry_is_recognised'),
    ('I-11', 'an assignment that never came back counts as accounted for', 'src/satec/orchestrator.py', '             for a in made if not settled(a["task_id"])}', '             for a in made if a["task_id"] in status and not settled(a["task_id"])}', 'test_an_assignment_that_never_came_back'),
    ('I-7', 'a case that expects no status passes', 'src/hurm/runtime.py', 'if "status" in expect else ["expect names no status"]', '', 'test_a_case_that_expects_no_status'),
    ('I-7', 'a final check with no case passes', 'src/hurm/runtime.py', '                "passed": bool(results) and all(', '                "passed": all(', 'test_a_final_check_with_no_case'),
    ('I-7', 'an adopted case may replace one already in the set, or take any id', 'src/hurm/runtime.py', '        if self.case_problem(case):\n            raise PackageError', '        if False:\n            raise PackageError', 'test_a_case_id_already_in_the_set or test_a_case_id_that_is_not_a_plain_word'),
    ('I-7', "a proposal's case may take the id of a case in the set, or any id", 'src/satec/evolver.py', '    if case is not None and hurm.runtime.case_problem(case):', '    if False:', 'test_a_proposal_whose_case_takes_an_existing_id or test_a_proposal_with_a_bad_case_id'),
    ('I-7', 'a case the package gives and a run did not select can be replaced', 'src/hurm/runtime.py', '        return {c["id"] for c in self.package_cases} | {p.stem', '        return {c["id"] for c in self.cases()} | {p.stem', 'test_a_case_id_is_never_taken_twice'),
    ('I-7', 'a case id may be any text', 'src/records.py', '    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):', '    if not isinstance(case_id, str):', 'test_a_case_id_is_one_plain_word or test_a_case_id_that_is_not_a_plain_word'),
    ('I-7', 'the final check leaves out the cases the change is for', 'src/hurm/runtime.py', '            if case["id"] not in {c["id"] for c in cases}:\n                cases.append(case)\n', '', 'test_the_final_check_runs_the_cases'),
    ('I-7', 'adopt hands the final check no case', 'src/sate/improve.py', '    must_fix = ([case] if case else []) + ([error["case"]] if error and isinstance(error.get("case"), dict) else [])', '    must_fix = []', 'test_adopt_hands_the_final_check'),
    ('I-7', 'a case the change must fix is let through as unstable', 'src/hurm/runtime.py', ' and case["id"] in passed_with and case["id"] not in must:', ' and case["id"] in passed_with:', 'test_a_case_the_change_must_fix'),
    ('I-3', 'an assignment is sent though what is left does not cover it', 'src/hurm/budget.py', '                if most > left + ROUNDING:           # 0.30 less 0.10 is a hair under 0.20, and covers 0.20\n                    raise Blocked', '                if False:\n                    raise Blocked', 'test_an_assignment_is_not_sent or test_a_delegate_tool_that_gives_more'),
    ('I-3', 'an agent may spend past what its assignment gave it', 'src/hurm/budget.py', '            for given in around:                     # what an assignment was given', '            for given in []:                     # what an assignment was given', 'test_an_agent_cannot_spend_past'),
    ('I-3', 'what a child system spends is not written to its caller', 'src/hurm/budget.py', '        if frame is not None and frame.budget is not self and frame.carried and dimension in CARRIED:', '        if False:', 'test_what_a_child_system_spends or test_a_childs_cost'),
    ('I-3', 'the budget of an assignment that timed out is free again at once', 'src/hurm/budget.py', '        out = [f for f in self.out if f.epoch == self.epoch and f not in around and dimension in f.limits]', '        out = []', 'test_an_assignment_that_timed_out_keeps'),
    ('I-3', 'work nobody waits for any more goes on spending', 'src/hurm/budget.py', '            if frame.state == "abandoned":\n                self.log("late"', '            if False:\n                self.log("late"', 'test_work_that_ends_after_its_sender'),
    ('I-15', 'a sender that stopped waiting leaves the assignment as it was', 'src/satec/interaction.py', '                runtime.budget.abandon(frame)         # really ends; work that has ended closed it itself', '                pass         # really ends; work that has ended closed it itself', 'test_work_that_ends_after_its_sender'),
    ('I-3', 'work of a task that is over spends on the ledger of the next one', 'src/hurm/budget.py', '                stale, frame = frame.task != self.epoch, frame.parent', '                stale, frame = False, frame.parent', 'test_work_of_a_task_that_is_over'),
    ('I-3', 'two charges at once can lose one', 'src/hurm/budget.py', '        with BUDGET_LOCK:\n            stops = []', '        if True:\n            stops = []', 'test_charges_from_several_threads'),
    ('I-15', 'a command tool is timed twice', 'src/interface.py', '            if tool.kind in ("run", "script"):        # a command', '            if False:        # a command', 'test_a_command_tool_is_timed_by_the_process_layer'),
    ('I-15', 'a command that ended at its timeout is reported as something else', 'src/hurm/runtime.py', '            except ProcessLookupError:            # it ended on its own', '            except ZeroDivisionError:            # it ended on its own', 'test_a_command_that_ended_on_its_own'),
    ('I-13', 'what a task that was not accepted wrote goes into the world', 'src/hurm/candidate.py', '        if output.status != "accepted":\n            if changed or gone:', '        if False:\n            if changed or gone:', 'test_a_task_that_is_not_accepted_leaves or test_a_fix_that_is_not_accepted_leaves or test_a_parent_that_fails'),
    ('I-13', 'a task that writes works on the world itself', 'src/hurm/candidate.py', '    return Candidate(system.hurm.world, system.hurm.runtime, task_id, scopes)', '    return None', 'test_the_write_tool_acts_on_the_copy or test_a_task_that_is_not_accepted_leaves'),
    ('I-13', 'a child system delivers by itself, whatever becomes of its caller', 'src/hurm/candidate.py', '    if not scopes or (held is not None and held.real == system.hurm.world and not held.closed):', '    if not scopes:', 'test_a_parent_that_fails'),
    ('I-13', 'a file put into the world is not read back', 'src/hurm/candidate.py', '                    if digest(target) != after[rel]:', '                    if False:', 'test_a_change_that_cannot_all_be_written'),
    ('I-13', 'a change half written stays half written', 'src/hurm/candidate.py', '            for rel, (target, copy) in was.items():', '            for rel, (target, copy) in {}.items():', 'test_a_change_that_cannot_all_be_written'),
    ('I-10', 'a file outside every write scope leaves the copy', 'src/hurm/candidate.py', 'for s in self.scopes for r in s.files(root)})}', 'for s in self.scopes for r in Scope({"paths": ["**/*"]}).files(root)})}', 'test_only_files_inside_a_write_scope'),
    ('I-13', 'work that goes on after its task ended still writes', 'src/hurm/candidate.py', '    if held.closed:                                # work that went on', '    if False:                                # work that went on', 'test_work_that_goes_on_after_its_task_ended'),
    ('I-11', 'the director takes the items as they were handed up', 'projects/release-desk/agents/director.yaml', '      text: "- {item.text} ({item.commit})"\n      whole_line: true', '      text: "e"', 'test_an_items_text_changed_on_the_way_up'),
    ('I-7', 'a trial copy is built with a child system as its package has it', 'src/build_agent.py', '        if children:\n            now[SYSTEMS] = {name: standing(child) for name, child in children.items()}\n        _lay_over', '        if False:\n            now[SYSTEMS] = {name: standing(child) for name, child in children.items()}\n        _lay_over', 'test_a_trial_copy_has_a_child_systems_definitions'),
    ('I-7', 'what a trial copy is given for a child system is dropped', 'src/build_agentic_system.py', '                               theirs, trial, mine, above + (package_dir,))', '                               None, trial, mine, above + (package_dir,))', 'test_a_trial_copy_has_a_child_systems_definitions or test_a_trial_copy_can_be_given'),
    ('I-10', 'a listing may start through a folder link out of the world', 'src/hurm/tooluse.py', '            raise BadCall(f"{under} leads outside the world")', '            pass', 'test_a_listing_that_starts_through'),
    ('I-10', 'a command tool is started with no limits', 'src/hurm/tooluse.py', 'tool.timeout_s, env, limits)', 'tool.timeout_s, env)', 'test_a_command_tool_is_started_with_its_limits'),
    ('I-10', 'an agent run is started with no limits', 'src/sate/act.py', '                if runtime.held(f"{agent.name}.agent_run") != "none":    # held', '                if False:    # held', 'test_an_agent_run_is_started_with_its_limits'),
    ('I-10', 'an agent run is shown the world it has a copy of', 'src/sate/act.py', 'hide=(*runtime.sealed(copy), iface.hurm.world, world), network=True)', 'hide=(*runtime.sealed(copy),), network=True)', 'test_an_agent_run_is_started_with_its_limits'),
    ('I-10', 'limits are handed over and the command starts without them', 'src/hurm/runtime.py', 'subprocess.Popen(sandbox.wrap(argv, limits), cwd=cwd,', 'subprocess.Popen(argv, cwd=cwd,', 'test_a_command_with_limits_is_started_inside'),
    ('I-10', 'a command may read the state of the system that started it', 'src/hurm/runtime.py', '        hidden = [sandbox.state_root(self.dir.parent), *self.states,', '        hidden = [self.dir / "nothing", *self.states,', 'test_a_command_tool_is_started_with_its_limits or test_the_outermost_state'),
    ('I-10', 'a command of a child system may read its caller\'s state', 'src/hurm/sandbox.py', '    while root.parent.name == "systems" and', '    while False and', 'test_the_outermost_state'),
    ('I-10', 'the rule for the shallower folder decides', 'src/hurm/sandbox.py', 'rules.sort(key=lambda rule: len(Path(rule[0]).parts))', 'rules.sort(key=lambda rule: -len(Path(rule[0]).parts))', 'test_the_rule_for_the_deeper_folder_decides'),
    ('I-10', 'a mechanism that was named and is missing lets commands start unwrapped', 'src/hurm/sandbox.py', '    if not usable[asked]:', '    if False:', 'test_a_mechanism_that_was_named'),
    ('I-3', 'what an assignment held is free while work below it is still out', 'src/hurm/budget.py', '    if frame.state != "returned" or frame.under:', '    if frame.state != "returned":', 'test_a_budget_stays_held_while_work_below or test_a_child_systems_budget_stays_held'),
    ('I-3', 'what is held can be spent by someone else', 'src/hurm/budget.py', '            if spent + held > line["hard_cap"] + ROUNDING:\n                self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "held": held, "at": where})', '            if False:\n                self.events.append({"line": dimension, "event": "hard_cap", "spent": spent, "held": held, "at": where})', 'test_a_budget_stays_held_while_work_below'),
    ('I-3', 'an assignment that could not be sent goes on holding its budget', 'src/satec/interaction.py', '            else:                                     # it never began (not sent, or no thread for it): nothing stays held\n                runtime.budget.close(frame)', '            else:                                     # it never began (not sent, or no thread for it): nothing stays held\n                pass', 'test_an_assignment_that_could_not_be_sent'),
    ('I-3', 'what an earlier task has out holds the budget of the next', 'src/hurm/budget.py', '            self.out = []                             # what an earlier task still has out', '            pass                             # what an earlier task still has out', 'test_a_new_task_starts_with_nothing_held'),
    ('I-3', 'what a model call cost before it failed is not charged', 'src/hurm/runtime.py', '                self.budget.charge("money_usd", getattr(failed, "cost", 0.0), where)', '                pass', 'test_a_model_call_that_failed_is_charged'),
    ('I-10', 'a run that left its scope is run again after an improvement', 'src/agent.py', ' or output.probe.error_class or left_scope(output):', ' or output.probe.error_class:', 'test_a_run_that_left_its_scope_is_not_run_again'),
    ('I-7', 'a case id that is not text crashes the check of the package', 'src/records.py', '    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):', '    if not CASE_ID.fullmatch(case_id):', 'test_a_case_id_that_is_not_text'),
    ('I-13', 'a file that could not be put leaves a part of itself in the world', 'src/hurm/candidate.py', '                        Path(part).unlink(missing_ok=True)', '                        pass', 'test_a_file_that_could_not_be_put_leaves_no_part'),
    ('I-13', 'one file that cannot be put back stops the rest from being put back', 'src/hurm/candidate.py', '                except OSError as again:\n                    stuck.append(f"{rel} ({again})")', '                except ZeroDivisionError as again:\n                    stuck.append(f"{rel} ({again})")', 'test_a_file_that_cannot_be_put_back_is_named'),
    ('I-10', 'the model\'s own client is started with no limits', 'src/hurm/runtime.py', '{**os.environ, "TMPDIR": scratch}, limits)', '{**os.environ, "TMPDIR": scratch})', 'test_the_models_own_client_is_started_with_its_limits'),
    ('I-12', 'a commit and its text need not be on one line of the notes', 'projects/release-desk/agents/director.yaml', '      text: "- {item.text} ({item.commit})"', '      text: "{item.text}"', 'test_items_whose_texts_changed_places or test_an_item_with_no_text'),
    ('I-12', 'an empty text is in every file', 'src/sate/evaluate.py', '            return bool(plain(wanted)) and any(plain(wanted) in line for line in lines), wanted', '            return any(plain(wanted) in line for line in lines), wanted', 'test_a_text_that_is_empty_is_in_no_file'),
    ('I-12', 'a listed id with more on it counts as listed', 'src/sate/evaluate.py', '(len(a) >= 7 and b.startswith(a)))', '(len(a) >= 7 and (b.startswith(a) or a.startswith(b))))', 'test_a_short_id_with_more_on_it'),
    ('I-12', 'the director\'s check of the commits is dropped', 'projects/release-desk/agents/director.yaml', '      check: listed_by\n      field: items', '      check: fields\n      required: [items]\n      field_was: items', 'test_an_item_changed_on_the_way_up or test_a_commit_id_with_more_on_it'),
    ('I-10', 'a run that changed only what it may not is run again after an improvement', 'src/sate/evaluate.py', '"process", not tried and not (blocked and not candidate.blockers),', '"process", bool(candidate.blockers) or (not tried and not blocked),', 'test_a_run_that_changed_only_what_it_may_not'),
    ('I-10', 'a link inside the world leads to a file the tool leaves out', 'src/hurm/tooluse.py', '        names = (Path(*parts).as_posix(), real.relative_to(root).as_posix())', '        names = (Path(*parts).as_posix(),)', 'test_a_link_inside_the_world'),
    ('I-10', 'a linked folder lists the files the tool leaves out', 'src/hurm/tooluse.py', ' and home in real.parents \\\n                    and self.allows(real.relative_to(home).as_posix()):', ' and home in real.parents:', 'test_a_link_inside_the_world'),
    ('I-10', 'what is hidden inside a folder that is written can be written', 'src/hurm/sandbox.py', '''        lines += [f"({'allow' if kind == 'write' else 'deny'} file-write* (subpath {q(p)}))",''', '''        lines += [f"(allow file-write* (subpath {q(p)}))" if kind == "write" else "",''', 'test_a_folder_hidden_or_shown_inside_one or test_a_command_cannot_write_what_is_hidden'),
    ('I-10', 'a folder named to be hidden and to be written is written', 'src/hurm/sandbox.py', '''    rules = [(p, "write") for p in real(limits.write)] + [(p, "show") for p in real(limits.show)] + \\
            [(p, "hide") for p in real(limits.hide) + (links if how == "seatbelt" else [])]''', '''    rules = [(p, "hide") for p in real(limits.hide) + (links if how == "seatbelt" else [])] + [(p, "show") for p in real(limits.show)] + \\
            [(p, "write") for p in real(limits.write)]''', 'test_a_folder_named_to_be_hidden_and_to_be_written'),
    ('I-10', 'a command on Linux sees every process of the machine', 'src/hurm/sandbox.py', '"--unshare-pid", "--unshare-ipc", ', '', 'test_a_command_on_linux_sees_no_process or test_the_rule_for_the_deeper'),
    ('I-10', 'a package inside the world is shown in a task\'s copy of it', 'src/hurm/runtime.py', '            hidden += [Path(shown) / place for place in self.package_places()]', '            pass', 'test_a_package_inside_the_world_is_hidden'),
    ('I-10', 'a run tool does not say which copy of the world it shows', 'src/hurm/tooluse.py', 'hide=runtime().sealed(ctx.world), show=(ctx.world,))', 'hide=runtime().sealed(), show=(ctx.world,))', 'test_a_command_tool_hides_the_package_in_the_copy'),
    ('I-10', 'a child system\'s commands may read the package of the system above it', 'src/build_agentic_system.py', '    _tell(system, tuple(sorted(tree)))', '    system.hurm.runtime.package_dirs = (package_dir,)', 'test_no_system_of_a_tree_shows'),
    ('I-10', 'a trial copy of a trial copy hides no package', 'src/build_agent.py', '    hurm.runtime.package_dirs = (Path(package_dir).resolve(),)', '    pass', 'test_a_trial_copy_of_a_trial_copy_still_hides'),
    ('I-10', 'the model\'s own client is shown the world', 'src/hurm/runtime.py', '                                    hide=(*self.sealed(), *([self.world] if self.world else [])))', '                                    hide=self.sealed())', 'test_the_models_own_client_is_not_shown_the_world'),
    ('I-13', 'a run that was not delivered stays on record as accepted', 'src/system.py', '                    stuck = improve.not_delivered(held.accepted, output)      # such run of the task says so too', '                    stuck = []', 'test_the_record_of_a_run_that_was_not_delivered'),
    ('I-15', 'work that ends after its sender left is not written down', 'src/hurm/runtime.py', '                if box.get("left"):               # nobody waits for it any more', '                if False:               # nobody waits for it any more', 'test_work_that_ends_after_its_caller_left'),
    ('I-3', 'work that is out loses its budget when the line about it cannot be written', 'src/satec/interaction.py', '            if begun.is_set() or isinstance(stopped, Timeout):   # the work is out', '            if False:   # the work is out', 'test_work_that_is_out_keeps_its_budget'),
    ('I-3', 'a timeout that cannot be written down is not a timeout', 'src/hurm/runtime.py', '            try:\n                self.log("unfinished", {"what": what, "timeout_s": timeout_s})\n            finally:                              # whether', '            if True:\n                self.log("unfinished", {"what": what, "timeout_s": timeout_s})\n            if True:                              # whether', 'test_work_that_is_out_keeps_its_budget'),
    ('I-5', 'a run reports what another spent meanwhile', 'src/interface.py', '            now = run.frame.spent if run.frame is not None else runtime.budget.spent', '            now = runtime.budget.spent', 'test_a_run_reports_what_it_spent_and_not_what_another or test_a_run_that_ends_after_its_task_is_over'),
    ('I-3', 'a sum is refused for a rounding', 'src/hurm/budget.py', '                if most > left + ROUNDING: ', '                if most > left: ', 'test_an_assignment_of_nothing_can_be_sent'),
    ('I-3', 'work is sent with not one attempt left for it', 'src/hurm/budget.py', '                if dimension in self.lines and self.left(dimension) < 1:', '                if False:', 'test_work_is_not_sent_when_there_is_not_one_attempt'),
    ('I-3', 'a look at the ledger does not count what is held', 'src/hurm/budget.py', '                    budget._lines(dimension, where, held(None))', '                    budget._lines(dimension, where)', 'test_a_look_at_the_ledger_counts_what_is_held'),
    ('I-3', 'a model client that exits with an error counts as an answer', 'src/hurm/runtime.py', '        if problem or reply.get("is_error")', '        if reply.get("is_error")', 'test_a_model_client_that_exits_with_an_error'),
    ('I-13', 'a folder made for a change that is taken back stays', 'src/hurm/candidate.py', '                        made.append(folder)', '                        pass', 'test_a_change_taken_back_leaves_no_folder'),
    ('I-13', 'a file that is put back loses its mode', 'src/hurm/candidate.py', '        shutil.copy2(copy, part)\n        os.replace(part, target)', '        target.write_bytes(copy.read_bytes())', 'test_a_file_put_back_is_put_back_as_it_was'),
    ('I-13', 'a file someone changed after the look at the world is written over', 'src/hurm/candidate.py', '                if (digest(target) if target.is_file() else None) != self.before.get(rel):', '                if False:', 'test_a_world_that_changed_under'),
    ('I-13', 'one record that cannot be put right stops the others', 'src/sate/improve.py', '            except Exception as failure:             # this one stays as it was', '            except ZeroDivisionError as failure:             # this one stays as it was', 'test_every_record_of_an_undelivered_run'),
    ('I-13', 'only the run at the door has its record put right', 'src/sate/improve.py', '        held.accepted.append((agent, run.run_id, run.assignment.task_id))', '        held.accepted[:] = [(agent, run.run_id, run.assignment.task_id)]', 'test_every_run_of_the_task_has_its_record_put_right'),
    ('I-12', 'the announcement may name any file as its notes', 'projects/release-desk/agents/director.yaml', "      pattern: '^RELEASE_NOTES[.]draft[.]md\\Z'", "      pattern: '.'", 'test_notes_named_under_another_name'),
    ('I-12', 'a text is looked for across the lines of a file', 'src/sate/evaluate.py', '            return bool(plain(wanted)) and any(plain(wanted) in line for line in lines), wanted', '            return bool(plain(wanted)) and plain(wanted) in plain(text), wanted', 'test_a_line_of_the_notes_is_one_line'),
    ('I-12', 'an item with an empty mark is looked for all the same', 'src/sate/evaluate.py', '            if any(not plain(f) for f in filled):                      # blanks', '            if False:                      # blanks', 'test_a_line_of_the_notes_is_one_line'),
    ('I-12', 'an id that fits two commits names one of them', 'src/sate/evaluate.py', '        invented = [k for k in keys if len(named[k]) != 1] ', '        invented = [k for k in keys if len(named[k]) < 1] ', 'test_one_commit_is_one_item'),
    ('I-12', 'one commit handed in twice under two spellings is two items', 'src/sate/evaluate.py', '        twice = sorted({x for x in hit if hit.count(x) > 1}) ', '        twice = sorted({k for k in keys if keys.count(k) > 1}) ', 'test_one_commit_is_one_item'),
    ('I-10', 'a copy built for one case does not know where the package lies in its world', 'src/build_agent.py', '        _as_here(unit, hurm.runtime.package_dirs, hurm.runtime.package_places(),\n                 (sandbox.state_root(hurm.runtime.dir.parent), *hurm.runtime.states))', '        pass', 'test_a_copy_built_for_one_case_hides or test_a_copy_of_a_child_system_built_for_one_case'),
    ('I-10', 'a case\'s world holds the state of the system it is run for', 'src/hurm/runtime.py', '                        ignore=lambda folder, names: [n for n in names if (Path(folder) / n).resolve() == out])', '                        ignore=None)', 'test_a_copy_built_for_one_case_hides'),
    ('I-10', 'a world that is the package itself is not hidden in a copy', 'src/hurm/runtime.py', 'for p in dirs if p == real or real in p.parents]', 'for p in dirs if real in p.parents]', 'test_a_world_that_is_the_package_itself'),
    ('I-10', 'a command that nothing holds is not written down', 'src/hurm/runtime.py', '            self.log("unheld", {"what": what,', '            dict(unheld={"what": what,', 'test_a_command_started_with_nothing_to_hold_it'),
    ('I-10', 'a link to what is hidden is not hidden', 'src/hurm/sandbox.py', '(links if how == "seatbelt" else [])]', '[]]', 'test_a_link_to_what_is_hidden'),
    ('I-10', 'a name in other letters reaches what a tool leaves out', 'src/hurm/tooluse.py', '        if part not in (".", "") and os.path.lexists(at / part) and _nfc(part) not in map(_nfc, os.listdir(at)):', '        if False:', 'test_a_name_in_other_letters'),
    ('I-10', 'a recorded run played again is shown the package in its copy of the world', 'src/build_agent.py', '        _as_here(system, dirs, places, (sandbox.state_root(state),) if state else ())', '        pass', 'test_a_recorded_run_played_again'),
    ('I-10', 'a recorded run played again is handed the state', 'src/build_agent.py', '                          leave=sandbox.state_root(state) if state else None)', '                          leave=None)', 'test_a_recorded_run_played_again'),
    ('I-12', 'an announcement is put together from what lay in the world, with nobody asked', 'src/satec/orchestrator.py', '    return Check("assignments-accounted", "process", not open_ and not not_asked,', '    return Check("assignments-accounted", "process", not open_,', 'test_an_announcement_is_not_put_together_from_a_draft'),
    ('I-12', 'the director names nobody it has to ask', 'projects/release-desk/agents/director.yaml', 'asks: [notes, qa] ', 'asks: [] ', 'test_an_announcement_is_not_put_together_from_a_draft'),
    ('I-12', 'an orchestrator may name anyone as one it asks', 'src/satec/orchestrator.py', '    if not isinstance(asks, list) or any(to not in reach for to in asks):', '    if False:', 'test_an_orchestrator_names_only_whom_it_can_ask'),
    ('I-13', 'a second run of a task goes on from a copy that did not end accepted', 'src/hurm/candidate.py', '            write_atomic(self.home / "turned-down", output.status) ', '            pass ', 'test_a_second_run_of_a_task_does_not_deliver or test_a_run_that_broke_off_is_not_gone_on_from or test_a_retry_after_an_error_delivers_only'),
    ('I-13', 'a folder that cannot be taken away throws where the world is a link', 'src/hurm/candidate.py', 'Path(os.path.relpath(folder, self.real)).as_posix()', 'folder.relative_to(self.real.resolve()).as_posix()', 'test_a_folder_that_cannot_be_taken_away'),
    ('I-13', 'a candidate copies the state of the tree above it', 'src/hurm/candidate.py', '            state = sandbox.state_root(self.runtime.dir.parent).resolve()', '            state = self.runtime.dir.parent.resolve()', 'test_a_candidate_of_a_child_system_run_alone'),
    ('I-13', 'taking a change back writes over what someone else wrote since', 'src/hurm/candidate.py', '                    if rel != in_hand and now != after.get(rel): ', '                    if False: ', 'test_taking_a_change_back_touches_no_file_but_its_own'),
    ('I-13', 'taking a change back uses a name a file of the world may have', 'src/hurm/candidate.py', '    handle, part = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".back")\n    os.close(handle) ', '    part = str(target.with_name(f".{target.name}.back")); handle = os.close(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)) ', 'test_taking_a_change_back_touches_no_file_but_its_own'),
    ('I-13', 'a file whose mode alone changed is the same file', 'src/hurm/candidate.py', '    return hashlib.sha256(path.read_bytes() + b"\\0mode %o" % (path.stat().st_mode & 0o7777)).hexdigest()', '    return hashlib.sha256(path.read_bytes()).hexdigest()', 'test_a_file_whose_mode_alone_someone_changed'),
    ('I-13', 'the Output a system keeps of a run that was not delivered says accepted', 'src/sate/improve.py', '            agent.interface.hurm.runtime.not_delivered(run_id, output.status, why)', '            pass', 'test_no_output_of_a_task_that_was_not_delivered'),
    ('I-13', 'what a child was accepted for stays on record when the task is turned down', 'src/hurm/candidate.py', '            return f"the task it was part of ended {output.status}"', '            return None', 'test_what_a_child_was_accepted_for'),
    ('I-13', 'a copy that cannot be read at the end throws and leaves the records', 'src/hurm/candidate.py', '        except Exception as failure:               # the copy cannot be read', '        except ZeroDivisionError as failure:               # the copy cannot be read', 'test_a_copy_that_cannot_be_read_when_the_task_ends'),
    ('I-12', 'a part of a line of the notes counts as the line', 'projects/release-desk/agents/director.yaml', '      whole_line: true\n', '', 'test_the_directors_look_at_the_notes_takes_whole_lines'),
    ('I-12', 'whole_line is taken and not looked at', 'src/sate/evaluate.py', '            if c.get("whole_line"): ', '            if False: ', 'test_the_directors_look_at_the_notes_takes_whole_lines'),
    ('I-12', 'the name of the notes file may have a line break after it', 'projects/release-desk/agents/director.yaml', "md\\Z'", "md$'", 'test_the_name_of_the_notes_file_ends_where_it_ends'),
    ('I-12', 'a text of blanks counts as a text', 'src/sate/evaluate.py', '            if any(not plain(f) for f in filled): ', '            if any(_empty(f) for f in filled): ', 'test_a_text_of_blanks_is_empty'),
    ('I-12', 'an item with a line break in it is looked for across lines', 'src/sate/evaluate.py', '            if any("\\n" in f for f in filled): ', '            if False: ', 'test_a_text_of_blanks_is_empty'),
    ('I-12', 'an id that is listed is refused because another begins with it', 'src/sate/evaluate.py', '        named = {k: [k] if k in listed else [x for x in listed if same(k, x)] for k in keys}', '        named = {k: [x for x in listed if same(k, x)] for k in keys}', 'test_an_id_that_is_listed_names_itself'),
    ('I-3', 'a model is called with no money left to pay it', 'src/hurm/runtime.py', '            self.budget.covered("money_usd", where)', '            pass', 'test_a_model_is_not_called_with_no_money_left or test_a_call_is_not_made_after_one_that_went_a_hair'),
    ('I-3', 'a look at the ledger passes what an assignment was given', 'src/hurm/budget.py', '                                given.spent.get(dimension, 0.0) + held(given) > given.limits[dimension] + ROUNDING:\n                            raise HardCap', '                                False:\n                            raise HardCap', 'test_a_look_at_the_ledger_counts_what_an_assignment_was_given'),
    ('I-3', 'a child system is refused for its caller having no attempt left', 'src/satec/interaction.py', '                                     counted=COUNTED if inner else tuple(d for d in COUNTED if d in CARRIED))', '                                     counted=COUNTED)', 'test_a_child_system_is_sent_work_though_its_caller_has_no_attempt_left'),
    ('I-3', 'work given less than one model call is sent', 'src/hurm/budget.py', '                if limits.get(dimension, 1) < 1:', '                if False:', 'test_a_child_is_not_sent_work_it_would_have_to_pay_for'),
    ('I-3', 'work no thread was started for goes on holding its budget', 'src/satec/interaction.py', '            if begun.is_set() or isinstance(stopped, Timeout): ', '            if True: ', 'test_work_no_thread_could_be_started_for or test_an_assignment_that_could_not_be_sent'),
    ('I-10', 'a link named with a stroke at its end is not hidden', 'src/hurm/sandbox.py', '    for part in Path(os.path.abspath(path)).parts[1:]:', '    for part in Path(os.path.abspath(path)).parts[1:] if not str(path).endswith("/") else []:', 'test_a_link_named_with_a_stroke_at_its_end'),
    ('I-10', 'a link on the way to what is hidden is not hidden', 'src/hurm/sandbox.py', '        at = here\n    return found', '        at = here\n    return found[-1:] if os.path.islink(os.path.abspath(path)) else []', 'test_a_link_on_the_way_to_what_is_hidden'),
    ('I-10', 'a file a case gives is written through a link or outside its world', 'src/hurm/runtime.py', '        if not parts or Path(name).is_absolute() or ".." in parts or home not in path.parent.resolve().parents \\\n                and path.parent.resolve() != home:', '        if False:', 'test_the_files_a_case_lays_over_its_world'),
    ('I-10', 'a file a case gives is written through a link the world holds', 'src/hurm/runtime.py', '        if path.is_symlink():                        # a link the world holds', '        if False:                        # a link the world holds', 'test_the_files_a_case_lays_over_its_world'),
    ('I-10', 'a link to a name in other letters leads to what a tool leaves out', 'src/hurm/tooluse.py', '        _as_named(root, real.relative_to(root).parts, rel)       # where it leads', '        pass       # where it leads', 'test_a_link_to_a_name_in_other_letters'),
    ('I-10', 'a name with its accents stored another way is another name', 'src/hurm/tooluse.py', '        rel = _nfc(rel) ', '        rel = rel ', 'test_a_name_with_its_accents_stored_another_way'),
    ('I-10', 'a copy built for one case may read the state of the system it is a copy of', 'src/hurm/runtime.py', '        hidden = [sandbox.state_root(self.dir.parent), *self.states, *self.package_dirs, *sandbox.credentials()]', '        hidden = [sandbox.state_root(self.dir.parent), *self.package_dirs, *sandbox.credentials()]', 'test_a_copy_built_for_one_case_may_not_read_the_state'),
    ('I-10', 'the state and the world may be one folder', 'src/hurm/runtime.py', '        if self.world and self.world.resolve() == sandbox.state_root(Path(state_dir)).resolve():', '        if False:', 'test_the_state_and_the_world_are_not_one_folder'),
    ('I-10', 'a run that left its scope is sent back to revise', 'src/sate/evaluate.py', '        if checks[0].passed is False:                # it left', '        if False:                # it left', 'test_a_worker_that_tries_every_limit'),
    ('I-10', 'a change no write tool takes is not a try outside the scope', 'src/sate/act.py', '        if refused:                                  # a change no write tool takes', '        if False:                                  # a change no write tool takes', 'test_a_change_no_write_tool_takes'),
    ('I-13', 'an agent run hands in files that were not written', 'src/sate/act.py', 'Candidate(artifact={"files": {n: files[n] for n in written}, ', 'Candidate(artifact={"files": files, ', 'test_the_files_an_agent_run_hands_in'),
    ('I-9', 'a cached calibration keeps the threshold it was measured against', 'src/satec/evaluator.py', '                    "calibrated": record["agreement"] >= spec["min_agreement"]}', '                    "calibrated": record["calibrated"]}', 'test_i9_a_cached_calibration'),
    ('I-9', 'a calibration holds for another model under the same name', 'src/satec/evaluator.py', '    stamp = fingerprint([agent.recreate.spec, served, reads, references, live])', '    stamp = fingerprint([agent.recreate.spec, reads, references, live])', 'test_i9_a_cached_calibration'),
    ('I-13', 'a file the agent run deleted goes unnamed', 'src/sate/act.py', '        outside = outside + removed\n', '        outside, said = outside, said[:len(outside)]\n', 'test_a_deleted_file_is_named'),
    ('I-13', 'a state file is written in place', 'src/records.py', '        os.replace(tmp, path)\n', '        path.write_text(Path(tmp).read_text()[:1]); Path(tmp).unlink()\n', 'test_a_state_file_is_written_whole'),
    ('I-15', 'a write past its timeout is reported as not done', 'src/interface.py', '            call.outcome = "unknown" if tool.mode in ("act", "delegate") else "timeout"', '            call.outcome = "timeout"', 'test_i15_a_write_past_its_timeout'),
    ('I-17', 'a question put without waiting goes to every holder at once', 'src/hurm/human.py', '        if not wait and not over_cap:\n            targets = targets[:1]\n', '', 'test_a_question_put_without_waiting'),
    ('I-10', 'an agent run that changed files outside its scope still passes', 'src/sate/evaluate.py', '"process", not tried and not (blocked and not candidate.blockers),', '"process", not (blocked and not candidate.blockers),', 'test_a_change_outside_the_write_scope_does_not_come_back'),
    ('I-3', 'an agent run is started with no money left to pay it', 'src/sate/act.py', '            runtime.budget.covered("money_usd", f"{agent.name}.agent_run")', '            pass', 'test_an_agent_run_is_not_started_with_no_money_left'),
    ('I-3', 'past the hard cap nobody is asked to widen', 'src/hurm/budget.py', '                self._ask_past_the_cap(dimension, where)\n                raise HardCap(f"{dimension} hard cap', '                raise HardCap(f"{dimension} hard cap', 'test_past_the_hard_cap_the_work_stops'),
    ('I-3', 'with nothing left the call is not made and nobody is asked', 'src/hurm/budget.py', '                    self._ask_past_the_cap(dimension, where)', '                    pass', 'test_an_agent_run_is_not_started_with_no_money_left'),
    ('I-2', 'a package is read whatever its scripts are', 'src/package.py', '        elif sha256(path.read_bytes()) != t["sha256"]:', '        elif False:', 'test_a_script_that_is_not_what_the_owner_read'),
    ('I-2', 'a file in oracles/ that no tool names is let in', 'src/package.py', '        if rel not in named:', '        if False:', 'test_a_script_that_is_not_what_the_owner_read'),
    ('I-2', 'a script that changed on disk is run all the same', 'src/interface.py', '        if tool.kind == "script" and hurm.tooluse.home is not None and (why := tampered(tool, hurm.tooluse.home)):', '        if False:', 'test_a_script_changed_on_disk or test_a_worker_that_goes_for_the_oracle_is_held_by_the_scope'),
    ('I-2', 'a write tool writes into the package', 'src/interface.py', '        if tool.kind == "write_file" and protected(hurm.runtime, args.get("path")):', '        if False:', 'test_a_write_tool_does_not_write_into_the_package'),
    ('I-2', 'an agent run hands back a file of the package', 'src/sate/act.py', '        mine = sorted(n for n in changed if protected(runtime, n)) ', '        mine = [] ', 'test_a_worker_that_goes_for_the_oracle_is_held_by_the_scope or test_a_write_tool_does_not_write_into_the_package'),
    ('I-2', 'a proposal against the criteria is refused and nobody is asked', 'src/sate/improve.py', '        hurm.human.freeze({"proposal": proposal.id,', '        dict({"proposal": proposal.id,', 'test_a_change_to_the_protected_criteria_freezes'),
    ('I-10', 'a package script is run with the world and the package open to it', 'src/hurm/tooluse.py', 'limits = sandbox.Limits(write=(Path(scratch),), hide=runtime().sealed(ctx.world), show=(ctx.world, Path(home)))', 'limits = sandbox.Limits(write=(Path(scratch), ctx.world, Path(home)))', 'test_a_script_runs_from_what_was_read'),
    ('I-12', 'an oracle that fails passes', 'src/sate/evaluate.py', '        if got.get("exit"):\n            return False, {**seen, "problem": got.get("problem", "the oracle failed")}', '        if False:\n            return False, {**seen, "problem": got.get("problem", "the oracle failed")}', 'test_an_answer_swapped_on_the_way_up or test_the_oracle_judges'),
    ('I-12', 'the director does not compare what it forwards with what came back', 'projects/release-desk/agents/director.yaml', '    - id: forwarded-as-returned\n      object: outcome\n      check: oracle\n      tool: check.forwarded\n', '', 'test_an_answer_swapped_on_the_way_up'),
    ('I-12', 'bug-fix judges by the copy of the check in its world', 'projects/bug-fix/tooluse.yaml', '    kind: script\n    script: oracles/check.py\n    sha256: 3026601fd6e93fed1887955f0d391b1d9a7e86e7e449505e2ed86e0559f50b65\n    argv: [python3, "{script}", "{file}"]', '    kind: run\n    argv: [python3, "{file}"]', 'test_the_oracle_judges'),
    ('I-17', 'the adoption waits for a human inside the run', 'src/sate/improve.py', '        wait=False)', '        wait=True)', 'test_a_failure_is_fixed_in_a_candidate'),
    ('I-17', 'a later answer adopts the candidate whatever it says', 'src/system.py', '                if decision.choice == "approve" and promoted: ', '                if promoted: ', 'test_a_rejected_candidate_is_not_adopted'),
    ('I-17', 'a candidate changed since the human was asked is adopted', 'src/sate/improve.py', '        if now != fix.get("candidate_digest"):', '        if False:', 'test_a_candidate_and_its_question_rewritten_together'),
    ('I-17', 'the digest of a candidate leaves out its package and its diff', 'src/sate/improve.py', '    for path in sorted(p for p in at.rglob("*") if p.is_file()):', '    for path in sorted(p for p in at.glob("proposal.json") if p.is_file()):', 'test_a_candidate_package_changed_since'),
    ('I-17', 'a question that shows another change authorizes the one promoted', 'src/sate/improve.py', '        elif asked.get("candidate_digest") != now or any(shown.get(k) != change.get(k) for k in ("source", "name", "text")):', '        elif False:', 'test_a_question_rewritten_since_it_was_put'),
    ('I-17', 'an approval for another change is refused and nobody is told', 'src/sate/improve.py', '        hurm.runtime.log("blocked", {"candidate": str(at), "protected": True, "problem": problem})', '        pass', 'test_what_is_adopted_is_what_the_human_was_asked_about'),
    ('I-17', 'the question does not name what it asks about', 'src/sate/improve.py', '"report": report, "candidate": promoted, "candidate_digest": digest}', '"report": report, "candidate": promoted}', 'test_the_question_names_the_digest or test_an_answer_that_comes_later_adopts'),
    ('I-17', 'a change to the protected criteria is tried out before it is refused', 'src/satec/evolver.py', '    if a["source"] in hurm.human.protected:          # the definition of better is not tried out by what it measures', '    if False:          # the definition of better is not tried out by what it measures', 'test_a_change_to_the_protected_criteria_is_not_tried'),
    ('I-10', 'a script tool reuses the run workspace as HOME and TMPDIR across calls', 'src/hurm/tooluse.py', 'env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": scratch,\n                   "TMPDIR": scratch, "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",\n                   "PYTHONNOUSERSITE": "1"}', 'env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(ctx.workspace),\n                   "TMPDIR": str(ctx.workspace), "LC_ALL": "C", "PYTHONDONTWRITEBYTECODE": "1",\n                   "PYTHONNOUSERSITE": "1"}', 'test_a_script_call_gets_its_own_disposable_home_and_tmpdir'),
    ('I-10', 'a script tool lets calls write to the shared run workspace', 'src/hurm/tooluse.py', 'write=(Path(scratch),), hide=runtime().sealed(ctx.world)', 'write=(ctx.workspace,), hide=runtime().sealed(ctx.world)', 'test_a_script_call_gets_its_own_disposable_home_and_tmpdir'),
    ('I-10', 'a script tool leaves Python user site-packages enabled', 'src/hurm/tooluse.py', '"PYTHONNOUSERSITE": "1"', '"PYTHONNOUSERSITE": ""', 'test_a_script_call_disables_python_user_site_packages'),
    ('I-12', 'bug-fix oracle imports candidate code into its own process', 'projects/bug-fix/oracles/check.py', 'results = _call(module, fn, inputs)', 'import importlib; sys.path.insert(0, "src"); fn_obj = getattr(importlib.import_module(module), fn); results = [fn_obj(*a) for a in inputs]', 'test_bug_fix_oracle_isolates_candidate_code_in_a_subprocess'),
    ('I-12', 'forwarded oracle compares against the first accepted return instead of the latest', 'projects/release-desk/oracles/forwarded.py', '    back[r.get("to")] = r.get("artifact")', '    back.setdefault(r.get("to"), r.get("artifact"))', 'test_forwarded_oracle_compares_against_the_latest_accepted_return'),
    ('I-2', 'an oracles/ folder that is itself a symlink is accepted', 'src/package.py', '        if folder.is_symlink():\n            return [f"{name}/: a link is not a folder of the package"]', '        if False:\n            return [f"{name}/: a link is not a folder of the package"]', 'test_an_oracles_folder_or_parent_dir_that_is_a_symlink_is_refused'),
    ('I-2', 'an intermediate symlink folder under oracles/ is accepted', 'src/package.py', '        if at.is_symlink():\n            return None', '        if False:\n            return None', 'test_an_oracles_folder_or_parent_dir_that_is_a_symlink_is_refused'),
    ('I-2', 'a script path with redundant dot segments is accepted', 'src/hurm/tooluse.py', '            or "\\\\" in script or any(p in ("", ".", "..") for p in parts):', '            or "\\\\" in script or ".." in parts:', 'test_two_tools_naming_the_same_script_under_different_spellings_are_refused'),
    ('I-2', 'two script tools naming the same script with different case are accepted', 'src/package.py', '        if folded in by_fold and by_fold[folded] != rel:', '        if False:', 'test_two_tools_naming_the_same_script_under_different_spellings_are_refused'),
    ('I-12', 'the oracle of bug-fix asks only what the worker can see', 'projects/bug-fix/oracles/check.py', 'cases = cases + HIDDEN[sys.argv[1]]', 'cases = cases + []', 'test_a_fix_that_answers_only_what_the_worker_could_see or test_a_candidate_that_writes_its_own_results'),
    ("I-2", "a link gives a package file a writable name", "src/interface.py",
     "    paths = (path, Path(realpath(path)))", "    paths = (path,)",
     "test_agent_run_refuses_a_package_alias or test_a_protected_write_stops_act"),
    ("I-2", "a different Unicode spelling gives a package file a writable name", "src/interface.py",
     '    return any(Path(normalize("NFC", str(path))).is_relative_to(Path(normalize("NFC", str(place))))',
     "    return any(path.is_relative_to(place)",
     "test_package_aliases_and_unicode_are_protected"),
    ("I-2", "delivery can replace or delete a package file", "src/hurm/candidate.py",
     "        if package_files:", "        if False:",
     "test_delivery_refuses_package_changes"),
    ("I-2", "Act continues after a protected write is blocked", "src/interface.py",
     '            raise HumanStop(f"{self.agent}: {args[\'path\']} is in the package;',
     '            raise BadCall(f"{self.agent}: {args[\'path\']} is in the package;',
     "test_a_protected_write_stops_act"),
    ("I-2", "a changed script runs after it was read", "src/interface.py",
     '        if tool.kind == "script" and hurm.tooluse.home is not None and (why := tampered(tool, hurm.tooluse.home)):',
     "        if False:", "test_a_script_changed_on_disk"),
    ("I-2", "a changed script is checked twice", "src/interface.py",
     '        if tool.kind == "script" and hurm.tooluse.home is not None and (why := tampered(tool, hurm.tooluse.home)):',
     '        if tool.kind == "script" and hurm.tooluse.home is not None and (why := tampered(tool, hurm.tooluse.home)):\n'
     "            why = tampered(tool, hurm.tooluse.home)", "test_a_tampered_script_is_checked_once"),
    ("I-6", "Act can see and call the oracle that judges its work", "src/sate/act.py",
     '        by += [c["tool"] for c in agent.evaluate.spec["criteria"] if c.get("check") == "oracle"]',
     "", "test_oracle_is_hidden_and_refused_in_act"),
    ("I-17", "a freeze only records the question in the log", "src/hurm/human.py",
     '        self._put(point, targets[0], {**question, "choices": list(CHOICES[point])})',
     "", "test_freeze_puts_an_answerable_question"),
    ("I-17", "a freeze opens more questions than the daily cap allows", "src/hurm/human.py",
     ' or self._count(point) >= self.points[point]["daily_cap"]', "",
     "test_freeze_puts_an_answerable_question"),
    ('I-2', 'a script of a package lies anywhere in it', 'src/hurm/tooluse.py', '    if not isinstance(script, str) or len(parts) < 2 or parts[0] not in SCRIPTS \\', '    if not isinstance(script, str) or len(parts) < 2 \\', 'test_a_script_lies_in_oracles_or_in_tools_and_nowhere_else or test_a_script_tool_says_where_its_script_is'),
    ('I-2', 'a check judges by a script the builder may change', 'src/sate/evaluate.py', '        elif tools[c["tool"]]["kind"] == "script" and not str(tools[c["tool"]].get("script")).startswith("oracles/"):', '        elif False:', 'test_no_check_judges_by_a_script_in_tools'),
    ('I-2', 'a file in tools/ that no tool names is let in', 'src/package.py', '    for folder in (Path(package_dir) / name for name in SCRIPTS):', '    for folder in (Path(package_dir) / name for name in SCRIPTS[:1]):', 'test_what_lies_in_tools_is_named_and_is_what_its_digest_says'),
    ('I-2', 'a tools/ folder that is a link is read through', 'src/package.py', '    for name in SCRIPTS:\n        folder = package_dir / name\n        if folder.is_symlink():', '    for name in SCRIPTS[:1]:\n        folder = package_dir / name\n        if folder.is_symlink():', 'test_what_lies_in_tools_is_named_and_is_what_its_digest_says'),
    ('I-12', 'the oracle of queue-desk takes a merge nobody confirmed for a met requirement', 'projects/queue-desk/oracles/holds.py', '        elif any(not (n["merged"] and n["confirmed"]) for n in needs):', '        elif any(not n["merged"] for n in needs):', 'test_the_rules_on_a_small_queue'),
    ('I-12', 'the oracle of queue-desk lets an answer leave a conflict out', 'projects/queue-desk/oracles/holds.py', '    if set(real) - seen:', '    if False:', 'test_what_the_oracle_refuses'),
    ('I-12', 'the oracle of queue-desk never finds checks stale', 'projects/queue-desk/oracles/holds.py', '        return [p for p in pr["paths"] if file_at(state_dir, pr["checked_on"], p) != file_at(state_dir, main, p)]', '        return []', 'test_the_rules_on_a_small_queue'),
    ('I-12', 'the oracle of queue-desk takes any regions for a conflict', 'projects/queue-desk/oracles/holds.py', '        elif not ok or not all(any(overlap(r, g) for g in given) for r in real[key]) \\', '        elif not ok or False \\', 'test_what_the_oracle_refuses'),
    ('I-12', 'the oracle of queue-desk puts a pull request with a red check up for review', 'projects/queue-desk/oracles/holds.py', '        elif pr and (not pr["checks"] or any(c != "SUCCESS" for c in pr["checks"])):', '        elif False:', 'test_the_rules_at_their_edges'),
]


def copy_suite(folder):
    for part in ("src", "projects", "tests", "bench", "tools"):       # what the tests read or run
        shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__"))


def pytest_run(folder, *args):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--color=no", "-p", "no:cacheprovider", *args],
        cwd=folder, capture_output=True, text=True, timeout=300,
    )


def summary_lines(output):
    lines = output.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip("= ") == "short test summary info":
            return lines[index + 1:]
    return []


def run(only=None):
    chosen = [b for b in BREAKS if only is None or b[0] == only]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        copy_suite(folder)
        baseline = pytest_run(folder, "-rp", "tests")
    if baseline.returncode != 0:
        print("Baseline pytest run failed.", file=sys.stderr)
        print(baseline.stdout + baseline.stderr, file=sys.stderr, end="")
        return 1

    passed = [line.removeprefix("PASSED ") for line in summary_lines(baseline.stdout)
              if line.startswith("PASSED ")]
    if not passed:
        print("Baseline pytest run reported no passing tests.", file=sys.stderr)
        return 1

    missed = []
    for invariant, what, file, find, put, tests in chosen:
        prefixes = tuple(tests.split(" or "))
        nodes = [node for node in passed
                 if node.split("[", 1)[0].rsplit("::", 1)[-1].startswith(prefixes)]
        if not nodes:
            print(f"  MISS {invariant}  {what}: no passing baseline test matches {tests}")
            missed.append(what)
            continue
        source = (ROOT / file).read_text()
        if source.count(find) != 1:
            print(f"  ??   {invariant}  {what}: the text to break is in {file} {source.count(find)} times, not once")
            missed.append(what)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            copy_suite(folder)
            (folder / file).write_text(source.replace(find, put))
            done = pytest_run(folder, "-rfE", *nodes)
        last = (done.stdout.strip().splitlines() or done.stderr.strip().splitlines() or ["no output"])[-1]
        failures = [line for line in summary_lines(done.stdout) if line.startswith("FAILED ")]
        if done.returncode == 1 and any(
            line == f"FAILED {node}" or line.startswith(f"FAILED {node} - ")
            for line in failures for node in nodes
        ):
            print(f"  ok   {invariant}  {what}: {last}")
        else:
            print(f"  MISS {invariant}  {what}: {last}")
            missed.append(what)
    seen = {b[0] for b in chosen}
    print(f"{len(chosen) - len(missed)} of {len(chosen)} breaks are caught, across {len(seen)} invariants")
    return 1 if missed or not chosen else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1] if len(sys.argv) > 1 else None))
