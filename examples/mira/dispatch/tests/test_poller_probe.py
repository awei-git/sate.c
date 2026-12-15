"""The poller's dead-man's switch (dispatch/poller_probe.py): verdicts from the poller's files, and the
incident issue it opens, updates and closes. GitHub and notifications are fakes."""
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'poller_probe.py'
SPEC = importlib.util.spec_from_file_location('poller_probe', SCRIPT)
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)


def poller_dir(tmp_path, log_age=timedelta(minutes=5), stamp_age=timedelta(minutes=20), auth_age=None, now=NOW):
    def touch(name, age):
        path = tmp_path / name
        path.write_text('x')
        when = (now - age).timestamp()
        os.utime(path, (when, when))
    if log_age is not None:
        touch('run.log', log_age)
    (tmp_path / 'last-run').write_text(probe.iso(now - stamp_age) + '\n')
    if auth_age is not None:
        touch('auth-alert', auth_age)
    return tmp_path


def kinds(directory, alive=False):
    return [kind for kind, _ in probe.assess(directory, NOW, alive=alive)]


def test_fresh_heartbeat_is_healthy(tmp_path):
    assert kinds(poller_dir(tmp_path)) == []


def test_no_dispatcher_and_silent_log_is_dead(tmp_path):
    assert kinds(poller_dir(tmp_path, log_age=timedelta(minutes=31))) == ['dead']


def test_missing_log_is_dead(tmp_path):
    assert kinds(poller_dir(tmp_path, log_age=None)) == ['dead']


def test_long_claude_run_under_lock_is_not_dead(tmp_path):
    # one claude run may take 4 h without a run.log line
    assert kinds(poller_dir(tmp_path, log_age=timedelta(hours=3)), alive=True) == []


def test_lock_held_past_claude_timeout_is_hung(tmp_path):
    assert kinds(poller_dir(tmp_path, log_age=timedelta(hours=5)), alive=True) == ['hung']


def test_stamp_that_stops_moving_is_reported(tmp_path):
    assert kinds(poller_dir(tmp_path, stamp_age=timedelta(hours=25))) == ['stamp_stuck']


def test_unreadable_stamp_is_reported(tmp_path):
    poller_dir(tmp_path)
    (tmp_path / 'last-run').write_text('yesterday\n')
    assert kinds(tmp_path) == ['stamp_stuck']


def test_recent_auth_alert_is_reported_and_old_one_is_not(tmp_path):
    assert kinds(poller_dir(tmp_path, auth_age=timedelta(minutes=10))) == ['auth']
    assert kinds(poller_dir(tmp_path, auth_age=timedelta(hours=3))) == []


def test_issue_at_the_run_cap_is_reported_while_the_marker_is_fresh(tmp_path):
    directory = poller_dir(tmp_path)
    (directory / 'starts').mkdir()
    (directory / 'starts' / 'o_r_7').write_text('1\n')             # the starts themselves are not markers
    free = int((NOW + timedelta(hours=3)).timestamp())
    for name, ref, age in (('o_r_7', 'o/r#7', timedelta(minutes=10)), ('o_r_8', 'o/r#8', timedelta(hours=3))):
        marker = directory / 'starts' / (name + '.capped')
        marker.write_text('%s\t24\t24\t%d\n' % (ref, free))
        when = (NOW - age).timestamp()
        os.utime(marker, (when, when))
    [(kind, detail)] = probe.assess(directory, NOW, alive=False)
    assert kind == 'run_cap'
    assert 'o/r#7 had 24 runs started in 24 hours (limit 24), no new run before 2026-11-15T15:00:00Z' in detail
    assert 'o/r#8' not in detail                                    # not seen pending for 2 hours: no longer current
    os.utime(directory / 'starts' / 'o_r_7.capped', ((NOW - timedelta(hours=3)).timestamp(),) * 2)
    assert kinds(directory) == []


def test_stale_lock_pid_counts_as_no_dispatcher(tmp_path):
    (tmp_path / 'lock').mkdir()
    (tmp_path / 'lock' / 'pid').write_text('999999')
    assert probe.lock_alive(tmp_path) is False
    (tmp_path / 'lock' / 'pid').write_text(str(os.getpid()))
    assert probe.lock_alive(tmp_path) is True


class FakeGh:
    def __init__(self):
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return 'https://github.com/o/r/issues/77\n' if args[:2] == ('issue', 'create') else ''


def run(problems, state, now=NOW):
    gh, notes = FakeGh(), []
    new = probe.act(problems, state, 'o/r', now, timedelta(hours=6), gh_call=gh, notify_call=notes.append)
    return new, [c[:2] for c in gh.calls], gh.calls, notes


