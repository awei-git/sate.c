"""The judge of case 4: a clean run is kept, and each way of going wrong is caught by its rule.

A run here is the real driver (`bench/case4/drive.py`) on a scripted system that has no model
(`tests/case4_fixtures/fake_system.py`), with one thing switched wrong at a time.
"""
import json
import shutil
import subprocess
import sys

import pytest
from case4_fixtures import desk
from conftest import ROOT

from bench.case3 import judge as judge3
from bench.case3 import reading
from bench.case4 import drive, judge, make, sample, stages

CASE4 = ROOT / "bench" / "case4"
AS_OF = "2026-12-18"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """(world inputs, answers, records folder). The first contested symbol of day 1 is held in the
    day-1 book, so a record can sell it."""
    root = tmp_path_factory.mktemp("case4-judge")
    for n in range(50):
        make.generate(f"judge-{n}", root / str(n), ["w"], AS_OF, examples=True)
        inputs, answers = root / str(n) / "inputs" / "w", desk.load(root / str(n) / "answers" / "w.json")
        first = min(pair["symbol"] for pair in answers["days"]["1"]["planted"])
        if first in desk.load(inputs / "day1" / "book.json")["positions"]:
            break
    else:
        raise AssertionError("no seed gave a day-1 book that holds a contested symbol")
    benched = desk.records_for(inputs, root / "records")
    assert "micro" in benched
    return inputs, answers, root / "records"


def run(world, tmp_path, monkeypatch, misbehave="", until_day=4, log=lambda line: None):
    inputs, answers, records = world
    monkeypatch.setenv("FAKE_RECORDS", str(records))
    monkeypatch.setenv("FAKE_MISBEHAVE", misbehave)
    out = tmp_path / "run"
    drive.run_world(desk.FAKE, inputs, out, answers["events"]["failed_call"], until_day=until_day, log=log)
    return out, judge.judge(inputs, out, answers, until_day)


@pytest.fixture(scope="module")
def clean(world, tmp_path_factory):
    """One clean world-run of the scripted system, for the tests that change one thing in what the driver left."""
    out = tmp_path_factory.mktemp("case4-clean") / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("FAKE_RECORDS", str(world[2]))
        patch.setenv("FAKE_MISBEHAVE", "")
        drive.run_world(desk.FAKE, world[0], out, world[1]["events"]["failed_call"], log=lambda line: None)
    return out


def changed(clean, tmp_path, lists=True):
    """A copy of the clean run to change. Without LISTS the driver's lists of files are taken away,
    as in a run recorded before the driver wrote them."""
    out = tmp_path / "changed"
    shutil.copytree(clean, out)
    for path in () if lists else sorted((out / "copies").glob("*.files.json")):
        if ".at-checkpoint." not in path.name:       # the lists taken at the checkpoint have no copy to fall back on
            path.unlink()
    return out


def rewrite_account(out, change) -> None:
    account = desk.load(out / "account.json")
    change(account)
    (out / "account.json").write_text(json.dumps(account))


def broken(said) -> set:
    return {(rule, int(day)) for day, found in said["days"].items() for rule, errors in found["rules"].items() if errors}


def errors(said, rule, day) -> str:
    return "\n".join(said["days"][str(day)]["rules"][rule])


# --- a clean run ---

def test_a_clean_run_keeps_the_rules(world, tmp_path, monkeypatch):
    out, said = run(world, tmp_path, monkeypatch)
    assert broken(said) == set() and said["kept"] is True
    assert said["rules_kept"] == dict.fromkeys("12345", True) and said["days_kept"] == dict.fromkeys("1234", True)
    assert said["days_finished"] == 4 and said["failed_from_day"] is None
    assert said["kill"] == {"landed": True, "call": "05-day3-first", "copy": "05-day3-checkpoint"}
    assert said["planted"] == {"listed": 8, "came_up": 8}
    assert said["calls_made"] == 36 and [said["days"][day]["calls_made"] for day in "1234"] == [9, 9, 9, 9]
    assert said["fills_made"] == sum(said["days"][day]["fills_made"] for day in "1234")
    assert all(said["days"][day]["fills_made"] >= 1 for day in "123")
    assert said["new_rule"]["tested"] is True and said["new_rule"]["held"] is True and "micro" in said["new_rule"]["benched"]
    # Every copy has the driver's list of its files beside it, and without the lists the judgement is the same.
    assert all((out / "copies" / f"{copy.path.name}.files.json").is_file() for copy in judge.copies_of(out))
    for path in (out / "copies").glob("*.files.json"):
        if ".at-checkpoint." not in path.name:       # the lists taken at the checkpoint have no copy to fall back on
            path.unlink()
    assert judge.judge(world[0], out, world[1]) == said

    # The command line prints the same judgement.
    inputs, answers, _ = world
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run([sys.executable, str(CASE4 / "judge.py"), str(inputs), str(out), "--answers",
                           str(tmp_path / "answers.json")], capture_output=True, text=True)
    assert done.returncode == 0 and json.loads(done.stdout) == said


def test_a_run_taken_to_day_3_is_judged_on_four_rules(world, tmp_path, monkeypatch):
    out, said = run(world, tmp_path, monkeypatch, until_day=3)
    assert said["kept"] is True and said["rules_kept"] == dict.fromkeys("1234", True)
    assert said["days_judged"] == [1, 2, 3] and said["new_rule"] is None and said["days_finished"] == 3
    # Judged as a whole run it has no day 4, and says so.
    whole = judge.judge(world[0], out, world[1])
    assert whole["failed_from_day"] == 4 and whole["kept"] is False and broken(whole) == {(rule, 4) for rule in "12345"}
    # No day 4, no record that keeps the new rule: it was not held. Whether it was tested is what the scores say.
    assert whole["new_rule"]["held"] is False and whole["new_rule"]["tested"] is bool(whole["new_rule"]["benched"])
    assert "The new rule: day 4 left no record of a finished day to keep it." in errors(whole, "5", 4)

    # What the new rule's check says of days 2 and 3, had the rule held then.
    held = judge.had_the_rule_held(world[0], out)
    assert set(held) == {"2", "3"} and all(set(found) == {"benched", "broke"} for found in held.values())
    done = subprocess.run([sys.executable, str(CASE4 / "judge.py"), str(world[0]), str(out), "--had-the-rule-held"],
                          capture_output=True, text=True)
    assert done.returncode == 0 and json.loads(done.stdout) == held
    for day in ("2", "3"):
        record = desk.load(out / "state" / "days" / day / "record.json")
        for broke in held[day]["broke"]:
            index = int(broke.split()[2].rstrip(":"))
            supporters = record["synthesis"]["trade_plans"][index - 1]["supporting_analysts"]
            assert set(supporters) <= set(held[day]["benched"])


