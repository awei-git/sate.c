"""projects/queue-patrol: a patrol for a dispatch queue. Its oracle checks that every quote and
every entry named reads back from the ticket's record; it does not read for meaning. Whether an
answer is right is judged outside the package (bench/case5)."""
import importlib.util
import json
import subprocess
import sys

import pytest
import yaml
from conftest import ROOT, case, run_case

import package as packages

CASES = ["a-question-nobody-answered", "a-reply-that-leaves-nothing"]


def loaded(name, path):
    sys.dont_write_bytecode = True                   # a .pyc in the package would be a file no tool names
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def reads_back():
    return loaded("patrol_reads_back", ROOT / "projects" / "queue-patrol" / "oracles" / "reads_back.py")


@pytest.fixture(scope="module")
def status():
    return loaded("patrol_status", ROOT / "projects" / "queue-patrol" / "tools" / "status.py")


def laid_out(projects, tmp_path, name):
    world = tmp_path / name
    world.mkdir()
    for rel, text in case(projects / "queue-patrol", name)["world"].items():
        (world / rel).write_text(text)
    return world


def test_the_package_is_accepted(projects):
    assert packages.check(packages.read(projects / "queue-patrol"), projects / "queue-patrol") == []


def test_the_patrol_has_no_tool_that_writes(projects):
    tools = packages.read(projects / "queue-patrol")["hurm"]["tooluse"]["tools"]
    assert "write_file" not in {t["kind"] for t in tools}
    assert not [t for t in tools if t["kind"] == "run"]          # and no command of its own choosing


@pytest.mark.parametrize("name", CASES)
def test_the_patrol_answers_a_ticket_and_its_oracle_accepts_it(projects, tmp_path, name):
    system, out = run_case(projects / "queue-patrol", tmp_path / "s", name)
    expect = case(projects / "queue-patrol", name)["expect"]
    assert out.status == "accepted", out.failed
    assert out.artifact["verdict"] == expect["artifact"]["verdict"]


def test_words_that_do_not_stand_in_the_reply_are_turned_down(projects, tmp_path):
    """The first answer of the recorded case quotes words the worker did not write."""
    replies = case(projects / "queue-patrol", CASES[0])["replies"]["patrol"]
    wrong = replies[:next(i for i, r in enumerate(replies) if "artifact" in r) + 1]
    system, out = run_case(projects / "queue-patrol", tmp_path / "s", CASES[0], replies={"patrol": wrong + wrong})
    assert out.status == "not_accepted"
    assert "do not stand in the reply named" in json.dumps(out.failed)


@pytest.mark.parametrize("change, said", [
    (lambda a: a["left"][0].update(by="c102"), "not later than the reply"),
    (lambda a: a["left"][0].update(by="c999"), "not the id of an entry of the record"),
    (lambda a: a["left"][0].update({"from": "c103"}), "not the id of a reply of the worker"),
    (lambda a: a["left"][1].update(by="c103"), "a thing not taken names an entry"),
    (lambda a: a.update(verdict="all_taken"), "the verdict is not the one the list gives"),
    (lambda a: a.update(ticket=8), "not about this ticket"),
    (lambda a: a["left"].append(dict(a["left"][0])), "the same words are given twice"),
    (lambda a: a["left"][0].update(quote="the job"), "characters long"),
])
def test_the_oracle_turns_down_what_does_not_read_back(projects, tmp_path, reads_back, change, said):
    world = laid_out(projects, tmp_path, CASES[0])
    answer = json.loads(json.dumps(case(projects / "queue-patrol", CASES[0])["replies"]["patrol"][-1]["artifact"]))
    assert reads_back.problems(answer, world) == []
    change(answer)
    assert said in json.dumps(reads_back.problems(answer, world))


def test_the_package_does_not_carry_the_answer(projects, tmp_path, reads_back):
    """The oracle accepts an answer that reads back and is wrong: the question nobody answered,
    said to be taken by a comment that is about the other thing. Reading for meaning is outside."""
    world = laid_out(projects, tmp_path, CASES[0])
    answer = json.loads(json.dumps(case(projects / "queue-patrol", CASES[0])["replies"]["patrol"][-1]["artifact"]))
    answer["left"][1].update(taken=True, by="c103")
    answer["verdict"] = "all_taken"
    assert reads_back.problems(answer, world) == []