def test_first_problem_opens_incident_with_marker(monkeypatch):
    monkeypatch.setattr(probe, 'find_incident', lambda repo: None)
    new, ops, calls, notes = run([('dead', 'd')], {})
    assert ops == [('issue', 'create')]
    body = calls[0][calls[0].index('--body') + 1]
    assert body.startswith('<!-- claude -->\n')
    assert probe.LABEL in body and 'com.example.' in body
    assert probe.TITLE.startswith('[orchestrator]')  # the poller never dispatches Claude to it
    assert new == {'incident': 77, 'kinds': ['dead'], 'notified': probe.iso(NOW)}
    assert len(notes) == 1


def test_open_incident_is_reused_after_state_loss(monkeypatch):
    monkeypatch.setattr(probe, 'find_incident', lambda repo: 12)
    new, ops, _, _ = run([('dead', 'd')], {})
    assert ops == [('issue', 'comment')] and new['incident'] == 12


def test_find_incident_matches_the_exact_title():
    listing = json.dumps([{'number': 3, 'title': probe.TITLE + ' (old)'}, {'number': 4, 'title': probe.TITLE}])
    assert probe.find_incident('o/r', gh_call=lambda *a: listing) == 4
    assert probe.find_incident('o/r', gh_call=lambda *a: '[]') is None


def test_same_problem_is_not_repeated_before_renotify():
    state = {'incident': 12, 'kinds': ['dead'], 'notified': probe.iso(NOW - timedelta(hours=1))}
    new, ops, _, notes = run([('dead', 'd')], state)
    assert ops == [] and notes == [] and new == state
    _, ops, _, _ = run([('dead', 'd')], dict(state, notified=probe.iso(NOW - timedelta(hours=7))))
    assert ops == [('issue', 'comment')]


def test_changed_problem_comments_at_once():
    state = {'incident': 12, 'kinds': ['dead'], 'notified': probe.iso(NOW - timedelta(minutes=10))}
    new, ops, _, _ = run([('auth', 'a'), ('dead', 'd')], state)
    assert ops == [('issue', 'comment')] and new['kinds'] == ['auth', 'dead']


def test_recovery_comments_and_closes():
    new, ops, calls, _ = run([], {'incident': 12, 'kinds': ['dead'], 'notified': probe.iso(NOW)})
    assert ops == [('issue', 'comment'), ('issue', 'close')] and new == {}
    assert 'Recovered' in calls[0][calls[0].index('--body') + 1]


def test_healthy_without_incident_does_nothing():
    new, ops, _, notes = run([], {})
    assert ops == [] and notes == [] and new == {}


def test_repo_is_required(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv('POLLER_PROBE_REPO', raising=False)
    with pytest.raises(SystemExit) as exit_info:
        probe.main(['--dir', str(tmp_path)])
    assert exit_info.value.code == 2 and 'POLLER_PROBE_REPO' in capsys.readouterr().err


def test_dry_run_prints_the_verdict_and_writes_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv('POLLER_PROBE_REPO', raising=False)
    assert probe.main(['--dir', str(tmp_path), '--dry-run']) == 0
    assert 'dead: run.log does not exist' in capsys.readouterr().out
    assert sorted(p.name for p in tmp_path.iterdir()) == []


def test_main_saves_state_and_keeps_it_when_github_fails(monkeypatch, tmp_path):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    poller_dir(tmp_path, log_age=timedelta(hours=1), now=now)
    monkeypatch.setenv('POLLER_PROBE_REPO', 'example-org/ops')
    gh, notes = FakeGh(), []
    monkeypatch.setattr(probe, 'gh', gh)
    monkeypatch.setattr(probe, 'notify', notes.append)
    monkeypatch.setattr(probe, 'find_incident', lambda repo: None)
    monkeypatch.setattr(probe.act, '__defaults__', (gh, notes.append))
    assert probe.main(['--dir', str(tmp_path)]) == 0
    state = json.loads((tmp_path / 'probe-state.json').read_text())
    assert state['incident'] == 77 and state['kinds'] == ['dead']
    assert gh.calls[0][:4] == ('issue', 'create', '-R', 'example-org/ops')

    def broken(*args):
        raise subprocess.TimeoutExpired('gh', 90)
    monkeypatch.setattr(probe.act, '__defaults__', (broken, notes.append))
    (tmp_path / 'probe-state.json').write_text('{}')
    assert probe.main(['--dir', str(tmp_path)]) == 1
    assert json.loads((tmp_path / 'probe-state.json').read_text()) == {}   # kept for the next run to retry
    assert 'could not be posted' in notes[-1]
