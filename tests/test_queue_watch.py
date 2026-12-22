"""tools/queue_watch.py: what waits too long is said once, and the time on the standing ticket is
that of a round that did everything."""
import importlib.util
import json
from types import SimpleNamespace

import pytest
from conftest import ROOT

spec = importlib.util.spec_from_file_location("queue_watch", ROOT / "tools" / "queue_watch.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)

REPO = "someone/repo"


def at(hour, minute=0):
    return f"2026-01-01T{hour:02d}:{minute:02d}:00Z"


class Hub:
    """The few calls the watch makes, kept in memory."""

    def __init__(self):
        self.issues, self.timelines, self.comments, self.fail = [], {}, {}, None

    def ticket(self, number, *puts, agent="agent/codex"):
        """PUTS: (label, time) in order; the last one is where the ticket stands."""
        self.issues.append({"number": number, "title": f"t{number}", "body": "", "user": {"login": "someone"},
                            "labels": [{"name": agent}, {"name": puts[-1][0]}]})
        self.timelines[number] = [{"id": number * 100 + k, "event": "labeled", "label": {"name": l}, "created_at": t}
                                  for k, (l, t) in enumerate(puts)]

    def __call__(self, method, path, **fields):
        if self.fail == method:
            raise SystemExit("no answer")
        parts = path.split("?")[0].split("/")[3:]                            # issues / N / what
        if method == "GET":
            state = "all" if "state=all" in path else "open"
            return [i for i in self.issues if state == "all" or i.get("state", "open") == "open"] if len(parts) == 1 else (
                self.timelines[int(parts[1])] if parts[2] == "timeline" else self.comments.get(int(parts[1]), []))
        if method == "PATCH":
            next(i for i in self.issues if i["number"] == int(parts[1])).update(fields)
            return {}
        if len(parts) == 1:
            issue = {"number": 900 + len(self.issues), "title": fields["title"], "body": fields["body"], "labels": [],
                     "user": {"login": watch.BOT}}
            self.issues.append(issue)
            return issue
        self.comments.setdefault(int(parts[1]), []).append({"user": {"login": watch.BOT}, "body": fields["body"]})
        return {}

    @property
    def standing(self):
        found = [i for i in self.issues if i["title"] == watch.TITLE]
        assert len(found) == 1
        return found[0]

    @property
    def said(self):
        return [c["body"] for c in self.comments.get(self.standing["number"], [])]


def go(hub, began, ended=None):
    times = iter([began, ended or began])
    return watch.one_round(hub, REPO, lambda: next(times))


@pytest.fixture
def hub():
    return Hub()


@pytest.mark.parametrize("label, limit", watch.LIMITS.items())
def test_a_ticket_is_told_of_from_its_limit_on(hub, label, limit):
    hub.ticket(5, ("queue/ready", at(0)), (label, at(1)))
    late = 60 + limit
    assert go(hub, at((late - 1) // 60, (late - 1) % 60))["waiting"] == 0
    assert go(hub, at(late // 60, late % 60))["new"] == 1
    assert "#5 " in hub.said[0] and "@someone" in hub.said[0]


def test_a_thing_is_said_once_and_stays_on_the_list_while_it_waits(hub):
    hub.ticket(5, ("queue/blocked", at(0)))
    for hour in (1, 2, 3):
        go(hub, at(hour))
    assert len(hub.said) == 1
    assert "#5 " in hub.standing["body"]


def test_the_next_stay_in_the_same_place_is_another_thing(hub):
    hub.ticket(5, ("queue/blocked", at(0)))
    go(hub, at(1))
    hub.issues, hub.timelines = [i for i in hub.issues if i["number"] != 5], {}
    hub.ticket(5, ("queue/blocked", at(0)), ("queue/ready", at(1)), ("queue/blocked", at(1, 5)))
    hub.timelines[5][0]["id"] = 500
    assert go(hub, at(1, 34))["new"] == 0
    assert go(hub, at(1, 35))["new"] == 1


@pytest.mark.parametrize("label", ["queue/completed", "bug"])
def test_other_labels_wait_for_nobody(hub, label):
    hub.ticket(5, (label, at(0)))
    assert go(hub, at(23))["waiting"] == 0


def test_a_ticket_sent_to_no_worker_is_not_of_this_queue(hub):
    hub.ticket(5, ("queue/ready", at(0)), agent="question")
    assert go(hub, at(23))["waiting"] == 0


def test_the_ticket_is_opened_once_and_a_quiet_round_only_moves_its_time(hub):
    go(hub, at(1))
    go(hub, at(2))
    assert f"last={at(2)} rounds=2" in hub.standing["body"]
    assert hub.said == []


def test_what_was_not_posted_is_not_said(hub):
    """The comment failed: the time does not move, and the next round says the thing."""
    go(hub, at(1))
    hub.ticket(5, ("queue/blocked", at(1)))
    hub.fail = "POST"
    with pytest.raises(SystemExit):
        go(hub, at(2))
    assert f"last={at(1)} rounds=1" in hub.standing["body"]
    hub.fail = None
    assert go(hub, at(3))["new"] == 1


def test_a_round_cut_short_after_its_comment_does_not_say_it_again(hub):
    go(hub, at(1))
    hub.ticket(5, ("queue/blocked", at(1)))
    hub.fail = "PATCH"
    with pytest.raises(SystemExit):
        go(hub, at(2))
    hub.fail = None
    assert go(hub, at(3))["new"] == 0
    assert len(hub.said) == 1


def test_a_gap_is_told_when_the_watch_comes_back(hub):
    go(hub, at(1))
    assert go(hub, at(3, 59))["gap"] == 179 and hub.said == []
    go(hub, at(6, 59))
    assert len(hub.said) == 1 and at(3, 59) in hub.said[0]


def test_a_gap_is_not_told_again_when_the_round_that_told_it_was_cut_short(hub):
    go(hub, at(1))
    hub.fail = "PATCH"
    with pytest.raises(SystemExit):
        go(hub, at(5))
    hub.fail = None
    go(hub, at(6))
    assert len(hub.said) == 1


def test_a_gap_is_counted_between_the_times_that_are_kept(hub):
    go(hub, at(1))
    assert go(hub, at(3, 59), at(4, 1))["gap"] == 181                        # it began within three hours and ended after
    assert len(hub.said) == 1


def test_the_time_kept_is_the_one_the_round_ended_at(hub):
    hub.ticket(5, ("queue/ready", at(0)))
    assert go(hub, at(0, 59), at(1, 7))["waiting"] == 0                       # what waits is judged at the beginning
    assert f"last={at(1, 7)} " in hub.standing["body"]


def test_a_label_taken_off_again_is_no_place_to_wait_in(hub):
    hub.ticket(5, ("queue/blocked", at(0)))
    off = {"id": 599, "event": "unlabeled", "label": {"name": "queue/blocked"}, "created_at": at(0, 10)}
    hub.timelines[5].append(off)                                             # the list of issues was read before it came off
    assert go(hub, at(3))["waiting"] == 0
    hub.timelines[5].append({"id": 600, "event": "labeled", "label": {"name": "queue/blocked"}, "created_at": at(0, 10)})
    assert go(hub, at(3))["new"] == 1                                        # put on again in the same second
    assert "5:600" in hub.said[0]


def test_of_two_labels_the_one_put_on_last_counts(hub):
    hub.ticket(5, ("queue/ready", at(0)), ("queue/blocked", at(1)))
    hub.issues[0]["labels"].append({"name": "queue/ready"})
    go(hub, at(3))
    assert "`queue/blocked`" in hub.said[0] and "`queue/ready`" not in hub.said[0]
    assert "waits 5:501 " in hub.said[0]


def test_a_label_put_on_after_the_list_was_read_counts(hub):
    """The list still shows ready alone, the timeline already shows blocked beside it."""
    hub.ticket(5, ("queue/ready", at(0)))
    hub.timelines[5].append({"id": 501, "event": "labeled", "label": {"name": "queue/blocked"}, "created_at": at(2, 59)})
    assert go(hub, at(3))["waiting"] == 0


@pytest.mark.parametrize("turned", [False, True])
def test_a_label_put_on_again_in_the_same_second_counts_in_any_order(hub, turned):
    hub.ticket(5, ("queue/blocked", at(0)))
    hub.timelines[5] += [{"id": 501, "event": "unlabeled", "label": {"name": "queue/blocked"}, "created_at": at(1)},
                         {"id": 502, "event": "labeled", "label": {"name": "queue/blocked"}, "created_at": at(1)}]
    if turned:
        hub.timelines[5].reverse()
    go(hub, at(3))
    assert "waits 5:502 " in hub.said[0]


def test_the_order_the_timeline_comes_in_does_not_matter(hub):
    hub.ticket(5, ("queue/ready", at(0)), ("queue/blocked", at(1)))
    hub.issues[0]["labels"].append({"name": "queue/ready"})
    hub.timelines[5].reverse()
    go(hub, at(3))
    assert "`queue/blocked`" in hub.said[0]


def test_a_standing_ticket_that_was_closed_is_opened_again_and_says_nothing_twice(hub):
    hub.ticket(5, ("queue/blocked", at(0)))
    go(hub, at(1))
    hub.standing["state"] = "closed"
    assert go(hub, at(2))["new"] == 0
    assert hub.standing["state"] == "open" and len(hub.said) == 1


def test_every_page_is_read(monkeypatch):
    def run(argv, **_):
        assert "--paginate" in argv and "--slurp" in argv
        return SimpleNamespace(returncode=0, stdout=json.dumps([[1, 2], [3]]), stderr="")
    monkeypatch.setattr(watch.subprocess, "run", run)
    assert watch.gh("GET", "x") == [1, 2, 3]


def test_a_call_that_failed_ends_the_round(monkeypatch):
    monkeypatch.setattr(watch.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=1, stdout="[]", stderr="no"))
    with pytest.raises(SystemExit):
        watch.gh("PATCH", "x", body="y")


@pytest.mark.parametrize("minutes, words", [(179, "179 分钟"), (180, "3 小时"), (2879, "47 小时"), (2880, "2 天")])
def test_a_long_wait_is_told_in_hours_and_days(minutes, words):
    assert watch.long(minutes) == words


def test_a_stranger_can_neither_quiet_the_watch_nor_stand_in_for_its_ticket(hub):
    hub.issues.append({"number": 1, "title": watch.TITLE, "body": "", "labels": [], "user": {"login": "stranger"}})
    hub.ticket(5, ("queue/blocked", at(0)))
    said = go(hub, at(0, 1))
    assert said["ticket"] != 1
    hub.comments[said["ticket"]] = [{"user": {"login": "stranger"}, "body": "<!-- waits 5:500 -->"}]
    assert go(hub, at(1))["new"] == 1