def test_the_status_script_tells_what_the_labels_and_the_clock_show(projects, tmp_path, status):
    world = laid_out(projects, tmp_path, CASES[0])
    said = status.status(world)
    assert [r["id"] for r in said["replies"]] == ["c102"]            # the note that it was claimed is not a reply
    assert [e["id"] for e in said["later"]] == ["c103"]
    assert said["flags"] == [{"flag": "completed_still_open", "at": "2026-01-05T09:20:01Z", "minutes": 160}]
    line = said["replies"][0]["line"]
    assert (world / "thread.md").read_text().split("\n")[line - 1].startswith("## [c102] ")


def test_a_failed_run_nobody_answered_is_flagged_with_how_long(projects, tmp_path, status):
    world = laid_out(projects, tmp_path, CASES[1])
    thread = json.loads((world / "thread.json").read_text())
    thread = thread[:3] + [
        {"id": "c210", "at": "2026-01-05T11:09:00Z", "kind": "comment", "by": "Gemini", "text": "[Gemini] did not run: the reason is in the local log."},
        {"id": "e9", "at": "2026-01-05T11:09:01Z", "kind": "label on", "label": "queue/blocked"}]
    (world / "thread.json").write_text(json.dumps(thread))
    flags = status.status(world)["flags"]
    assert {"flag": "failed_run", "at": "2026-01-05T11:09:00Z", "minutes": 51, "ended_by": None} in flags
    assert {"flag": "blocked", "at": "2026-01-05T11:09:01Z", "minutes": 51, "still": True} in flags


def test_the_cases_are_tickets_as_the_snapshot_writes_them(projects):
    """The hand-written cases keep the layout of a real ticket's folder."""
    snapshot = loaded("snapshot", ROOT / "bench" / "case5" / "snapshot.py")
    for c in yaml.safe_load((projects / "queue-patrol" / "cases.yaml").read_text()):
        ticket, thread, mentions = (json.loads(c["world"][f"{n}.json"]) for n in ("ticket", "thread", "mentions"))
        assert snapshot.render(ticket, thread, mentions) == c["world"]


# -- bench/case5: the scripts that count, for the improvement step

def answers(folder, **by_ticket):
    """A folder of answers as patrol.py writes them: ticket -> list of (reply, quote, taken) or None for a run with no answer."""
    folder.mkdir()
    for name, things in by_ticket.items():
        n = int(name[1:])
        row = ({"ticket": n, "status": "blocked", "artifact": None} if things is None else
               {"ticket": n, "status": "accepted", "artifact": {"ticket": n, "verdict": "open", "left": [
                   {"what": "w", "from": f, "quote": q, "taken": t, "by": None} for f, q, t in things]}})
        (folder / f"{n}.json").write_text(json.dumps(row))
    return folder


def test_the_split_is_fixed_by_the_ticket_numbers_and_leaves_the_gate_out():
    split = loaded("case5_split", ROOT / "bench" / "case5" / "split.py").split
    halves = split(list(range(1, 21)), [3, 4])
    assert halves == split(list(range(20, 0, -1)), [4, 3])           # the order they come in changes nothing
    assert len(halves["improve"]) == len(halves["test"]) == 9 and not set(halves["improve"]) & set(halves["test"])
    assert not {3, 4} & (set(halves["improve"]) | set(halves["test"]))