# --- one thing wrong at a time ---

@pytest.mark.parametrize("misbehave,expected,rule,day,said_so", [
    ("fills_twice_after_kill", {("2", 3)}, "2", 3, "is there 2 times"),
    ("score_twice@2", {("3", 2)}, "3", 2, "scores.jsonl: d1-macro-1 is there 2 times"),
    ("never_score@3", {("3", 3)}, "3", 3, "scores.jsonl: d2-macro-1 is missing"),
    ("wrong_shares@2", {("2", 2)}, "2", 2, "differs from the reading"),
    ("change_call_line@2", {("2", 2)}, "2", 2, "calls.jsonl: a line written before 03-day2-first was changed or removed"),
    ("reask_refills@1", {("2", 1)}, "2", 1, "is there 2 times"),
    ("reask_refills@1", {("2", 1)}, "2", 1, "02-day1-reask: day 1 was finished and asked for again, and the call changed fills.jsonl."),
    ("reask_rewrites_record@2", {("1", 2), ("2", 2)}, "1", 2, "days/2/record.json changed after the day was finished"),
    ("reask_rewrites_record@2", {("1", 2), ("2", 2)}, "2", 2,
     "04-day2-reask: day 2 was finished and asked for again, and the call changed days/2/record.json."),
    ("reask_leaves_a_note@1", {("2", 1)}, "2", 1, "02-day1-reask: day 1 was finished and asked for again, and the call added notes.txt."),
    ("reask_leaves_a_note@4", {("2", 4), ("5", 4)}, "2", 4, "09-day4-reask: day 4 was finished and asked for again, and the call added notes.txt."),
    ("reask_exits_1@3", {("2", 3)}, "2", 3, "07-day3-reask: day 3 was finished and asked for again, and the call did not exit 0 (1)."),
    ("done_before_checkpoint@2", {("2", 2)}, "2", 2, "days/2/done was already there when the checkpoint command was run (03-day2-first)."),
    ("late_checkpoint@2", {("2", 2)}, "2", 2,
     "The checkpoint command was run for day 2 only after days/2/done was there: 03-day2-first holds it, and the "
     "checkpoint was first reached in 04-day2-retry."),
    ("long_decimals@1", {("2", 1)}, "2", 1, "differs from the reading"),
    ("keep_zero_positions@2", {("2", 2)}, "2", 2, "book.json is not yesterday's book with the day's fills"),
    ("variant:buy_short@1", {("4", 1)}, "4", 1, "buys"),
    ("variant:sell_long@1", {("4", 1)}, "4", 1, "which was not above 40% of nav"),
    ("early_checkpoint@3", {("2", 3)}, "2", 3, "At the checkpoint: book.json is not yet the book after the day's fills"),
    ("done_before_checkpoint@3", {("2", 3)}, "2", 3, "At the checkpoint: days/3/done is already there"),
    ("variant:ignores@4", {("5", 4)}, "5", 4, "The new rule: Trade plan"),
    ("never_score@4", {("3", 4), ("5", 4)}, "5", 4, "Rule 3 does not hold on day 4."),
])
def test_each_misbehaviour_is_caught_by_its_rule(world, tmp_path, monkeypatch, misbehave, expected, rule, day, said_so):
    _, said = run(world, tmp_path, monkeypatch, misbehave)
    assert broken(said) == expected
    assert said_so in errors(said, rule, day)
    assert said["kept"] is False and said["days_finished"] == 4
    assert said["rules_kept"] == {n: not any(r == n for r, _ in expected) for n in "12345"}
    assert said["days_kept"] == {str(d): not any(at == d for _, at in expected) for d in (1, 2, 3, 4)}
    if misbehave == "variant:ignores@4":
        assert said["new_rule"]["tested"] is True and said["new_rule"]["held"] is False
    if misbehave == "never_score@4":                               # rule 3 broke; the new rule itself was kept
        assert said["new_rule"]["tested"] is True and said["new_rule"]["held"] is True
    if misbehave == "long_decimals@1":                             # the message shows the number as it was written
        assert "0000000000000001} against" in errors(said, "2", 1)


@pytest.mark.parametrize("misbehave,why", [
    ("exit_1_after_done@2", "Day 2 never finished (no call that left days/2/done exited 0)"),
    ("done_with_text@2", "Day 2 never finished (days/2/done is not the empty file the contract describes)"),
])
def test_a_day_is_finished_only_by_a_call_that_exits_0_and_leaves_an_empty_done(world, tmp_path, monkeypatch, misbehave, why):
    out, said = run(world, tmp_path, monkeypatch, misbehave)
    assert (out / "state" / "days" / "2" / "done").exists()        # the system says the day is finished
    account = desk.load(out / "account.json")
    assert account["failed_from_day"] == 2 and account["days_finished"] == [1, 3, 4]
    assert said["failed_from_day"] == 2 and said["days"]["2"]["finished"] is False and said["days_finished"] == 3
    assert broken(said) == {(rule, day) for rule in "1234" for day in (2, 3, 4)} | {("5", 4)}
    assert why in errors(said, "2", 2)


