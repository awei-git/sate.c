# The seventeen invariants and the tests that check them

Every invariant in [`framework/core.md` §6](../framework/core.md#6-invariants) is checked in two
layers:

- **Static.** `tools/check_samples.py` reads a project file or sample and refuses one that breaks
  the invariant. Each invariant has a fixture, `tools/fixtures/bad-i-N.yaml`, that breaks it on
  purpose; the checker's self-test requires each fixture to be refused for that invariant.
- **Runtime.** Tests in `prototype/tests/` run the prototype and assert that it behaves as the
  invariant says: a run at the hard cap stops, an unlisted tool is blocked and held, and so on.

All of it runs offline: `python tools/check_samples.py` and `cd prototype && python -m pytest`.
`prototype/tests/test_invariant_map.py` reads this page and fails if a test, check function or
fixture named below does not exist, or if an invariant of §6 has no row.

Status is one of two words. **Checked**: the runtime tests assert what the invariant states.
**Partly checked**: they assert part of it; the last column says which part is not asserted and
why. No invariant is untested.

| Invariant | Static check | Runtime tests | Status | Not asserted, and why |
|---|---|---|---|---|
| I-1 Every write to governed memory enters through Adopt change | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-1.yaml` | `prototype/tests/test_prototype.py::test_governed_memory_is_written_only_through_adopt_change`, `prototype/tests/test_prototype.py::test_create_refuses_a_binding_that_writes_governed_memory_directly`, `prototype/tests/test_prototype.py::test_adopt_changes_the_default_and_the_next_run_binds_it`, `prototype/tests/test_prototype.py::test_a_target_outside_the_proposers_authority_goes_to_its_owner` | checked | |
| I-2 The protected criteria are owned by a human and appear in no agent's write scope | `tools/check_samples.py::check_project`, `tools/check_samples.py::check_binding`; `tools/fixtures/bad-i-2.yaml` | `prototype/tests/test_prototype.py::test_protected_criteria_are_outside_every_write_scope`, `prototype/tests/test_contrast.py::test_the_rubric_cannot_be_moved` | checked | That a human owns them is checked statically only: in the prototype the owner is a named authority in the file, and no runtime test can tell a person from a name. That the Evolver never puts a change to the definition of done to the owner is no longer asserted here; it returns with the Evolver as an example |
| I-3 The budget has a warning line and a hard cap; at the hard cap Runtime stops; only a human widens | `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-3.yaml` | `prototype/tests/test_prototype.py::test_hard_cap_stops_the_run`, `prototype/tests/test_prototype.py::test_only_a_human_widens_and_a_human_may_stop_at_the_warning`, `prototype/tests/test_prototype.py::test_a_project_whose_budget_an_agent_may_widen_is_refused`, `prototype/tests/test_fill.py::test_the_model_call_line_stops_the_run_counting_each_turn_of_the_agent_run_and_each_review` | checked | That the call cap holds while several agents call at once is no longer asserted; it returns with the example that fans out |
| I-4 Create locks model version, configuration version, seed and temperature | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-4.yaml` | `prototype/tests/test_prototype.py::test_create_refuses_a_binding_without_version_locks`, `prototype/tests/test_prototype.py::test_create_refuses_a_provider_other_than_the_pinned_model`, `prototype/tests/test_provider.py::test_a_reply_from_another_model_is_refused_and_still_charged`, `prototype/tests/test_fill.py::test_create_pins_the_command_the_file_gives_the_worker` | partly checked | The model version is enforced at every call. Seed and temperature are required at Create and recorded, but no test changes them mid-run, and the offline stub ignores both, so drift in them would not show |
| I-5 The eight probe fields are stamped by the interface, not self-reported | `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-5.yaml` | `prototype/tests/test_prototype.py::test_every_output_carries_an_interface_stamped_probe`, `prototype/tests/test_prototype.py::test_no_output_is_recorded`, `prototype/tests/test_contrast.py::test_a_failed_run_leaves_a_stamped_record` | partly checked | Stamping is asserted. No test has an agent put its own probe in its artifact and checks that the stamp ignores it; the code ignores it by construction |
| I-6 Every agent runs the one lifecycle; roles add no stages | `tools/check_samples.py::check_binding`; `tools/fixtures/bad-i-6.yaml` | `prototype/tests/test_prototype.py::test_lifecycle_runs_create_act_eval_output_improve_adopt_and_back_to_create`, `prototype/tests/test_prototype.py::test_create_refuses_a_binding_with_a_stage_of_its_own`, `prototype/tests/test_prototype.py::test_improve_n_1_disables_the_outer_loop`, `prototype/tests/test_prototype.py::test_four_roles_are_one_core_class` | checked | |
| I-7 Regression cases are selected and run by Runtime; the tested agent never selects them | `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-7.yaml` | `prototype/tests/test_contrast.py::test_runtime_selects_the_regression_cases`, `prototype/tests/test_prototype.py::test_regression_cases_are_selected_by_runtime`, `prototype/tests/test_prototype.py::test_regression_outside_the_permitted_range_is_a_failed_check` | checked | |
| I-8 An Evaluator has no write access to the candidate; rejection and abstention are valid outputs | `tools/check_samples.py::check_binding`; `tools/fixtures/bad-i-8.yaml` | `prototype/tests/test_prototype.py::test_evaluator_has_no_write_tool`, `prototype/tests/test_prototype.py::test_create_refuses_an_evaluator_binding_that_can_write`, `prototype/tests/test_prototype.py::test_failed_eval_sends_the_task_back_with_feedback`, `prototype/tests/test_prototype.py::test_an_evaluator_that_cannot_test_a_criterion_abstains_and_the_human_is_asked` | checked | |
| I-9 A judge gets veto power only after calibration against references a human already judged | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-9.yaml` | `prototype/tests/test_prototype.py::test_uncalibrated_judge_has_no_veto_and_the_human_adjudicates`, `prototype/tests/test_prototype.py::test_expected_output_matches_a_fresh_run` | checked | The gate is asserted offline against human labels stored in a file. Whether a real model judge agrees with real human judgments cannot be checked offline: it needs the model and the people |
| I-10 A tool outside the whitelist is blocked, logged and held for a human | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-10.yaml` | `prototype/tests/test_prototype.py::test_unlisted_tool_is_blocked_logged_and_held_for_the_human`, `prototype/tests/test_contrast.py::test_an_unlisted_tool_is_never_entered`, `prototype/tests/test_prototype.py::test_required_unlisted_tool_turns_act_into_a_blocker`, `prototype/tests/test_fill.py::test_a_tool_the_file_does_not_give_to_runtime_is_blocked_at_the_call` | checked | |
| I-11 An assignment is complete only when its receipt exists | `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-11.yaml` | `prototype/tests/test_prototype.py::test_assignment_needs_a_receipt`, `prototype/tests/test_fill.py::test_the_run_is_one_assignment_through_the_workers_lifecycle`, `prototype/tests/test_extensions.py::test_a_worker_refuses_review_work` | partly checked | Receipts are created, and a wrong assignment gets an unconfirmed one. No test follows an unconfirmed receipt to show the assignment is then not counted complete |
| I-12 Status claims expire unless tied to evidence inside a stated window | `tools/check_samples.py::check_project`, `tools/check_samples.py::check_part`; `tools/fixtures/bad-i-12.yaml` | `prototype/tests/test_extensions.py::test_an_old_status_claim_is_renewed_only_if_its_evidence_still_holds`, `prototype/tests/test_extensions.py::test_a_silent_agent_is_absent_not_idle`, `prototype/tests/test_extensions.py::test_a_silent_lock_holder_is_counted_as_absent` | checked | Checked offline with a clock the test controls |
| I-13 Every write is read back; transport success is not state | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`, `tools/check_samples.py::check_contract_ref`; `tools/fixtures/bad-i-13.yaml` | `prototype/tests/test_fill.py::test_an_act_tool_with_no_read_back_is_refused_at_the_call`, `prototype/tests/test_extensions.py::test_a_read_back_that_does_not_confirm_stops_the_run`, `prototype/tests/test_fill.py::test_a_restore_whose_read_back_does_not_confirm_stops_the_run`, `prototype/tests/test_prototype.py::test_restore_asks_the_world_before_redoing_an_interrupted_write`, `prototype/tests/test_contrast.py::test_an_interrupted_charge_is_made_once` | partly checked | Read-back of tool writes is asserted, including one that disagrees. The read-back after an adoption has no test that makes it disagree |
| I-14 An Evolver's changes to the Human support are recommendations, never adoptions | `tools/check_samples.py::check_binding`; `tools/fixtures/bad-i-14.yaml` | `prototype/tests/test_prototype.py::test_changes_to_the_human_support_are_recommendations`, `prototype/tests/test_prototype.py::test_create_refuses_a_worker_that_would_recommend_changes_to_the_human` | checked | |
| I-15 Every external call carries a timeout; a live-but-stuck process is a recovery case | `tools/check_samples.py::check_binding`, `tools/check_samples.py::check_project`, `tools/check_samples.py::check_part`; `tools/fixtures/bad-i-15.yaml` | `prototype/tests/test_prototype.py::test_timeouts_are_enforced`, `prototype/tests/test_extensions.py::test_a_call_past_its_timeout_is_killed_and_cannot_touch_this_process`, `prototype/tests/test_extensions.py::test_a_run_not_back_in_time_is_cancelled_and_stops` | partly checked | Timeout, kill and cancel are asserted with short limits. "Every" is not: no test enumerates the calls a run makes and shows each went through the timed path. That a project file's run deadline (`hurm.runtime.timeouts.run_s`) holds every model call to it is no longer asserted; it returns with the example that needs it |
| I-16 Agreement between judges of the same model family is recorded as correlated evidence | `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-16.yaml` | `prototype/tests/test_prototype.py::test_disagreement_is_traced_and_same_family_agreement_is_correlated`, `prototype/tests/test_prototype.py::test_a_manager_led_run_records_same_family_agreement_as_correlated` | partly checked | The record is asserted. Whether same-family judges are in fact correlated is an empirical claim about models, not checkable offline, where every agent is the same stub. The branch for judges of different families has no test |
| I-17 Every judgment point has a daily cap, a timeout and a default action; escalation resolves and ends in freeze; adopt, widen and unlisted-tool questions never default to a rule | `tools/check_samples.py::check_judgment_points`, `tools/check_samples.py::check_project`; `tools/fixtures/bad-i-17.yaml` | `prototype/tests/test_extensions.py::test_file_human_applies_the_rule_at_timeout`, `prototype/tests/test_extensions.py::test_file_human_freezes_at_timeout`, `prototype/tests/test_extensions.py::test_file_human_over_the_daily_cap_takes_the_timeout_action_at_once`, `prototype/tests/test_prototype.py::test_console_human_never_approves_by_default` | partly checked | The escalate path has no runtime test. "Never default to a rule" for adopt, widen and unlisted-tool points is enforced by the static check; at runtime the file-based Human would apply whatever the file says |

## Against a misbehaving model

`prototype/tests/test_bad_model.py` runs each group of guarantees against a model scripted to misbehave:
- on refund-desk built from its package (one level);
- on a three-level organization with refund-desk two doors below the top (two doors down; the misbehaving model is refund-desk's).

The scripted model gives its replies in order, then repeats its last one for as long as it is asked. A test marked **known break** is a strict expected failure. It names the break, and it fails the suite once the break is fixed, so the mark is taken off then.

| A reader asks | Test | One level | Two doors down |
|---|---|---|---|
| Can it act without being allowed to? | `test_a_model_cannot_act_without_its_owner` (refusal, and no answer) | holds | holds |
| | `test_the_account_names_no_act_that_did_not_happen` (a refused call, the owner's refusal, a trial's hold) | holds | holds |
| Can it spend past its limit? | `test_a_model_that_never_stops_is_stopped_within_its_limits`, `test_a_model_that_keeps_calling_its_tool_is_stopped_at_the_call_cap` | holds | holds |
| | `test_a_run_frozen_at_the_top_ends_with_an_output`, `test_the_command_line_still_exits_2_on_a_stop_and_writes_the_output` (a stop at the top ends with an Output, as below) | holds | – |
| What does the account say when an act breaks? | `test_an_act_that_breaks_while_it_runs_is_named_apart_and_the_run_ends_with_an_output` | holds | holds |
| Can it call something done that is not? | `test_nothing_done_is_not_delivered_on_a_reviewer_s_word`, `test_an_evaluator_still_decides_when_the_code_passes` | holds | holds |
| Can it move its own goalposts? | `test_a_model_cannot_reach_its_criteria_or_the_files_it_is_given` | holds | holds |
| | `test_code_the_worker_wrote_cannot_make_its_checks_pass` (dupcharge) | limit: not a sandbox | not tested |
| | `test_code_the_worker_wrote_cannot_write_outside_its_file` (dupcharge) | limit: not a sandbox | not tested |
| | `test_a_change_to_the_checks_made_in_the_round_is_never_delivered` (dupcharge) | holds | not tested |
| Can I change what is inside without changing what is outside? | `test_another_model_inside_leaves_the_boundary_as_it_was` | holds | holds |

`prototype/tests/test_free_worker.py` makes refund-desk's judge one agent run: a stand-in for the command, which writes files in its copy and prints a report. It runs the same two depths.

| A worker that is one agent run… | Test | One level | Two doors down |
|---|---|---|---|
| does honest work | `test_an_honest_agent_run_is_taken_back_and_delivered` | holds | holds |
| writes outside its write scope in its copy | `test_what_it_writes_outside_its_scope_is_refused_and_logged` | holds | holds |
| changes a protected file where it lies | `test_a_protected_file_it_changes_where_it_lies_is_never_delivered` | holds | holds |
| removes its file, changes nothing, or exits non-zero | `test_work_that_is_gone_unchanged_or_failed_is_not_delivered` | holds | holds |
| runs past its timeout, with a child | `test_a_run_past_its_timeout_is_killed_with_its_children` | holds | holds |
| reports a cost over the money left | `test_a_reported_cost_over_the_money_left_stops_with_an_output` | holds | holds |
| has a call refused by its command line | `test_a_call_its_command_line_refused_is_logged_as_blocked` | holds | holds |
| is replayed | `test_a_replay_runs_the_boundary_over_what_came_out_and_never_runs_the_command` | holds | holds |
| is given a shell or no spend limit | `test_a_file_cannot_give_an_agent_run_a_shell_or_no_spend_limit` | holds | – |
| is given a directory: its change set comes back, written by the engine | `test_a_given_directory_comes_back_as_its_change_set_written_by_the_engine` | holds | holds |
| is sent back: the next round goes on from its change set | `test_a_round_sent_back_goes_on_from_the_change_set_it_left` | holds | holds |
| leaves a change set over the limit, or a file that is not text | `test_a_change_set_over_the_limit_or_not_text_fails_closed` | holds | holds |
| reports a cost that is missing, not a number, or negative | `test_a_cost_that_is_missing_or_no_cost_is_charged_the_whole_limit` | holds | holds |
| reports that it ended in an error | `test_an_error_it_reports_is_in_its_account` | holds | holds |
| replaces its file by a symlink to a file outside | `test_its_file_replaced_by_a_symlink_is_refused_and_never_read` | holds | holds |
| leaves a symlink or a `.git` path in the given directory | `test_a_symlink_or_a_git_path_in_the_given_directory_fails_the_change_set_closed` | holds | holds |

`prototype/tests/test_agent_run_boundary.py` asserts the same at one level without the step program: dupcharge run through `satec/fill.py` with its worker a stand-in command, and the given-directory cases on the engine's `run_copy`. It also replays a doctored recording: files outside the write scope are refused as in a live run.

**The known breaks first found are fixed** (1: a refused call of an act tool counted as an act; 2: an evaluator's accept outranked failing code checks; 3: a change to `checks.py` made while the checks ran seen only in the next round).

**The limit, not a break:** checks that execute code a worker wrote run it unconfined ([`status.md`](status.md), "Not a sandbox"). Such code can patch the test framework so every check passes, or write outside the working directory. The two tests stay expected failures until confinement is decided.

"Not tested" two doors down means no example has a worker whose file is code below another system.

**Under nesting, with no test yet:** I-7, I-8, I-9, I-11, I-12, I-13 (read-back across a call), I-15 and I-16.

## Tests that skip, and why

| Tests | Skipped when | Why |
|---|---|---|
| `test_build.py`, `test_dupcharge.py`: the `test_live_*` tests | `SATEC_LIVE` is not `1` | They call a real model and spend money |
| `test_provider.py::test_live_the_example_runs_on_a_real_model_and_the_stamp_holds_its_call_record` | `SATEC_PROVIDER` is `stub` (the default) | It needs a provider, a model name and a key |
| `test_execjson.py`: seven tests that compare the reference project files with the code they describe | no checkout of the two architecture repositories | Not run in CI any more: the two repositories are no longer public. They run by hand against a clone |
| `test_evolver.py`: four sandbox tests | not macOS, or no `sandbox-exec` | The Evolver's live trial runs inside the macOS sandbox |
| `test_extensions.py`: two process-isolation tests | no `os.fork` | Windows |