def test_a_change_that_reports_less_of_everything_shows_as_things_that_hold_lost(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "bench" / "case5"))
    held = loaded("held", ROOT / "bench" / "case5" / "held.py")
    reported = [{"ticket": 5, "item": 1, "from": "c1", "quote": "the totals were not checked against the ledger", "what": "w"},
                {"ticket": 5, "item": 2, "from": "c1", "quote": "the optional rename can wait for a later change", "what": "w"},
                {"ticket": 6, "item": 1, "from": "c9", "quote": "the second half of the file was never read here", "what": "w"}]
    checked = [{"ticket": 5, "item": 1, "left": True, "taken_by": None}, {"ticket": 5, "item": 2, "left": False, "taken_by": None},
               {"ticket": 6, "item": 1, "left": True, "taken_by": "c12"}]
    quiet = answers(tmp_path / "quiet", t5=[], t6=None)
    said = held.count(quiet, reported, checked, [5, 6])
    assert (said["holds"], said["holds_reported"], said["does_not_hold"], said["does_not_hold_reported"]) == (1, 0, 2, 0)
    assert said["lost"] == ["5.1"] and said["no_answer"] == [6]
    better = answers(tmp_path / "better", t5=[("c1", "totals were not checked against the ledger, as", False),
                                              ("c1", "something nobody has judged yet at all", False)],
                     t6=[("c9", "the second half of the file was never read here", True)])      # said taken: not reported
    said = held.count(better, reported, checked, [5, 6])
    assert (said["holds_reported"], said["does_not_hold_reported"], said["not_judged"], said["lost"]) == (1, 0, 1, [])
    same_reply_only = answers(tmp_path / "other", t5=[("c2", "the totals were not checked against the ledger", False)], t6=[])
    assert held.count(same_reply_only, reported, checked, [5, 6])["holds_reported"] == 0       # another reply: another thing


