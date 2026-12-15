"""Dead-man's switch for the local Claude issue poller.

The poller (launchd com.example.claude-issue-poller, ~/.claude/claude-issue-poller/run.sh, woken every
15 minutes) cannot report its own death, so this probe runs as a separate launchd job and judges it from the
files it leaves behind:

  dead        no live dispatcher and run.log untouched for --dead-after (default 30 min):
              launchd stopped waking it, or run.sh dies before it logs anything
  hung        a dispatcher holds the lock but run.log untouched for --hung-after (4.5 h:
              one claude run may take CLAUDE_TIMEOUT = 4 h without writing to run.log)
  stamp_stuck last-run has not moved for --stuck-after (24 h): every wake-up ends with
              gh errors or unfinished work, so new comments keep being re-scanned
  auth        run.sh raised its "claude auth login" alert within the last 2 hours
  run_cap     run.sh refused to start an issue within the last 2 hours because it had reached
              MAX_RUNS_DAY runs in 24 hours (starts/<key>.capped; usually one condition is
              dispatching that issue at every wake-up)

Every wake-up of run.sh appends to run.log ("no work", "starting claude", "stamp kept" ...),
which is why run.log mtime, not last-run, is the heartbeat.

On a problem it opens one incident Issue (fixed title, reused while open), comments again at
most every --renotify hours or when the problem changes, and shows a macOS notification.
When the poller is healthy again it comments the recovery and closes that Issue. The title
starts with "[orchestrator]" so the poller itself never dispatches Claude to it, and the
orchestrator, which reads the repository, is the notification channel. State lives in
<dir>/probe-state.json. --dry-run prints the verdict and touches nothing.
The repository comes from --repo or POLLER_PROBE_REPO; there is no default.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys


TITLE = '[orchestrator] incident: local Claude issue poller liveness alert'
MARK = '<!-- claude -->\n[Claude][poller-probe] '
GH_TIMEOUT = 90
LABEL = 'com.example.claude-issue-poller'


def parse_time(text):
    return datetime.strptime(text.strip(), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def mtime(path):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except FileNotFoundError:
        return None


def lock_alive(directory):
    try:
        pid = int((directory / 'lock' / 'pid').read_text().strip())
    except (FileNotFoundError, ValueError):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def assess(directory, now, dead_after=timedelta(minutes=30), hung_after=timedelta(hours=4, minutes=30),
           stuck_after=timedelta(hours=24), alive=None):
    """Return a list of (kind, detail) problems; empty means healthy."""
    directory = Path(directory)
    alive = lock_alive(directory) if alive is None else alive
    problems = []
    beat = mtime(directory / 'run.log')
    if beat is None:
        problems.append(('dead', 'run.log does not exist'))
    else:
        age = now - beat
        if not alive and age > dead_after:
            problems.append(('dead', 'no dispatcher running, run.log not updated for %s (last %s)'
                             % (span(age), iso(beat))))
        elif alive and age > hung_after:
            problems.append(('hung', 'dispatcher holds the lock but run.log not updated for %s (last %s)'
                             % (span(age), iso(beat))))
    try:
        stamp = parse_time((directory / 'last-run').read_text())
        if now - stamp > stuck_after:
            problems.append(('stamp_stuck', 'last-run stuck at %s, not moved for %s (gh errors or unfinished work, '
                             'see run.log)' % (iso(stamp), span(now - stamp))))
    except (FileNotFoundError, ValueError):
        problems.append(('stamp_stuck', 'last-run missing or unreadable'))
    alert = mtime(directory / 'auth-alert')
    if alert is not None and now - alert < timedelta(hours=2):
        problems.append(('auth', 'Claude CLI login invalid (alert at %s); an operator must run claude auth login '
                         'in a terminal' % iso(alert)))
    capped = []
    for marker in sorted(directory.glob('starts/*.capped')):
        seen = mtime(marker)
        if seen is None or now - seen >= timedelta(hours=2):
            continue
        try:
            ref, count, limit, free = (marker.read_text().strip().split('\t') + ['?'] * 4)[:4]
        except OSError:  # the dispatcher started the issue and removed the marker meanwhile
            continue
        if free.isdigit():
            free = iso(datetime.fromtimestamp(int(free), timezone.utc))
        capped.append('%s had %s runs started in 24 hours (limit %s), no new run before %s'
                      % (ref, count, limit, free))
    if capped:
        problems.append(('run_cap', '; '.join(capped) + '. Usually one condition dispatches the issue at every '
                         'wake-up: check its labels and wait markers'))
    return problems


def iso(when):
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


def span(delta):
    minutes = int(delta.total_seconds() // 60)
    return '%dh%02dm' % divmod(minutes, 60) if minutes >= 60 else '%dm' % minutes


def gh(*args):
    return subprocess.run(('gh',) + args, check=True, capture_output=True, text=True, timeout=GH_TIMEOUT).stdout


def notify(text):
    subprocess.run(['osascript', '-e', 'display notification %s with title "Claude issue poller probe" sound name "Basso"'
                    % json.dumps(text)], capture_output=True, timeout=30)


def find_incident(repo, title=TITLE, gh_call=gh):
    out = gh_call('issue', 'list', '-R', repo, '--state', 'open', '--search', 'in:title "%s"' % title,
                  '--json', 'number,title', '--limit', '20')
    return next((item['number'] for item in json.loads(out) if item['title'] == title), None)


def report(problems, now):
    lines = ['%s alert (%s)' % (', '.join(kind for kind, _ in problems), iso(now)), '']
    lines += ['- **%s**: %s' % (kind, detail) for kind, detail in problems]
    lines += ['', 'Check locally: `tail -50 ~/.claude/claude-issue-poller/run.log`; '
              '`launchctl print gui/$(id -u)/%s`. '
              'Once the poller recovers this probe comments and closes the issue.' % LABEL]
    return '\n'.join(lines)


def act(problems, state, repo, now, renotify, gh_call=gh, notify_call=notify):
    """Open/update/close the incident Issue; return the new state."""
    kinds = sorted(kind for kind, _ in problems)
    if problems:
        number = state.get('incident') or find_incident(repo)
        changed = kinds != state.get('kinds')
        last = state.get('notified')
        due = last is None or now - parse_time(last) >= renotify
        if number is None:
            body = MARK + report(problems, now)
            url = gh_call('issue', 'create', '-R', repo, '--title', TITLE, '--body', body).strip()
            number = int(url.rstrip('/').rsplit('/', 1)[-1])
        elif changed or due:
            gh_call('issue', 'comment', str(number), '-R', repo, '--body', MARK + report(problems, now))
        else:
            return state
        notify_call(', '.join(kinds) + ' - see incident issue %d in %s' % (number, repo))
        return {'incident': number, 'kinds': kinds, 'notified': iso(now)}
    if state.get('incident'):
        gh_call('issue', 'comment', str(state['incident']), '-R', repo,
                '--body', MARK + 'Recovered (%s): run.log heartbeat is fresh, last-run is moving, no login alert, '
                'no issue at the run cap. Closing automatically.' % iso(now))
        gh_call('issue', 'close', str(state['incident']), '-R', repo)
    return {}


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, sort_keys=True))
    tmp.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--dir', default=os.path.expanduser('~/.claude/claude-issue-poller'))
    parser.add_argument('--repo', default=os.environ.get('POLLER_PROBE_REPO'),
                        help='owner/repo for the incident issue (default: $POLLER_PROBE_REPO)')
    parser.add_argument('--renotify-hours', type=float, default=6)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if not args.repo and not args.dry_run:
        parser.error('--repo or POLLER_PROBE_REPO is required')
    directory = Path(args.dir)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    problems = assess(directory, now)
    verdict = 'healthy' if not problems else '; '.join('%s: %s' % p for p in problems)
    print('%s %s' % (iso(now), verdict))
    if args.dry_run:
        return 0
    path = directory / 'probe-state.json'
    try:
        state = json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        state = {}
    try:
        new = act(problems, state, args.repo, now, timedelta(hours=args.renotify_hours))
    except (subprocess.SubprocessError, OSError, ValueError) as error:
        # GitHub unreachable: still tell the operator on screen; state is kept so the next run retries.
        print('incident update failed: %s' % error, file=sys.stderr)
        if problems:
            notify(', '.join(sorted(kind for kind, _ in problems)) + ' (the GitHub incident could not be posted)')
        return 1
    save(path, new)
    return 0


if __name__ == '__main__':
    sys.exit(main())