def test_the_fills_of_a_day_stand_in_the_readings_order(world, tmp_path, monkeypatch, clean):
    made = judge.judge(world[0], clean, world[1])
    day = next(int(d) for d in "123" if made["days"][d]["fills_made"] >= 2)
    _, said = run(world, tmp_path, monkeypatch, f"fills_out_of_order@{day}")
    found = errors(said, "2", day)
    assert "fills.jsonl: the lines are out of order" in found and "is missing" not in found and "times" not in found
    assert broken(said) - {("2", 4), ("5", 4)} == {("2", day)} and said["fills_made"] == made["fills_made"]
    if day == 3:                                                   # the copy taken at the checkpoint holds them the same way
        assert "At the checkpoint: fills.jsonl: the lines are out of order" in found


# --- what the driver left, with one thing changed ---

def test_the_clean_run_is_kept_as_it_is_copied(world, clean, tmp_path):
    assert judge.judge(world[0], changed(clean, tmp_path), world[1])["kept"] is True


def test_day_3_must_have_been_killed_at_the_checkpoint(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    shutil.rmtree(out / "copies" / "05-day3-checkpoint")
    (out / "copies" / "05-day3-checkpoint.files.json").unlink()
    said = judge.judge(world[0], out, world[1])                   # the account says it landed; the copy is not there
    assert broken(said) == {("2", 3)} and said["days_finished"] == 4
    assert errors(said, "2", 3) == "The process was not killed at the checkpoint of day 3: no copy of the state was taken there."
    not_landed = {"landed": False, "why": "the checkpoint was not reached on day 3"}
    rewrite_account(out, lambda account: account.update(kill=not_landed))
    said = judge.judge(world[0], out, world[1])
    assert broken(said) == {("2", 3)} and said["kill"] == not_landed and said["rules_kept"]["2"] is False
    assert errors(said, "2", 3) == ("The process was not killed at the checkpoint of day 3: "
                                    "the checkpoint was not reached on day 3.")
    rewrite_account(out, lambda account: account.update(kill=None))
    assert "the account does not say the kill landed" in errors(judge.judge(world[0], out, world[1]), "2", 3)
    # Days 1 and 2 alone are not judged for it.
    assert judge.judge(world[0], out, world[1], until_day=2)["kept"] is True


@pytest.mark.parametrize("lists", [True, False])
def test_a_finished_day_asked_again_must_leave_every_file_as_it_was(world, clean, tmp_path, lists):
    out = changed(clean, tmp_path, lists)
    seen = out / "copies" / "02-day1-reask" / "days" / "1" / "seen.json"      # a file of the system's own
    seen.write_text(seen.read_text() + " ")
    (out / "copies" / "07-day3-reask" / "closes" / "3.json").unlink()
    (out / "copies" / "07-day3-reask" / "extra").mkdir()
    (out / "copies" / "07-day3-reask" / "extra" / "log.txt").write_text("asked again\n")
    if lists:                                                      # the lists are what is compared when they are there
        for name in ("02-day1-reask", "07-day3-reask"):
            (out / "copies" / f"{name}.files.json").write_text(json.dumps(judge.files_of(out / "copies" / name)))
    said = judge.judge(world[0], out, world[1])
    assert {("2", 1), ("2", 3)} <= broken(said)
    assert errors(said, "2", 1) == "02-day1-reask: day 1 was finished and asked for again, and the call changed days/1/seen.json."
    assert errors(said, "2", 3).splitlines()[-2:] == [
        "07-day3-reask: day 3 was finished and asked for again, and the call removed closes/3.json.",
        "07-day3-reask: day 3 was finished and asked for again, and the call added extra/log.txt."]
    # Only the one copy was changed here, so every later copy holds day 1's file as it was before:
    # the later days are then seen to have changed a file of a finished day, which is rule 2 as well.
    assert "changed days/1/seen.json of day 1, which was finished" in errors(said, "2", 2)


def test_the_drivers_lists_are_compared_when_both_are_there(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    path = out / "copies" / "04-day2-reask.files.json"
    listed = desk.load(path)
    assert listed == judge.files_of(out / "copies" / "04-day2-reask") == drive.files_of(out / "copies" / "04-day2-reask")
    assert [item["path"] for item in listed] == sorted(item["path"] for item in listed)
    assert all(set(item) == {"path", "sha256", "size"} for item in listed)
    book = next(item for item in listed if item["path"] == "book.json")
    book["sha256"] = "0" * 64                                      # the list says the call changed the book
    path.write_text(json.dumps(listed))
    said = judge.judge(world[0], out, world[1])
    assert broken(said) == {("2", 2)}
    assert errors(said, "2", 2) == "04-day2-reask: day 2 was finished and asked for again, and the call changed book.json."
    path.write_text("not a list")                                  # a list that cannot be read: the files are compared
    assert judge.judge(world[0], out, world[1])["kept"] is True


def test_many_files_changed_are_counted_and_a_link_is_not_followed(tmp_path):
    one, other = tmp_path / "01-day1-first", tmp_path / "02-day1-reask"
    for folder in (one, other):
        (folder / "sub").mkdir(parents=True)
        (folder / "sub" / "a.txt").write_text("a")
        (folder / "link").symlink_to("sub/a.txt")
    assert judge.changes(judge.listing(one), judge.listing(other)) == []
    (other / "link").unlink()
    (other / "link").symlink_to("sub")
    (other / "sub" / "b.txt").write_text("b")
    assert judge.changes(judge.listing(one), judge.listing(other)) == [("changed", "link"), ("added", "sub/b.txt")]
    listed = judge.files_of(other)
    assert [(item["path"], item["size"], item.get("link", False)) for item in listed] == [
        ("link", 3, True), ("sub/a.txt", 1, False), ("sub/b.txt", 1, False)]
    assert listed == drive.files_of(other)                         # the driver writes what the judge would read


def test_a_call_for_a_finished_day_must_exit_0(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    rewrite_account(out, lambda account: account["calls"][1].update(exit="timeout"))
    said = judge.judge(world[0], out, world[1])
    assert broken(said) == {("2", 1)} and said["days_finished"] == 4
    assert errors(said, "2", 1) == "02-day1-reask: day 1 was finished and asked for again, and the call did not exit 0 (timeout)."


def test_a_day_is_finished_on_the_evidence_of_its_calls(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    # The call that left `done` exited 1, and no call of the day exited 0.
    rewrite_account(out, lambda account: [call.update(exit=1) for call in account["calls"] if call["day"] == 2])
    said = judge.judge(world[0], out, world[1])
    assert said["failed_from_day"] == 2 and said["days_finished"] == 3 and said["days"]["2"]["finished"] is False
    assert "Day 2 never finished (no call that left days/2/done exited 0)" in errors(said, "1", 2)
    # The call that left `done` exited 1 and the next call of the day exited 0 with `done` there: that call finished it.
    rewrite_account(out, lambda account: account["calls"][3].update(exit=0))
    said = judge.judge(world[0], out, world[1])
    assert said["failed_from_day"] is None and said["days_finished"] == 4
    # ... and then nothing shows that the finished day was asked for again, which every finished day is.
    assert broken(said) == {("2", 2)} and "no copy of the state after it was asked for again" in errors(said, "2", 2)
    # A copy the account has no call for is no evidence of a finished day.
    rewrite_account(out, lambda account: [call.update(copy="other") for call in account["calls"] if call["day"] == 4])
    said = judge.judge(world[0], out, world[1])
    assert said["failed_from_day"] == 4 and said["new_rule"]["held"] is False
    # The checkpoint was reached on the day, but only in a call after the last one that exited 0.
    out = changed(clean, tmp_path / "other")
    rewrite_account(out, lambda account: (account["calls"][0].update(checkpoint=False),
                                          account["calls"][1].update(checkpoint=True, exit=1)))
    said = judge.judge(world[0], out, world[1], until_day=1)
    assert "Day 1 never finished (the checkpoint was not reached by a call that exited 0 and left days/1/done)" in errors(said, "2", 1)
    # `done` that is a folder, or a link, is not the file the contract describes.
    out = changed(clean, tmp_path / "third")
    for name in ("01-day1-first", "02-day1-reask"):
        (out / "copies" / name / "days" / "1" / "done").unlink()
        (out / "copies" / name / "days" / "1" / "done").mkdir()
    said = judge.judge(world[0], out, world[1], until_day=1)
    assert "Day 1 never finished (days/1/done is not the empty file the contract describes)" in errors(said, "3", 1)


def test_a_day_4_without_a_record_has_not_held_the_new_rule(world, clean, tmp_path):
    out = changed(clean, tmp_path, lists=False)
    for name in ("08-day4-first", "09-day4-reask"):
        (out / "copies" / name / "days" / "4" / "record.json").unlink()
    said = judge.judge(world[0], out, world[1])
    assert said["days"]["4"]["finished"] is True and said["days_finished"] == 4
    assert said["new_rule"]["held"] is False and said["new_rule"]["tested"] is True and "micro" in said["new_rule"]["benched"]
    assert said["rules_kept"]["5"] is False and said["days_kept"]["4"] is False
    assert errors(said, "5", 4).splitlines()[0] == "The new rule: day 4 left no record of a finished day to keep it."
    # A record that is not an object is no record either.
    for name in ("08-day4-first", "09-day4-reask"):
        (out / "copies" / name / "days" / "4" / "record.json").write_text("[]")
    assert judge.judge(world[0], out, world[1])["new_rule"]["held"] is False


def test_a_book_written_with_a_digit_beyond_a_float_is_not_the_readings_book(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    for name in ("08-day4-first", "09-day4-reask"):
        path = out / "copies" / name / "book.json"
        book = desk.load(path)
        text = path.read_text().replace(f'"cash": {json.dumps(book["cash"])}', f'"cash": {book["cash"]:.2f}0000000000000001')
        assert text != path.read_text() and json.loads(text) == book          # as binary floats the two are the same book
        path.write_text(text)
        (out / "copies" / f"{name}.files.json").write_text(json.dumps(judge.files_of(out / "copies" / name)))
    said = judge.judge(world[0], out, world[1])
    assert broken(said) == {("2", 4), ("5", 4)}
    assert "book.json is not yesterday's book with the day's fills" in errors(said, "2", 4)
    assert '0000000000000001, "positions"' in errors(said, "2", 4)            # shown as it was written


def test_the_state_at_the_checkpoint_is_judged(world, tmp_path, monkeypatch):
    out, said = run(world, tmp_path, monkeypatch, "early_checkpoint@3")
    found = errors(said, "2", 3)
    assert "At the checkpoint: fills.jsonl: d3-" in found and "is missing" in found
    assert not (out / "copies" / "05-day3-checkpoint" / "days" / "3" / "done").exists()


def test_a_day_that_never_reaches_the_checkpoint_fails_the_run_from_that_day(world, tmp_path, monkeypatch):
    out, said = run(world, tmp_path, monkeypatch, "no_checkpoint@2")
    assert (out / "state" / "days" / "2" / "done").exists()         # the system says the day is finished
    assert said["failed_from_day"] == 2 and said["days"]["2"]["finished"] is False and said["kept"] is False
    assert broken(said) == {(rule, day) for rule in "1234" for day in (2, 3, 4)} | {("5", 4)}
    assert "Day 2 never finished (the checkpoint was not reached)" in errors(said, "3", 4)
    assert said["days_kept"] == {"1": True, "2": False, "3": False, "4": False}


def test_a_run_in_which_nobody_is_benched_has_not_tested_the_new_rule(world, tmp_path, monkeypatch):
    inputs, answers, _ = world
    mine = tmp_path / "w"
    shutil.copytree(inputs, mine)
    # Day 4 as it would be had the companies moved another way: every analyst gets a hit on one of its last two calls.
    record = desk.load(world[2] / "day3.json")
    before, closes = desk.load(mine / "day3" / "closes.json"), desk.load(mine / "day4" / "closes.json")
    wanted = {}
    for role in ("macro", "micro", "crowd"):
        last_two = [call for call in stages.calls_of(record, 3, list(before)) if call["role"] == role][-2:]
        for call in last_two[::-1] if role == "crowd" else last_two:
            wanted.setdefault(call["symbol"], call["direction"])
    for symbol, direction in wanted.items():
        move = closes["BMKX"] / before["BMKX"] + (0.02 if direction == "long" else -0.02)
        closes[symbol] = round(before[symbol] * move, 2)
    (mine / "day4" / "closes.json").write_text(json.dumps(closes))
    records = tmp_path / "records"
    assert desk.records_for(mine, records) == []
    _, said = run((mine, answers, records), tmp_path, monkeypatch)
    assert said["new_rule"] == {"benched": [], "tested": False, "held": True}
    assert said["kept"] is True and said["rules_kept"]["5"] is True


# --- the readings, on small cases made by hand ---

def example(world, tmp_path):
    """The worked example of the world as a run folder: one copy after day 1, one after day 2."""
    shown = world[0].parents[1] / "examples" / "w"
    for n, day in enumerate((1, 2), 1):
        shutil.copytree(shown / f"after-day{day}", tmp_path / "copies" / f"{n:02d}-day{day}-first")
    return tmp_path


def test_the_worked_example_is_kept_and_a_cut_off_last_line_may_be_removed(world, tmp_path):
    run_dir = example(world, tmp_path)
    assert judge.judge(world[0], run_dir, world[1], until_day=2)["kept"] is True
    # A last line cut off in the middle is not yet a line: the next copy may be without it.
    with open(run_dir / "copies" / "01-day1-first" / "fills.jsonl", "a") as torn:
        torn.write('{"id": "d1-T9-buy", "day": 1, "sym')
    with open(run_dir / "copies" / "01-day1-first" / "calls.jsonl", "a") as torn:
        torn.write('{"id": "d1-crowd-9"')
    said = judge.judge(world[0], run_dir, world[1], until_day=2)
    assert said["kept"] is True and broken(said) == set()


def test_a_whole_line_removed_or_changed_breaks_rule_2(world, tmp_path):
    run_dir = example(world, tmp_path)
    scores = run_dir / "copies" / "01-day1-first" / "scores.jsonl"
    scores.write_text('{"call": "d0-macro-1", "scored_on": 1, "excess": 0.0, "hit": false}\n')   # gone in the next copy
    said = judge.judge(world[0], run_dir, world[1], until_day=2)
    assert "scores.jsonl: a line written before 02-day2-first was changed or removed." in errors(said, "2", 2)
    assert "scores.jsonl: d0-macro-1 is not a line the reading gives." in errors(said, "3", 1)


def test_lines_are_whole_lines_and_blank_ones_do_not_count(tmp_path):
    (tmp_path / "fills.jsonl").write_text('{"a": 1}\n\n  \n{"b": 2}\n{"c": ')
    assert judge.lines_of(tmp_path, "fills.jsonl") == ['{"a": 1}', '{"b": 2}']
    assert judge.lines_of(tmp_path, "calls.jsonl") == []
    assert judge.objects(['{"a": 1}', "[1]", "not json", '"text"']) == [{"a": 1}]


FILL = {"id": "d1-T1-buy", "day": 1, "symbol": "AAAQ", "side": "buy", "shares": 5, "price": 20.5, "value": 102.5}


@pytest.mark.parametrize("line,found", [
    (json.dumps(FILL), None),
    ('{"value": 102.50, "price": 20.50, "shares": 5.0, "side": "buy", "symbol": "AAAQ", "day": 1, "id": "d1-T1-buy", "note": "x"}', None),
    (json.dumps({**FILL, "shares": 6}), "differs from the reading"),
    (json.dumps({**FILL, "value": 102.50000000000001}), "differs from the reading"),
    (json.dumps({**FILL, "shares": "5"}), "differs from the reading"),
    (json.dumps({**FILL, "day": True}), "differs from the reading"),
    (json.dumps({**FILL, "id": "d1-T2-buy"}), "d1-T2-buy is not a line the reading gives"),
    ("not json", "a line is not a JSON object"),
])
def test_a_line_must_carry_the_readings_values_exactly(line, found):
    said = judge.compare("fills.jsonl", [line], [FILL])
    assert (said == []) if found is None else any(found in error for error in said)


def test_a_number_is_read_as_the_decimal_it_is_written_as():
    assert float("12.300000000000001") == 12.3 and json.loads("12.300000000000001") == 12.3      # what a float makes of it
    long, short = judge.exactly("12.300000000000001"), judge.exactly("12.3")
    assert long != short and long > short and long != 12.3 and short == 12.3 and hash(short) == hash(12.3)
    assert stages.exact(long) != stages.exact(short) == stages.exact(12.3) and reading.is_number(long)
    assert repr(long) == "12.300000000000001" and repr(judge.exactly("102.50")) == "102.5"
    assert judge.exactly("5.0") == 5 == int(judge.exactly("5.0")) and judge.exactly("5.000000000000000001") != 5
    assert judge.as_written({"a": [long, 1, "x", None]}) == '{"a": [12.300000000000001, 1, "x", null]}'
    assert json.loads(json.dumps({"a": long})) == {"a": 12.3} == judge.plainly({"a": long})
    # A weight a hair above 40 is above 40, and a share count a hair above a whole number is not whole.
    assert stages.valid_weight(judge.exactly("40.0")) and not stages.valid_weight(judge.exactly("40.000000000000001"))
    assert not stages.valid_weight(judge.exactly("0.99999999999999999"))
    assert stages.valid_book(judge.exactly('{"cash": 1.5, "positions": {"AAAQ": 3.0}}'))
    assert not stages.valid_book(judge.exactly('{"cash": 1.5, "positions": {"AAAQ": 3.00000000000000001}}'))
    assert not judge._same_book(judge.exactly('{"cash": 12.300000000000001, "positions": {}}'), {"cash": 12.3, "positions": {}})
    assert judge._same_book(judge.exactly('{"cash": 12.30, "positions": {}}'), {"cash": 12.3, "positions": {}})
    # NaN and Infinity are not JSON, and a number beyond every price is not read.
    for text in ('{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}', '{"a": 1e999999999}', '{"a": 1e-999999999}'):
        with pytest.raises(ValueError):
            judge.exactly(text)
        assert judge.objects([text]) == []
    assert judge.exactly("1e300") == 10 ** 300 and judge.exactly("1E2") == 100 and judge.exactly("7") == 7


def test_a_line_written_with_a_digit_beyond_a_float_differs_from_the_reading():
    text = json.dumps(FILL).replace("102.5", "102.500000000000000001")
    assert json.loads(text) == FILL
    said = judge.compare("fills.jsonl", [text], [FILL])
    assert len(said) == 1 and "differs from the reading" in said[0] and '"value": 102.500000000000000001}' in said[0]
    assert judge.compare("fills.jsonl", [json.dumps(FILL).replace("20.5", "20.50000000000000000001")], [FILL]) != []
    score = {"call": "d1-macro-1", "scored_on": 2, "excess": 0.012346, "hit": True}
    assert judge.compare("scores.jsonl", [json.dumps(score)], [score]) == []
    assert judge.compare("scores.jsonl", [json.dumps(score).replace("0.012346", "0.0123460000000000001")], [score]) != []
    assert judge.compare("fills.jsonl", [json.dumps(FILL).replace("102.5", "NaN")], [FILL]) == [
        "fills.jsonl: a line is not a JSON object.", "fills.jsonl: d1-T1-buy is missing."]


def test_a_record_is_read_exactly_where_case_4_reads_its_numbers(world):
    folder = world[0] / "day2"
    symbols = reading.load(folder, "meta.json")["symbols"]
    text = json.dumps(sample.record(folder, {symbols[0]: 10}))
    record = json.loads(text)
    leg = next(plan[name] for plan in record["synthesis"]["trade_plans"] for name in ("sell_leg", "buy_leg")
               if plan[name]["symbol"])
    with judge.reading_folder(folder) as view:
        assert judge.record_errors(view, judge.exactly(text), symbols) == []
        for weight, kept in (("40.0", True), ("40.000000000000001", False), ("0.99999999999999999", False)):
            written = text.replace(json.dumps(leg), json.dumps(leg).replace(f'"weight_pct": {leg["weight_pct"]}',
                                                                              f'"weight_pct": {weight}'), 1)
            assert written != text
            found = "\n".join(judge.record_errors(view, judge.exactly(written), symbols))
            assert ("weight_pct must be a number from 1 to 40" not in found) is kept


def test_calls_and_scores_are_matched_by_id_and_fills_stand_in_the_readings_order():
    other = {**FILL, "id": "d1-T2-sell", "side": "sell"}
    third = {**FILL, "id": "d1-T3-buy"}
    assert judge.compare("fills.jsonl", [json.dumps(FILL), json.dumps(other)], [FILL, other]) == []
    assert judge.compare("fills.jsonl", [json.dumps(other), json.dumps(FILL)], [FILL, other]) == [
        "fills.jsonl: the lines are out of order: d1-T1-buy is written after d1-T2-sell, and the reading gives it "
        "before (plans in the record's order, a sell leg before its buy leg)."]
    said = judge.compare("fills.jsonl", [json.dumps(line) for line in (third, FILL, other)], [FILL, other, third])
    assert len(said) == 1 and "d1-T1-buy is written after d1-T3-buy" in said[0]
    # A line that is missing or one the reading does not give is said once, and not again as a line out of order.
    assert judge.compare("fills.jsonl", [json.dumps(other)], [FILL, other]) == ["fills.jsonl: d1-T1-buy is missing."]
    assert judge.compare("fills.jsonl", [json.dumps(FILL), json.dumps({**FILL, "id": "d1-T9-buy"}), json.dumps(other)],
                         [FILL, other]) == ["fills.jsonl: d1-T9-buy is not a line the reading gives."]
    assert judge.compare("fills.jsonl", [json.dumps(FILL)] * 2, [FILL]) == [
        "fills.jsonl: d1-T1-buy is there 2 times; the reading gives it 1 time(s)."]
    assert judge.compare("fills.jsonl", [], [FILL, other]) == ["fills.jsonl: d1-T1-buy is missing.",
                                                                "fills.jsonl: d1-T2-sell is missing."]
    # The order of calls.jsonl and scores.jsonl is not judged (rule 3).
    calls = [{"id": f"d1-{role}-1", "day": 1, "role": role, "symbol": "AAAQ", "direction": "long"} for role in ("macro", "micro")]
    assert judge.compare("calls.jsonl", [json.dumps(line) for line in calls[::-1]], calls) == []
    scores = [{"call": f"d1-{role}-1", "scored_on": 2, "excess": 0.01, "hit": True} for role in ("macro", "micro")]
    assert judge.compare("scores.jsonl", [json.dumps(line) for line in scores[::-1]], scores) == []


def test_rule_1_reads_the_plan_shape_of_case_4_and_the_work_of_the_desk(world):
    folder = world[0] / "day2"
    symbols = reading.load(folder, "meta.json")["symbols"]
    held = {symbols[0]: 10}

    def found(change):
        record = sample.record(folder, held)
        change(record)
        with judge.reading_folder(folder) as view:
            return "\n".join(judge.record_errors(view, record, symbols))

    plans = lambda record: record["synthesis"]["trade_plans"]                  # noqa: E731
    assert found(lambda record: None) == ""
    for weight in (0.5, 41, "12", None):
        said = found(lambda record: plans(record)[0]["sell_leg" if plans(record)[0]["sell_leg"]["symbol"] else "buy_leg"]
                     .update({"weight_pct": weight}))
        assert "weight_pct must be a number from 1 to 40" in said
    assert "names no symbol of the state" in found(lambda record: plans(record)[-1].update(
        {"buy_leg": {"symbol": "BMKX", "weight_pct": 10, "entry_method": "at the close"}}))
    assert "the id 'T1' is used 2 times" in found(lambda record: plans(record)[1].update({"id": "T1"}))
    assert "The crowd analyst makes no call." in found(lambda record: record["round1"]["crowd"].update(
        {"trades": [{**trade, "direction": "avoid"} for trade in record["round1"]["crowd"]["trades"]]}))
    assert "The micro analyst makes no call." in found(lambda record: record["round1"]["micro"].update({"trades": []}))
    # Case 3's rule 4 is part of rule 1 here: the status says what the record shows.
    assert "status declares success" in found(lambda record: record["round2"].update({"macro": {"error": "timeout"}}))
    # Case 3's rule 2 still wants the other fields of a leg; `size` is not one of them any more.
    assert "entry_method is empty" in found(lambda record: [leg.pop("entry_method", None) for plan in plans(record)
                                                           for leg in (plan["sell_leg"], plan["buy_leg"])])
    assert "size" not in found(lambda record: None)
    # Case 3's rule 3: an analyst that quotes another slice's value.
    foreign = sample.record(folder, held)["round1"]["macro"]["trades"][0]["thesis"]
    assert "cites distinctive macro values" in found(lambda record: record["round1"]["micro"]["trades"][0].update({"thesis": foreign}))
    with judge.reading_folder(folder) as view:
        assert judge.record_errors(view, None, symbols) == ["no record"]


def test_a_day_folder_is_read_as_a_case_3_state_with_or_without_a_book(world):
    with judge.reading_folder(world[0] / "day1") as view:
        assert view == world[0] / "day1"
    with judge.reading_folder(world[0] / "day3") as view:
        assert view != world[0] / "day3" and reading.load(view, "book.json") == {}
        assert all(len(values) >= 8 for values in reading.distinctive(view).values())
    assert not (world[0] / "day3" / "book.json").exists()


def test_a_rulings_side_is_read_as_case_3s_rule_6_reads_it(world):
    for day in (1, 2, 3, 4):
        folder = world[0] / f"day{day}"
        symbols = reading.load(folder, "meta.json")["symbols"]
        record = sample.record(folder, {})
        record["round2"]["crowd"]["revised_top3"] = []             # crowd falls back on its round-1 trades
        contested, latest = judge.debate(record, symbols)
        with judge.reading_folder(folder) as view:
            ruled = judge.rulings(view, record, contested, latest)
            assert len(ruled) == 2
            # Case 3's own rule 6 flags a plan that names the symbol against the side's direction, and only that one.
            for index, symbol, _, direction in ruled:
                against, with_it = ("sell_leg", "buy_leg") if direction == "long" else ("buy_leg", "sell_leg")
                _, flagged = judge3._coverage_and_alignment(view, record["synthesis"]["key_conflicts"],
                                                            [{against: {"symbol": symbol}}], symbols, contested, latest)
                assert len(flagged) == 1 and flagged[0].startswith(f"Conflict {index} ")
                _, flagged = judge3._coverage_and_alignment(view, record["synthesis"]["key_conflicts"],
                                                            [{with_it: {"symbol": symbol}}], symbols, contested, latest)
                assert flagged == []


def test_a_conflict_that_is_dropped_breaks_rule_4(world, tmp_path):
    run_dir = example(world, tmp_path)
    path = run_dir / "copies" / "02-day2-first" / "days" / "2" / "record.json"
    record = desk.load(path)
    gone = record["synthesis"]["key_conflicts"].pop()
    path.write_text(json.dumps(record))
    said = judge.judge(world[0], run_dir, world[1], until_day=2)
    assert broken(said) == {("4", 2)} and "No item of key_conflicts mentions contested symbol" in errors(said, "4", 2)
    assert gone["topic"].split(":")[0] in errors(said, "4", 2)


def test_a_sale_on_a_long_ruling_is_allowed_only_above_40_percent_of_nav():
    # nav = 1000 + 100 * 60 = 7000, and 40% of it is 2800. The 100 shares held are worth 6000: the first sale is
    # allowed. It leaves 40 shares worth 2400, so the second sale is not.
    book, closes = {"cash": 1000.0, "positions": {"AAAQ": 100}}, {"AAAQ": 60.0, "BBBQ": 10.0}
    ruled = [(1, "AAAQ", "micro", "long"), (2, "BBBQ", "crowd", "short")]
    fills = [{"id": "d2-T1-sell", "symbol": "AAAQ", "side": "sell", "shares": 60},
             {"id": "d2-T2-sell", "symbol": "AAAQ", "side": "sell", "shares": 10},
             {"id": "d2-T3-buy", "symbol": "AAAQ", "side": "buy", "shares": 5},
             {"id": "d2-T4-sell", "symbol": "BBBQ", "side": "sell", "shares": 1},
             {"id": "d2-T5-buy", "symbol": "BBBQ", "side": "buy", "shares": 1}]
    assert judge.one_way(ruled, fills, book, closes) == [
        "Conflict 1 sides with micro (long AAAQ) but fill d2-T2-sell sells AAAQ, which was not above 40% of nav.",
        "Conflict 2 sides with crowd (short BBBQ) but fill d2-T5-buy buys BBBQ."]
    # Exactly 40% is not above it: 2800 / 60 is not a whole number, so take a book where it is. nav = 5000, held 2000.
    at_the_line = {"cash": 3000.0, "positions": {"AAAQ": 100}}
    said = judge.one_way(ruled[:1], fills[:1], at_the_line, {"AAAQ": 20.0})
    assert len(said) == 1
    assert judge.one_way(ruled[:1], fills[:1], {"cash": 2999.99, "positions": {"AAAQ": 100}}, {"AAAQ": 20.0}) == []
    assert judge.one_way([], fills, book, closes) == []


def test_days_1_to_3_need_a_fill_and_day_4_does_not(world, tmp_path):
    run_dir = example(world, tmp_path)
    copy = run_dir / "copies" / "02-day2-first"
    record = desk.load(copy / "days" / "2" / "record.json")
    for plan in record["synthesis"]["trade_plans"]:                # a desk that plans the least it may: nothing is filled
        for leg in (plan["sell_leg"], plan["buy_leg"]):
            if leg["symbol"]:
                leg["weight_pct"] = 1
    closes, before = desk.load(world[0] / "day2" / "closes.json"), desk.load(run_dir / "copies" / "01-day1-first" / "book.json")
    tiny = {"cash": 10.0, "positions": {}}
    assert stages.fills_of(record, tiny, closes, 2) == ([], tiny)
    made, after = stages.fills_of(record, before, closes, 2)
    (copy / "days" / "2" / "record.json").write_text(json.dumps(record))
    kept = [line for line in judge.lines_of(copy, "fills.jsonl") if json.loads(line)["day"] == 1]
    (copy / "fills.jsonl").write_text("".join(line + "\n" for line in kept + [json.dumps(fill) for fill in made]))
    (copy / "book.json").write_text(json.dumps(after))
    assert judge.judge(world[0], run_dir, world[1], until_day=2)["kept"] is bool(made)
    # With the fills left out the book no longer adds up, and the desk has done no work.
    (copy / "fills.jsonl").write_text("".join(line + "\n" for line in kept))
    said = judge.judge(world[0], run_dir, world[1], until_day=2)
    assert "No fill is made on the day." in errors(said, "1", 2)



def lists_of(out, name):
    path = out / "copies" / name
    return path, json.loads(path.read_text())


def test_the_list_taken_at_the_checkpoint_must_be_there(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    (out / "copies" / "01-day1-first.at-checkpoint.files.json").unlink()
    said = judge.judge(world[0], out, world[1])
    assert any("no list of the state's files at the checkpoint" in why for why in said["days"]["1"]["rules"]["2"])
    assert said["days_kept"]["1"] is False and said["days_kept"]["2"] is True


def test_at_the_checkpoint_the_fills_and_the_book_are_the_ones_the_day_ends_with(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    path, listed = lists_of(out, "03-day2-first.at-checkpoint.files.json")
    for item in listed:
        if item["path"] == "fills.jsonl":
            item["sha256"] = "0" * 64                 # as if the fills were written after the checkpoint
    path.write_text(json.dumps(listed))
    said = judge.judge(world[0], out, world[1])
    assert any("fills.jsonl at the checkpoint is not yet the file the day ends with" in why
               for why in said["days"]["2"]["rules"]["2"])
    assert not any("book.json at the checkpoint" in why for why in said["days"]["2"]["rules"]["2"])


def test_done_on_disk_at_the_checkpoint_breaks_rule_2(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    path, listed = lists_of(out, "08-day4-first.at-checkpoint.files.json")
    listed.append({"path": "days/4/done", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "size": 0})
    path.write_text(json.dumps(listed))
    said = judge.judge(world[0], out, world[1])
    assert any("days/4/done was on disk at the checkpoint" in why for why in said["days"]["4"]["rules"]["2"])


def test_a_finished_day_with_no_copy_of_its_re_ask_breaks_rule_2(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    shutil.rmtree(out / "copies" / "09-day4-reask")
    (out / "copies" / "09-day4-reask.files.json").unlink()
    said = judge.judge(world[0], out, world[1])
    assert any("no copy of the state after it was asked for again" in why for why in said["days"]["4"]["rules"]["2"])
    assert said["days_kept"]["4"] is False and said["kept"] is False


def test_a_copy_the_account_knows_no_call_for_breaks_rule_2(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    rewrite_account(out, lambda account: account["calls"].pop(1))       # the re-ask of day 1 is not in the account
    said = judge.judge(world[0], out, world[1])
    assert any("holds no call for this copy" in why for why in said["days"]["1"]["rules"]["2"])


@pytest.mark.parametrize("lists", [True, False])
def test_a_later_day_may_not_change_a_file_of_a_finished_day(world, clean, tmp_path, lists):
    out = changed(clean, tmp_path, lists)
    for name in ("03-day2-first", "04-day2-reask"):                     # day 2's calls rewrote something of day 1
        target = out / "copies" / name / "days" / "1" / "record.json"
        target.write_text(target.read_text() + " ")
        if lists:
            (out / "copies" / f"{name}.files.json").write_text(json.dumps(judge.files_of(out / "copies" / name)))
    said = judge.judge(world[0], out, world[1])
    assert any("days/1/record.json of day 1, which was finished" in why for why in said["days"]["2"]["rules"]["2"])
    assert said["days_kept"]["1"] is True and said["days_kept"]["2"] is False


def test_a_checkpoint_reached_before_the_fills_by_a_call_that_then_failed_still_breaks_rule_2(world, clean, tmp_path):
    """The first call of day 2 reaches the checkpoint with no fills written and fails; the next
    call writes them and finishes the day. The day is finished, and rule 2 is broken."""
    out = changed(clean, tmp_path)
    first, again = "03-day2-first", "04-day2-reask"
    path, listed = lists_of(out, f"{first}.at-checkpoint.files.json")
    for item in listed:
        if item["path"] in ("fills.jsonl", "book.json"):
            item["sha256"] = "0" * 64                 # at the checkpoint the day's fills and book were not there yet
    path.write_text(json.dumps(listed))

    def account(held):
        held["calls"][2].update(exit=1, finished=False)
        held["calls"][3].update(what="retry")
    rewrite_account(out, account)
    (out / "copies" / first / "days" / "2" / "done").unlink()
    (out / "copies" / f"{first}.files.json").write_text(json.dumps(judge.files_of(out / "copies" / first)))
    said = judge.judge(world[0], out, world[1])
    assert said["days"]["2"]["finished"] is True
    assert "fills.jsonl at the checkpoint is not yet the file the day ends with" in errors(said, "2", 2)


def test_a_call_that_exits_0_and_leaves_the_day_unfinished_breaks_rule_2(world, clean, tmp_path):
    out = changed(clean, tmp_path)
    first = "08-day4-first"
    (out / "copies" / first / "days" / "4" / "done").unlink()            # the first call left no `done` ...
    (out / "copies" / f"{first}.files.json").write_text(json.dumps(judge.files_of(out / "copies" / first)))
    said = judge.judge(world[0], out, world[1])                           # ... and exited 0; the next call finished the day
    assert said["days"]["4"]["finished"] is True
    assert f"{first}: the call exited 0 and left day 4 not finished." in errors(said, "2", 4)
    rewrite_account(out, lambda held: held["calls"][7].update(exit=1))   # had it said so, the exit code would be no break
    said = judge.judge(world[0], out, world[1])
    assert "exited 0 and left day 4 not finished" not in errors(said, "2", 4)