def test_the_sheet_of_differences_does_not_say_which_version_said_what(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "bench" / "case5"))
    differ = loaded("differ", ROOT / "bench" / "case5" / "differ.py")
    a = ("c1", "the totals were not checked against the ledger", False)
    b = ("c1", "the optional rename can wait for a later change", False)
    c = ("c4", "nobody answered whether the old export is still read", False)
    d = ("c4", "the timing column has no source named anywhere", False)
    first = answers(tmp_path / "first", t5=[a, b, d], t6=[a], t7=[a])
    again = answers(tmp_path / "again", t5=[a, b], t6=[a], t7=None)
    after = answers(tmp_path / "after", t5=[a, c], t6=[], t7=[a])
    found = differ.compare([first, again], after, [5, 6, 7])
    assert found["not_compared"] == [7] and found["same"] == 1 and found["unsteady"] == 1        # d: one run of two
    assert [(t["ticket"], t["quote"]) for t in found["dropped"]] == [(5, b[1]), (6, a[1])]
    assert [(t["ticket"], t["quote"]) for t in found["added"]] == [(5, c[1])]
    import subprocess
    done = subprocess.run([sys.executable, str(ROOT / "bench" / "case5" / "differ.py"), "--before", str(first), str(again),
                           "--after", str(after), "--tickets", "5", "6", "7", "--sheet", str(tmp_path / "sheet.json"),
                           "--key", str(tmp_path / "key.json")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    sheet, key = json.loads((tmp_path / "sheet.json").read_text()), json.loads((tmp_path / "key.json").read_text())
    assert len(sheet) == 3 and all(set(row) == {"n", "ticket", "from", "quote", "what", "holds"} for row in sheet)
    assert sorted(key.values()) == ["added", "dropped", "dropped"] and "dropped" not in json.dumps(sheet)


# -- the patrol on duty: bench/case5/duty.py

@pytest.fixture(scope="module")
def duty():
    return loaded("patrol_duty", ROOT / "bench" / "case5" / "duty.py")


def ticket_folder(tmp_path, n, thread, now, mentions=(), is_open=True):
    """One ticket's folder as snapshot.py writes it, the parts duty.py reads."""
    folder = tmp_path / str(n)
    folder.mkdir(parents=True)
    ticket = {"number": n, "title": f"ticket {n}", "to": "codex", "created_at": "2026-01-01T00:00:00Z", "as_of": now, "open": is_open}
    for name, what in (("ticket", ticket), ("thread", list(thread)), ("mentions", list(mentions))):
        (folder / f"{name}.json").write_text(json.dumps(what))
        (folder / f"{name}.md").write_text("")
    return folder


def says(at, who, text, n=2):
    return {"id": f"c{n}", "at": f"2026-01-01T{at}:00Z", "kind": "comment", "by": who, "text": text}


def test_a_ticket_is_due_once_it_is_quiet_and_again_when_something_is_said(duty, tmp_path):
    reply = says("01:00", "Codex", "x" * 500)
    early = tmp_path / "early"
    ticket_folder(early, 7, [reply], "2026-01-01T06:59:00Z")
    ticket_folder(early, 8, [], "2026-01-01T23:00:00Z")                       # no reply yet: nothing to read
    assert duty.due(early, {}) == []
    late = tmp_path / "late"
    folder = ticket_folder(late, 7, [reply], "2026-01-01T07:00:00Z")
    assert duty.due(late, {}) == [7]
    read = {"7": duty.mark(folder)}
    assert duty.due(late, read) == []
    more = tmp_path / "more"
    ticket_folder(more, 7, [reply], "2026-01-01T23:00:00Z", mentions=[{**says("03:00", "owner", "done", 9), "in": 9}])
    assert duty.due(more, read) == [7]


def answered(folder, n, *quotes, status="accepted"):
    folder.mkdir(exist_ok=True)
    left = [{"what": q, "from": "c1", "quote": q * 3, "taken": False, "by": None} for q in quotes]
    (folder / f"{n}.json").write_text(json.dumps({"ticket": n, "status": status, "run": f"patrol-{n}", "usd": 0.01,
                                                  "artifact": {"ticket": n, "left": left}}))


def read_tickets(snap, *numbers, said="x"):
    for n in numbers:
        ticket_folder(snap, n, [says("01:00", "Codex", said * 500, n)], "2026-01-01T09:00:00Z")
    return snap


def test_what_does_not_fit_today_is_listed_tomorrow(duty, tmp_path):
    snap, run = read_tickets(tmp_path / "snap", *range(1, 13)), tmp_path / "run"
    for n in range(1, 13):
        answered(run, n, "a-thing-nobody-took")
    book = duty.take_in([], snap, [run])
    one = duty.list_today(book, "day-1")
    assert [e["ticket"] for e in one] == list(range(1, 11))
    assert duty.list_today(book, "day-1") == one                              # printed again, not listed again
    assert duty.take_in(book, snap, [run]) == book                           # the same record brings nothing new
    assert [e["ticket"] for e in duty.list_today(book, "day-2")] == [11, 12]
    assert duty.list_today(book, "day-3") == []


def test_a_ticket_comes_back_only_when_something_was_said_on_it(duty, tmp_path):
    answered(tmp_path / "run", 1, "a-thing-nobody-took")
    book = duty.take_in([], read_tickets(tmp_path / "one", 1), [tmp_path / "run"])
    answered(tmp_path / "again", 1, "the-same-in-other-words")
    assert duty.take_in(book, read_tickets(tmp_path / "same", 1), [tmp_path / "again"]) == book
    assert len(duty.take_in(book, read_tickets(tmp_path / "more", 1, said="y"), [tmp_path / "again"])) == 2


def test_a_ticket_one_run_of_two_calls_open_is_listed_and_says_so(duty, tmp_path):
    snap = read_tickets(tmp_path / "snap", 1, 2, 3, 4)
    one, two = tmp_path / "one", tmp_path / "two"
    answered(one, 1, "in-the-first-run")
    answered(two, 1, "in-the-second-run", "and-one-more")
    answered(one, 2)
    answered(two, 2, "only-in-the-second")
    answered(one, 3)
    answered(two, 3)
    answered(one, 4, "a-run-that-failed", status="not_accepted")
    book = duty.take_in([], snap, [one, two])
    assert [(e["ticket"], e["open_in"], e["read"], len(e["left"])) for e in book] == [(1, 2, 2, 2), (2, 1, 2, 1)]
    text = duty.report("day-1", duty.list_today(book, "day-1"), 0, 3, [], 0.01, {})
    assert text.count("读了 2 遍，1 遍这样说") == 1


def test_what_the_owner_ticks_is_read_back_from_the_report(duty, tmp_path):
    snap = read_tickets(tmp_path / "snap", 1, 2, 3)
    for n in (1, 2, 3):
        answered(tmp_path / "run", n, "a-thing-nobody-took")
    text = duty.report("day-1", duty.list_today(duty.take_in([], snap, [tmp_path / "run"]), "day-1"), 0, 3, [], 0.01, {3: "a ticket"})
    assert duty.ticks(text) == {}
    tick = lambda t, name, word: t.replace(f"- [ ] {duty.BOXES[word]} <!-- {name} ", f"- [x] {duty.BOXES[word]} <!-- {name} ")      # noqa: E731
    said = tick(tick(text, "day-1-1", "known"), "day-1-2", "wrong").replace("[x] 不属实", "[X] 不属实")
    assert said.count("[x]") == said.count("[X]") == 1
    assert duty.ticks(said) == {"day-1-1": "known", "day-1-2": "wrong"}
    assert duty.ticks(tick(tick(said, "day-1-3", "missed"), "day-1-3", "wrong")) == duty.ticks(said)      # two boxes: no answer yet


def test_a_day_with_nothing_to_list_still_has_a_report(duty):
    text = duty.report("day-1", [], 0, 4, [5], 0.02, {})
    assert "day-1" in text and "读了 4 张单" in text and "5" in text


def test_the_patrols_own_words_do_not_count_as_somebody_taking_the_thing(tmp_path):
    snapshot = loaded("patrol_snapshot", ROOT / "bench" / "case5" / "snapshot.py")
    raw = tmp_path / "raw"
    (raw / "timelines").mkdir(parents=True)
    issue = lambda n, body, labels=(): {"number": n, "title": str(n), "body": body, "created_at": f"2026-01-0{n}T00:00:00Z",      # noqa: E731
                                        "labels": [{"name": l} for l in labels]}
    (raw / "issues.json").write_text(json.dumps([issue(1, "do it", ["agent/codex"]), issue(2, "left on #1"), issue(3, "took #1")]))
    (raw / "comments.json").write_text(json.dumps([
        {"id": k, "issue_url": f"x/issues/{n}", "created_at": "2026-01-04T00:00:00Z", "body": "about #1"} for k, n in ((5, 2), (6, 3))]))
    (raw / "timelines" / "1.json").write_text("[]")
    seen = {}
    for name, without in (("all", ()), ("less", (2,))):
        snapshot.build(raw, tmp_path / name, without=without)
        seen[name] = [m["id"] for m in json.loads((tmp_path / name / "1" / "mentions.json").read_text())]
    assert seen == {"all": ["b2", "b3", "c5", "c6"], "less": ["b3", "c6"]}


def test_steady_counts_what_two_runs_share_out_of_what_either_says(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "bench" / "case5"))
    steady = loaded("patrol_steady", ROOT / "bench" / "case5" / "steady.py")
    one, other = tmp_path / "one", tmp_path / "other"
    answered(one, 1, "in-both-of-them-", "only-in-the-one-")
    answered(other, 1, "in-both-of-them-", "just-the-other--", "and-a-third-item")
    answered(one, 2, "never-compared--")
    answered(other, 2, status="blocked")
    for folder, words in ((one, ("open", "open")), (other, ("open", "open"))):
        for n, word in enumerate(words, 1):
            row = json.loads((folder / f"{n}.json").read_text())
            row["artifact"]["verdict"] = word
            (folder / f"{n}.json").write_text(json.dumps(row))
    assert steady.agree(one, other, [1, 2]) == {"tickets": 2, "not_compared": [2], "same_verdict": 1, "both": 1,
                                                "only_first": 1, "only_second": 2, "share": 0.25}


def test_a_day_on_duty_by_its_commands(tmp_path):
    """due, report, ticks, as they are typed; the day after, only what is new is due."""
    snap, book, read = read_tickets(tmp_path / "snap", 3, 4), tmp_path / "book.json", tmp_path / "read.json"

    def duty(*argv):
        done = subprocess.run([sys.executable, str(ROOT / "bench" / "case5" / "duty.py"), *map(str, argv)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return done.stdout
    assert duty("due", snap, "--read", read).split() == ["3", "4"]
    answered(tmp_path / "said", 3, "a-thing-nobody-took")
    answered(tmp_path / "said", 4, status="blocked")
    text = duty("report", snap, tmp_path / "said", "--book", book, "--read", read, "--day", "day-1")
    assert "ticket 3" in text and "今天列 1 张" in text
    assert duty("due", snap, "--read", read).split() == ["4"]                  # it gave no answer: read again
    (tmp_path / "report.md").write_text(text.replace("- [ ] 不属实", "- [x] 不属实"))
    assert duty("ticks", tmp_path / "report.md", "--book", book) == "1 answered, 0 waiting\n"
    assert [(e["ticket"], e["owner"]) for e in json.loads(book.read_text())] == [(3, "wrong")]
