"""The Claude issue poller (dispatch/poller.sh) end to end, against a fake gh and a fake claude.

Covers rate-limit backoff and scan debounce, the incremental issue cache, REST lists with ETags, exec-config
routing, execution receipts, transcript retention and the wait registry.
The script uses BSD date (-v, -r), so the end-to-end tests run on macOS only; the syntax check and the
exec-config parser tests run everywhere.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import time

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'poller.sh'
OWNER = 'example-org'
mac_only = pytest.mark.skipif(platform.system() != 'Darwin', reason='poller.sh uses BSD date')
needs_jq = pytest.mark.skipif(not shutil.which('jq'), reason='needs jq')

ISSUE = '''{"title": "t", "labels": [{"name": "agent/claude"}, {"name": "queue/ready"}],
 "createdAt": "2026-11-20T00:00:00Z", "updatedAt": "2026-11-20T00:00:00Z", "body": "do it", "comments": []}'''

# Fake gh. FAKE_VIEW / FAKE_SEARCH (the REST lists): "ok", "primary" or "secondary". FAKE_UPD: the updatedAt the
# list reports (default: one per issue). Every call is appended to calls.
FAKE_GH = r'''#!/bin/bash
echo "$*" >> "$FAKE/calls"
err() {
  case "$1" in
    primary) echo "GraphQL: API rate limit already exceeded for user ID 1." >&2; exit 1;;
    secondary) echo "HTTP 403: You have exceeded a secondary rate limit." >&2; exit 1;;
  esac
}
case "$1 $2" in
  "api rate_limit") echo "$FAKE_RESET";;
  "api -i")
    # REST list: the agent/claude list has FAKE_N issues plus one PR and one issue of another owner (both
    # dropped); the updated-since list is empty. ETag = hash of the body.
    err "${FAKE_SEARCH:-ok}"
    inm=; path=
    while [ $# -gt 0 ]; do case "$1" in -H) inm=${2#If-None-Match: }; shift 2;; *) path=$1; shift;; esac; done
    body='[]'
    case "$path" in *agent/claude*)
      body=$({ for n in $(seq 1 ${FAKE_N:-3}); do
                 printf '{"number":%s,"updated_at":"%s","repository":{"full_name":"example-org/x","owner":{"login":"example-org"}}}\n' \
                   $n "${FAKE_UPD:-2026-11-20T0$n:00:00Z}"; done
               echo '{"number":99,"updated_at":"x","pull_request":{},"repository":{"full_name":"example-org/x","owner":{"login":"example-org"}}}'
               echo '{"number":98,"updated_at":"x","repository":{"full_name":"other/y","owner":{"login":"other"}}}'
             } | jq -s -c .);;
    esac
    etag="W/\"$(printf '%s' "$body" | shasum | cut -c1-40)\""
    if [ "$inm" = "$etag" ]; then
      printf 'HTTP/2.0 304 Not Modified\r\nEtag: %s\r\n\r\n' "$etag"; echo "gh: HTTP 304" >&2; exit 1
    fi
    printf 'HTTP/2.0 200 OK\r\nEtag: %s\r\nX-Ratelimit-Resource: core\r\n\r\n%s\n' "$etag" "$body";;
  "issue view")
    err "${FAKE_VIEW:-ok}"
    cat "$FAKE/issue.json";;
  "api repos/"*)
    # the receipt's check for Claude comments since the run started: FAKE_POSTED is the count, "fail" errors
    [ "${FAKE_POSTED:-1}" = fail ] && { echo "HTTP 502" >&2; exit 1; }
    echo "${FAKE_POSTED:-1}";;
  "issue comment")
    while [ $# -gt 0 ]; do case "$1" in --body-file) cat "$2" >> "$FAKE/comments"; shift 2;; *) shift;; esac; done;;
  *) echo "unexpected gh $*" >&2; exit 2;;
esac
'''
# Fake claude: logs each run's prompt and --model/--effort/--session-id, and writes a transcript where the real
# CLI would (CLAUDE_PROJECTS), with the model and effort it was given (FAKE_ACTUAL overrides the model).
FAKE_CLAUDE = r'''#!/bin/bash
case "$1" in
  auth) echo '{"loggedIn": true}';;
  -p)
    echo started >> "$FAKE/runs"
    printf '%s\n' "$2" > "$FAKE/prompt"
    model=; effort=; sid=
    while [ $# -gt 0 ]; do case "$1" in
      --model) model=$2; shift 2;; --effort) effort=$2; shift 2;; --session-id) sid=$2; shift 2;; *) shift;; esac; done
    echo "$model $effort $sid" >> "$FAKE/args"
    [ -n "$sid" ] && [ -z "$FAKE_NO_TRANSCRIPT" ] || exit 0
    m=${FAKE_ACTUAL:-$model}
    for id in a b a; do  # the CLI writes one line per content block: the same message id repeats
      printf '{"type":"assistant","effort":"%s","message":{"id":"%s","model":"%s"}}\n' "$effort" "$id" "$m"
    done > "$CLAUDE_PROJECTS/$sid.jsonl"
    echo '{"type":"assistant","message":{"id":"c","model":"<synthetic>"}}' >> "$CLAUDE_PROJECTS/$sid.jsonl";;
esac
'''

# Fake osascript: the login alert is recorded instead of shown on screen.
FAKE_OSASCRIPT = '#!/bin/bash\necho "$*" >> "$FAKE/notified"\n'


@pytest.fixture
def poller(tmp_path):
    fake = tmp_path / 'fake'
    state = tmp_path / 'state'
    projects = tmp_path / 'projects'
    fake.mkdir()
    state.mkdir()
    projects.mkdir()
    for name, body in (('gh', FAKE_GH), ('claude', FAKE_CLAUDE), ('osascript', FAKE_OSASCRIPT)):
        (fake / name).write_text(body)
        (fake / name).chmod(0o755)
    (fake / 'issue.json').write_text(ISSUE)
    (state / 'prompt.md').write_text('prompt\n')
    (state / 'last-run').write_text('2026-11-20T00:00:00Z\n')
    reset = int(time.time()) + 600

    def run(**env):
        full = dict(os.environ, POLLER_DIR=str(state), GH=str(fake / 'gh'), CLAUDE=str(fake / 'claude'),
                    OSASCRIPT=str(fake / 'osascript'),
                    GITHUB_OWNER=OWNER, FAKE=str(fake), CLAUDE_PROJECTS=str(projects),
                    CLAUDE_PROJECTS_ROOT=str(tmp_path / 'root'), FAKE_RESET=str(reset), TICK='1', MIN_SCAN_GAP='3',
                    LC_ALL='C', LANG='C')  # launchd's locale
        full.pop('DRY', None)
        full.update(env)
        subprocess.run(['bash', str(SCRIPT)], env=full, timeout=120, check=True)
        calls = (fake / 'calls').read_text().splitlines() if (fake / 'calls').exists() else []
        runs = (fake / 'runs').read_text().splitlines() if (fake / 'runs').exists() else []
        (fake / 'calls').unlink(missing_ok=True)
        (fake / 'runs').unlink(missing_ok=True)
        return calls, runs

    run.state, run.reset, run.fake = state, reset, fake
    return run


def views(calls):
    return [c for c in calls if c.startswith('issue view')]


def test_script_parses():
    subprocess.run(['bash', '-n', str(SCRIPT)], check=True)


def test_owner_is_required(tmp_path):
    """No default owner: without GITHUB_OWNER the poller scans nothing and exits 2, in DRY mode too."""
    fake = tmp_path / 'gh'
    fake.write_text('#!/bin/bash\necho "$*" >> "%s"\n' % (tmp_path / 'calls'))
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != 'GITHUB_OWNER'}
    for extra in ({}, {'DRY': '1'}):
        r = subprocess.run(['bash', str(SCRIPT)], env=dict(env, POLLER_DIR=str(tmp_path), GH=str(fake), **extra),
                           capture_output=True, text=True, timeout=30)
        assert r.returncode == 2 and 'GITHUB_OWNER' in r.stderr
    assert not (tmp_path / 'calls').exists() and not (tmp_path / 'lock').exists()


@mac_only
def test_dry_run_lists_pending_without_lock_or_claude(poller):
    calls, runs = poller(FAKE_N='1', DRY='1')
    assert runs == [] and len(views(calls)) == 1
    assert not (poller.state / 'lock').exists()
    assert (poller.state / 'last-run').read_text().strip() == '2026-11-20T00:00:00Z'


@mac_only
def test_primary_limit_stops_scan_at_first_error_and_waits_for_reset(poller):
    calls, runs = poller(FAKE_VIEW='primary')
    assert len(views(calls)) == 1          # not one failing call per issue
    assert 'api rate_limit' in ' '.join(calls)
    assert runs == []
    assert (poller.state / 'backoff-until').read_text().strip() == str(poller.reset)
    assert (poller.state / 'last-run').read_text().strip() == '2026-11-20T00:00:00Z'  # stamp kept

    # the next wake-up inside the backoff makes no GitHub call at all
    calls, runs = poller()
    assert calls == [] and runs == []
    assert 'scan skipped' in (poller.state / 'run.log').read_text()


@mac_only
def test_search_limit_skips_views(poller):
    calls, runs = poller(FAKE_SEARCH='primary')
    assert views(calls) == [] and runs == []
    assert (poller.state / 'backoff-until').exists()


@mac_only
def test_secondary_limit_backs_off_60s_then_doubles(poller):
    before = int(time.time())
    poller(FAKE_VIEW='secondary')
    until = int((poller.state / 'backoff-until').read_text())
    assert before + 60 <= until <= int(time.time()) + 60
    assert (poller.state / 'backoff-until.secs').read_text().strip() == '60'

    (poller.state / 'backoff-until').write_text('0\n')  # let it expire
    poller(FAKE_VIEW='secondary')
    assert (poller.state / 'backoff-until.secs').read_text().strip() == '120'

    (poller.state / 'backoff-until').write_text('0\n')
    poller()                                             # a clean scan resets the doubling
    assert not (poller.state / 'backoff-until.secs').exists()


@mac_only
def test_finished_run_rescans_after_the_gap_and_starts_the_next_issue(poller):
    (poller.state / 'max-par').write_text('1\n')
    calls, runs = poller(FAKE_N='2')
    lists = [c for c in calls if c.startswith('api -i')]
    assert len(runs) == 2                 # the second issue was started in the same wake-up
    assert len(lists) >= 4                # two scans (two lists each)
    log = (poller.state / 'run.log').read_text()
    assert 'rate limit' not in log


@mac_only
def test_live_lock_holder_means_no_second_dispatcher(poller):
    """A lock whose pid is a live run.sh makes a new start exit at once, without a scan."""
    holder = subprocess.Popen(['/bin/bash', '-c', 'sleep 5; :', 'run.sh'])  # '; :' keeps bash from exec'ing sleep
    try:
        (poller.state / 'lock').mkdir()
        (poller.state / 'lock/pid').write_text(str(holder.pid))
        calls, runs = poller()
        assert calls == [] and runs == []
    finally:
        holder.kill(); holder.wait()
    # once the holder is gone the lock is stale and is taken over
    calls, runs = poller(FAKE_N='1')
    assert runs and not (poller.state / 'lock').exists()


# The incremental cache must not lose a comment for good when search or issue view lag.
# The issue is done (queue/completed, Claude delivered); an orchestrator comment newer than Claude's reply is
# a new-comment.
def done_issue(updated, orch_at=None):
    comments = [{'createdAt': '2026-11-19T00:00:00Z', 'body': '<!-- claude -->\n[Claude] Delivered.'}]
    if orch_at:
        comments.append({'createdAt': orch_at, 'body': '[orchestrator] please add one more test'})
    return json.dumps({'title': 't', 'labels': [{'name': 'agent/claude'}, {'name': 'queue/completed'}],
                       'createdAt': '2026-11-18T00:00:00Z', 'updatedAt': updated, 'body': 'do it',
                       'comments': comments})


def ago(seconds):
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')


@mac_only
def test_comment_hidden_by_lagging_search_is_seen_on_a_later_scan(poller):
    fake = poller.fake
    old, new = '2026-11-19T00:00:00Z', ago(30)
    (fake / 'issue.json').write_text(done_issue(old))
    calls, runs = poller(FAKE_N='1', FAKE_UPD=old)           # nothing to do; the issue is cached
    assert len(views(calls)) == 1 and runs == []

    # the orchestrator comments a minute before the wake-up, but the list still shows the old updatedAt: the
    # cached copy is used and the comment is not seen. The stamp still moves.
    orch_at = ago(60)
    (fake / 'issue.json').write_text(done_issue(new, orch_at))
    calls, runs = poller(FAKE_N='1', FAKE_UPD=old)
    assert views(calls) == [] and runs == []
    assert (poller.state / 'last-run').read_text().strip() < orch_at   # 10 minutes back, not past the comment

    # the list catches up: the comment is picked up instead of being lost behind the stamp
    calls, runs = poller(FAKE_N='1', FAKE_UPD=new)
    assert len(views(calls)) >= 1 and runs
    assert 'new-comment' in (poller.state / 'run.log').read_text()


@mac_only
def test_view_that_missed_the_comment_is_not_cached_under_the_new_updated_at(poller):
    fake = poller.fake
    old, new = '2026-11-19T00:00:00Z', ago(30)
    orch_at = ago(60)
    # the list already has the new updatedAt, issue view read a replica without the comment
    (fake / 'issue.json').write_text(done_issue(old))
    calls, runs = poller(FAKE_N='1', FAKE_UPD=new)
    assert len(views(calls)) == 1 and runs == []
    assert (poller.state / f'cache/{OWNER}_x_1.json.upd').read_text().strip() == old

    # the next scan does not trust the copy (its updatedAt is older than the list's) and fetches again
    (fake / 'issue.json').write_text(done_issue(new, orch_at))
    calls, runs = poller(FAKE_N='1', FAKE_UPD=new)
    assert len(views(calls)) >= 1 and runs
    assert 'new-comment' in (poller.state / 'run.log').read_text()

    # once the copy matches, it is used again
    assert (poller.state / f'cache/{OWNER}_x_1.json.upd').read_text().strip() == new
    calls, runs = poller(FAKE_N='1', FAKE_UPD=new)
    assert views(calls) == []


def lists(calls):
    return [c for c in calls if c.startswith('api -i')]


@mac_only
def test_lists_replace_search_and_drop_prs_and_other_owners(poller):
    calls, runs = poller(FAKE_N='2')
    assert not [c for c in calls if c.startswith('search')]
    assert len(lists(calls)) >= 2
    assert {c.split()[2] for c in views(calls)} == {'1', '2'}   # not the pull request (99) or the other owner's issue (98)
    assert len(runs) == 2


@mac_only
def test_unchanged_lists_are_asked_with_the_etag_and_answer_304(poller):
    fake = poller.fake
    (fake / 'issue.json').write_text(done_issue('2026-11-19T00:00:00Z'))
    calls, runs = poller(FAKE_N='1', FAKE_UPD='2026-11-19T00:00:00Z')
    assert len(lists(calls)) == 2 and not any('If-None-Match' in c for c in lists(calls))
    assert 'lists 2 changed 0 not modified' in (poller.state / 'run.log').read_text()

    calls, runs = poller(FAKE_N='1', FAKE_UPD='2026-11-19T00:00:00Z')
    assert len(lists(calls)) == 2 and all('If-None-Match: W/' in c for c in lists(calls))
    assert views(calls) == [] and runs == []          # served from the copies, no error, stamp moves
    log = (poller.state / 'run.log').read_text()
    assert 'lists 0 changed 2 not modified' in log and 'failed' not in log and 'stamp kept' not in log

    # a new comment moves updated_at: the list changes, the issue is fetched and picked up
    new = ago(30)
    (fake / 'issue.json').write_text(done_issue(new, ago(60)))
    calls, runs = poller(FAKE_N='1', FAKE_UPD=new)
    assert len(views(calls)) >= 1 and runs
    assert 'lists 1 changed 1 not modified' in (poller.state / 'run.log').read_text()


@mac_only
def test_etag_without_its_copy_is_not_sent(poller):
    poller(FAKE_N='1')
    for f in (poller.state / 'cache').glob('list-*.json'):
        f.unlink()
    calls, _ = poller(FAKE_N='1')
    first_scan = lists(calls)[:2]   # later scans (after the run) may send the ETags the first one stored
    assert len(first_scan) == 2 and not any('If-None-Match' in c for c in first_scan)


# Issues without agent/claude: picked up only when a comment names Claude, or a new body mentions Claude and
# the title is not tagged for another agent. Orchestrator notes marked "no dispatch" never count.
def unlabeled_issue(title='t', body='do it', created='2026-11-18T00:00:00Z', comment=None):
    comments = [{'createdAt': ago(60), 'body': comment}] if comment else []
    return json.dumps({'title': title, 'labels': [], 'createdAt': created, 'updatedAt': ago(60), 'body': body,
                       'comments': comments})


@mac_only
@pytest.mark.parametrize('issue,dispatched', [
    (unlabeled_issue(comment='@claude can you check the retry budget?'), True),
    (unlabeled_issue(comment='Please assign the flaky test to Claude.'), True),
    (unlabeled_issue(comment='Orchestrator note (no dispatch): @claude for later'), False),
    (unlabeled_issue(comment='Claude might like this one'), False),       # mentions Claude, names nobody
    (unlabeled_issue(body='Claude, please look at this', created=ago(120)), True),
    (unlabeled_issue(title='[codex] fix it', body='codex owns this; do not wait for Claude', created=ago(120)), False),
])
def test_unlabeled_issue_needs_a_mention(poller, issue, dispatched):
    (poller.fake / 'issue.json').write_text(issue)
    (poller.state / 'last-run').write_text(ago(3600) + '\n')
    _, runs = poller(FAKE_N='1')
    assert bool(runs) == dispatched
    if dispatched:
        assert '\tmention' in (poller.fake / 'prompt').read_text()


# Exec-config routing (dispatch protocol). The parser is JQ_EXEC in the script; the vectors below cover clean
# configs and the broken blocks that must fall back and say why.
JQ_EXEC = re.search(r"^JQ_EXEC='(.*?)'$", SCRIPT.read_text(), re.S | re.M).group(1)


def exec_cfg(body, comments=()):
    issue = {'body': body, 'comments': [{'body': c} for c in comments]}
    out = subprocess.run(['jq', '-r', JQ_EXEC], input=json.dumps(issue), capture_output=True, text=True, check=True)
    return out.stdout.rstrip('\n').split('\t')


def block(*lines):
    return 'Task\n\n```exec-config\n' + '\n'.join(lines) + '\n```\n'


CLAUDE_COMMENT = '<!-- claude -->\n[Claude] Claimed\n' + block('model: opus', 'effort: low')


@needs_jq
@pytest.mark.parametrize('body,comments,want', [
    ('no config', (), ['claude-opus-5-5', 'medium', 'default']),
    (block('model: fable', 'effort: high'), (), ['claude-fable-5-2', 'high', 'config']),
    (block('model: opus', 'effort: low'), (), ['claude-opus-5-5', 'low', 'config']),
    (block('MODEL: `Fable`', 'Effort: "HIGH"'), (), ['claude-fable-5-2', 'high', 'config']),
    (block("model: 'fable'", 'effort: low').replace('\n', '\r\n'), (), ['claude-fable-5-2', 'low', 'config']),
    (block('model: fable', 'effort: high'), ('[orchestrator] downgrade\n' + block('model: opus', 'effort: low'),),
     ['claude-opus-5-5', 'low', 'config']),                       # a re-dispatch comment overrides the body
    (block('model: fable', 'effort: high'), (CLAUDE_COMMENT,), ['claude-fable-5-2', 'high', 'config']),
    (block('model: fable', 'effort: high'), ('<!-- claude-receipt -->\n' + block('model: opus'),),
     ['claude-fable-5-2', 'high', 'config']),                     # receipts are not a config source either
    ('```cheap-task\nmodel: fable\neffort: low\nprompt: x\n```', (), ['claude-fable-5-2', 'low', 'config']),
    ('```cheap-task\nprompt: x\n```', (), ['claude-opus-5-5', 'medium', 'default']),
])
def test_exec_config_resolves(body, comments, want):
    got = exec_cfg(body, comments)
    assert got[:3] == want
    if want[2] == 'config' and want[:2] != ['claude-opus-5-5', 'medium']:
        assert len(got) == 3 or got[3] == ''                     # clean config: no fallback note


@needs_jq
@pytest.mark.parametrize('body,want,note', [
    (block('model: sonnet', 'effort: max'), ['claude-opus-5-5', 'medium', 'config'], 'sonnet'),
    (block('model: deepseek-flash', 'effort: high'), ['claude-opus-5-5', 'high', 'config'], 'belongs to deepseek'),
    (block('model: glm-flash', 'effort: low'), ['claude-opus-5-5', 'low', 'config'], '`glm-flash` not in fable|opus'),
    (block('effort: low'), ['claude-opus-5-5', 'low', 'config'], 'no model given'),
    (block('model: fable', 'effort high'), ['claude-fable-5-2', 'medium', 'config'], 'unreadable line `effort high`'),
    (block('model: fable', 'provider: x'), ['claude-fable-5-2', 'medium', 'config'], '`provider: x`'),
    ('Task\n```exec-config\nmodel: fable\neffort: high\n', ['claude-opus-5-5', 'medium', 'default'], 'no closing'),
    ('no config', ['claude-opus-5-5', 'medium', 'default'], 'no exec-config block'),
])
def test_bad_exec_config_falls_back_and_says_why(body, want, note):
    got = exec_cfg(body)
    assert got[:3] == want and note in got[3]


def exec_issue(body):
    return json.dumps({'title': 't', 'labels': [{'name': 'agent/claude'}, {'name': 'queue/ready'}],
                       'createdAt': '2026-11-20T00:00:00Z', 'updatedAt': '2026-11-20T00:00:00Z',
                       'body': body, 'comments': []})


@mac_only
@pytest.mark.parametrize('cfg,model,effort', [(('model: fable', 'effort: high'), 'claude-fable-5-2', 'high'),
                                              (('model: opus', 'effort: low'), 'claude-opus-5-5', 'low')])
def test_run_gets_model_effort_and_posts_receipt_of_what_actually_ran(poller, cfg, model, effort):
    fake = poller.fake
    (fake / 'issue.json').write_text(exec_issue(block(*cfg)))
    _, runs = poller(FAKE_N='1')
    assert len(runs) == 1
    m, e, sid = (fake / 'args').read_text().split()
    assert (m, e) == (model, effort) and re.fullmatch(r'[0-9a-f-]{36}', sid)
    prompt = (fake / 'prompt').read_text()
    assert f'Execution config for this run: model {model}, effort {effort} (source: config)' in prompt
    assert f'"Execution: model {model}, effort {effort} (from exec-config)"' in prompt
    receipt = (fake / 'comments').read_text()
    assert receipt.startswith('<!-- claude-receipt -->\n[Claude poller] Execution receipt:')
    assert f'actual {model}/{effort} x2;' in receipt                # deduped by message id, <synthetic> dropped
    assert f'`--model {model} --effort {effort}` (source config)' in receipt and sid in receipt
    log = (poller.state / 'run.log').read_text()
    assert f'{model}/{effort} (config) session {sid}' in log and f'actual {model}/{effort} x2' in log


@mac_only
def test_receipt_reports_actual_model_not_the_requested_one(poller):
    fake = poller.fake
    (fake / 'issue.json').write_text(exec_issue(block('model: fable', 'effort: high')))
    poller(FAKE_N='1', FAKE_ACTUAL='claude-opus-5-5')             # e.g. the CLI fell back to another model
    receipt = (fake / 'comments').read_text()
    assert 'actual claude-opus-5-5/high x2' in receipt and '--model claude-fable-5-2' in receipt


@mac_only
def test_bad_block_runs_on_fallback_and_says_so_in_prompt_and_receipt(poller):
    fake = poller.fake
    (fake / 'issue.json').write_text(exec_issue(block('model: sonnet', 'effort: high')))
    poller(FAKE_N='1')
    assert (fake / 'args').read_text().split()[:2] == ['claude-opus-5-5', 'high']
    assert '`sonnet` not in fable|opus, using opus' in (fake / 'prompt').read_text()
    assert '`sonnet` not in fable|opus, using opus' in (fake / 'comments').read_text()


@mac_only
def test_no_block_falls_back_and_missing_transcript_is_not_claimed(poller):
    fake = poller.fake
    poller(FAKE_N='1', FAKE_NO_TRANSCRIPT='1')
    assert (fake / 'args').read_text().split()[:2] == ['claude-opus-5-5', 'medium']
    receipt = (fake / 'comments').read_text()
    assert 'actual unverified' in receipt and '(source default); no exec-config block in the thread' in receipt


@mac_only
def test_receipt_is_not_a_new_comment(poller):
    fake = poller.fake
    issue = json.loads(done_issue(ago(30)))
    issue['comments'].append({'createdAt': ago(20), 'body': '<!-- claude-receipt -->\n[Claude poller] Execution receipt: ...'})
    (fake / 'issue.json').write_text(json.dumps(issue))
    (poller.state / 'last-run').write_text(ago(3600) + '\n')
    calls, runs = poller(FAKE_N='1', FAKE_UPD=issue['updatedAt'])
    assert runs == [] and not (fake / 'comments').exists()


@mac_only
def test_no_receipt_switch(poller):
    fake = poller.fake
    (poller.state / 'no-receipt').touch()
    poller(FAKE_N='1')
    assert not (fake / 'comments').exists()
    assert f'receipt {OWNER}/x#1: actual claude-opus-5-5/medium x2' in (poller.state / 'run.log').read_text()


@mac_only
def test_run_that_left_no_claude_comment_gets_no_receipt(poller):
    # a weekly thread kept at queue/ready is dispatched every wake-up and each run rightly posts nothing;
    # those runs must not leave a receipt each.
    fake = poller.fake
    calls, runs = poller(FAKE_N='1', FAKE_POSTED='0')
    assert len(runs) == 1 and not (fake / 'comments').exists()
    check = [c for c in calls if c.startswith(f'api repos/{OWNER}/x/issues/1/comments?since=')]
    assert len(check) == 1 and re.search(r'since=\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ&', check[0])
    log = (poller.state / 'run.log').read_text()
    assert f'receipt {OWNER}/x#1: actual claude-opus-5-5/medium x2' in log      # the log line stays
    assert f'receipt {OWNER}/x#1: no Claude comment since the run started, not posted' in log


@mac_only
def test_receipt_posted_when_the_comment_check_fails(poller):
    fake = poller.fake
    poller(FAKE_N='1', FAKE_POSTED='fail')
    assert (fake / 'comments').read_text().startswith('<!-- claude-receipt -->')


# Transcripts are kept 90 days ($D/transcript-days overrides), pruned once a day, and only files named by a
# session UUID go; memory/ and the index stay however old they are.
@mac_only
def test_transcripts_older_than_retention_are_pruned_once_a_day(poller):
    root = poller.state.parent / 'root'
    proj = root / '-private-tmp'
    old_id, new_id, orphan_id, live_orphan = ('%08d-0000-4000-8000-aaaaaaaaaaaa' % i for i in range(4))
    old_t = time.time() - 91 * 86400
    files = {
        'old': proj / (old_id + '.jsonl'), 'old_sub': proj / old_id / 'subagents' / 'a.jsonl',
        'new': proj / (new_id + '.jsonl'), 'new_sub': proj / new_id / 'tool-results' / 'x.txt',
        'orphan': proj / orphan_id / 'subagents' / 'b.jsonl', 'live_orphan': proj / live_orphan / 'c.json',
        'memory': proj / 'memory' / 'MEMORY.md', 'index': root / '-home-x' / 'sessions-index.json',
        'other': proj / 'notes.jsonl',
    }
    for name, f in files.items():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('x')
        if name not in ('new', 'new_sub', 'live_orphan'):
            os.utime(f, (old_t, old_t))
    poller()
    gone = {n for n, f in files.items() if not f.exists()}
    assert gone == {'old', 'old_sub', 'orphan'}
    assert not (proj / old_id).exists() and not (proj / orphan_id).exists()
    log = (poller.state / 'run.log').read_text()
    assert 'transcripts: kept 90d' in log and 'removed 1 sessions and 1 orphan dirs' in log

    # same day: no second pass; a lower number from the override file applies on the next day's pass
    files['new'].touch()
    os.utime(files['new'], (time.time() - 10 * 86400,) * 2)
    poller()
    assert files['new'].exists()
    (poller.state / 'transcript-days').write_text('7\n')
    os.utime(poller.state / 'transcripts-pruned', (time.time() - 2 * 86400,) * 2)
    poller()
    assert not files['new'].exists() and files['memory'].exists() and files['index'].exists()
    assert 'kept 7d' in (poller.state / 'run.log').read_text()


@mac_only
def test_runs_get_the_retention_as_cli_setting(poller):
    fake = poller.fake
    body = (fake / 'claude').read_text()
    (fake / 'claude').write_text(body.replace('model=; effort=; sid=', 'printf "%s\\n" "$@" > "$FAKE/argv"; model=; effort=; sid='))
    poller(FAKE_N='1')
    argv = (fake / 'argv').read_text().splitlines()
    assert argv[argv.index('--settings') + 1] == '{"cleanupPeriodDays": 90}'


@mac_only
def test_logged_out_cli_starts_nothing_and_keeps_the_stamp(poller):
    fake = poller.fake
    body = (fake / 'claude').read_text()
    (fake / 'claude').write_text(body.replace('''echo '{"loggedIn": true}';;''', '''echo '{"loggedIn": false}';;'''))
    calls, runs = poller(FAKE_N='1')
    assert runs == []
    log = (poller.state / 'run.log').read_text()
    assert 'an operator must run: claude auth login' in log and 'stamp kept' in log
    assert 'claude auth login' in (fake / 'notified').read_text()
    assert (poller.state / 'last-run').read_text().strip() == '2026-11-20T00:00:00Z'


# Wait registry: Claude's last comment registers a wait; the poller parks, wakes and cancels on it.
def wait_marker(key='k', kind='not_before', gen=1, v=1, **f):
    w = dict(key=key, kind=kind, gen=gen, not_before=None, until=None, on_timeout='remind', checkpoint='branch x')
    w.update(f)
    return f'<!-- wait v={v} {json.dumps(w)} -->'


def wait_issue(*markers, labels=('agent/claude', 'queue/ready'), orch=None, earlier=()):
    comments = [{'createdAt': t, 'body': f'<!-- claude -->\n[Claude] Waiting\n{m}'} for t, m in earlier]
    comments.append({'createdAt': ago(7200), 'body': '<!-- claude -->\n[Claude] Waiting: ...\n' + '\n'.join(markers)})
    if orch:
        comments.append({'createdAt': ago(60), 'body': orch})
    return json.dumps({'title': 't', 'labels': [{'name': n} for n in labels], 'createdAt': '2026-11-18T00:00:00Z',
                       'updatedAt': ago(60), 'body': 'do it', 'comments': comments})


def run_wait(poller, issue):
    fake = poller.fake
    (fake / 'issue.json').write_text(issue)
    (poller.state / 'last-run').write_text(ago(3600) + '\n')
    _, runs = poller(FAKE_N='1')
    prompt = (fake / 'prompt').read_text() if runs else ''
    (fake / 'prompt').unlink(missing_ok=True)
    return runs, prompt, (poller.state / 'run.log').read_text()


def iso(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%SZ')


REASONS = '(issue<TAB>reason):'


@mac_only
def test_wait_not_before_in_future_parks_queue_ready(poller):
    runs, _, log = run_wait(poller, wait_issue(wait_marker(not_before=iso(3600))))
    assert runs == []
    assert 'parked key=k gen=1 until' in log and 'starting claude' not in log


@mac_only
def test_wait_not_before_passed_dispatches_once_as_due(poller):
    runs, prompt, _ = run_wait(poller, wait_issue(wait_marker(not_before=iso(-60))))
    assert len(runs) == 1
    assert 'due key=k gen=1' in prompt and 'queue/ready' not in prompt.split(REASONS)[1]


@mac_only
def test_human_comment_still_wakes_a_parked_issue(poller):
    runs, prompt, _ = run_wait(poller, wait_issue(wait_marker(not_before=iso(3600)),
                                                  orch='[orchestrator] the human says do it now'))
    assert len(runs) == 1 and 'parked-woken-by-comment key=k gen=1' in prompt


@mac_only
def test_wait_for_decision_drops_queue_ready_and_wakes_on_signal(poller):
    m = wait_marker(key='human-decision', kind='human_decision', gen=3)
    runs, _, log = run_wait(poller, wait_issue(m))
    assert runs == [] and 'waiting key=human-decision gen=3 kind=human_decision' in log
    runs, prompt, _ = run_wait(poller, wait_issue(m, orch='[orchestrator] decision: accepted'))
    assert len(runs) == 1 and 'new-comment, wake key=human-decision gen=3' in prompt


@mac_only
def test_signal_for_an_older_gen_is_not_a_new_comment(poller):
    m = wait_marker(key='a', kind='approval', gen=3)
    runs, _, _ = run_wait(poller, wait_issue(m, orch='<!-- signal key=a gen=2 -->\n[orchestrator] approved (old card)'))
    assert runs == []
    runs, _, _ = run_wait(poller, wait_issue(m, orch='<!-- signal key=a gen=3 -->\n[orchestrator] approved'))
    assert len(runs) == 1


@mac_only
def test_wait_superseded_by_a_higher_gen_is_cancelled(poller):
    # the last comment re-posts gen 1 of a key Claude already moved to gen 2: stale, so the wait does not gate
    old = wait_marker(key='k', kind='not_before', gen=2, not_before=iso(3600))
    runs, prompt, _ = run_wait(poller, wait_issue(wait_marker(gen=1, not_before=iso(3600)), earlier=[(ago(9000), old)]))
    assert len(runs) == 1 and 'queue/ready' in prompt


@mac_only
def test_completed_cancels_the_wait(poller):
    m = wait_marker(not_before=iso(3600))
    runs, _, log = run_wait(poller, wait_issue(m, labels=('agent/claude', 'queue/completed'),
                                               orch='[orchestrator] one more thing'))
    assert len(runs) == 1 and 'parked' not in log


@mac_only
def test_unknown_wait_version_is_never_dispatched(poller):
    runs, _, log = run_wait(poller, wait_issue(wait_marker(v=2), orch='[orchestrator] continue'))
    assert runs == [] and 'wait marker v=2 not understood, not dispatched' in log


@mac_only
@pytest.mark.parametrize('on_timeout,dispatched', [('blocked', True), ('expire', True), ('remind', False)])
def test_overdue_wait_follows_on_timeout(poller, on_timeout, dispatched):
    m = wait_marker(key='r', kind='agent_reply', until=iso(-60), on_timeout=on_timeout)
    runs, prompt, log = run_wait(poller, wait_issue(m))
    assert bool(runs) == dispatched
    if dispatched:
        assert f'wait-timeout key=r gen=1 (on_timeout={on_timeout})' in prompt
    else:
        assert 'on_timeout=remind is not dispatched' in log


@mac_only
def test_unreadable_marker_is_logged_and_changes_nothing(poller):
    runs, prompt, log = run_wait(poller, wait_issue('<!-- wait v=1 {"key": oops} -->'))
    assert len(runs) == 1 and 'queue/ready' in prompt and 'unreadable wait marker' in log


@mac_only
def test_wait_settled_by_a_later_claude_comment(poller):
    issue = json.loads(wait_issue(wait_marker(not_before=iso(3600))))
    issue['comments'].append({'createdAt': ago(600), 'body': '<!-- claude -->\n[Claude] Delivered.'})
    runs, prompt, log = run_wait(poller, json.dumps(issue))
    assert len(runs) == 1 and 'parked' not in log            # no marker in the last comment: behaves as before


# Run cap across wake-ups (MAX_RUNS_DAY): MAX_RUNS bounds one wake-up, and a thread whose condition holds at every
# wake-up used to get a run every 15 minutes. Starts are counted per issue over a rolling 24 hours in starts/<key>.
KEY = 'example-org_x_1'


def seed_starts(poller, ages):
    """Issue 1 was started once for each age, that many seconds ago."""
    (poller.state / 'starts').mkdir(exist_ok=True)
    now = int(time.time())
    (poller.state / 'starts' / KEY).write_text(''.join(f'{now - age}\n' for age in ages))


def cap_lines(poller):
    return [line for line in (poller.state / 'run.log').read_text().splitlines() if 'run cap:' in line]


@mac_only
def test_run_cap_counts_starts_across_wake_ups(poller):
    (poller.state / 'max-runs-day').write_text('2\n')
    for _ in range(2):                                   # queue/ready and Claude never comments: one run per wake-up
        calls, runs = poller(FAKE_N='1')
        assert len(runs) == 1
    assert len((poller.state / 'starts' / KEY).read_text().split()) == 2 and cap_lines(poller) == []

    calls, runs = poller(FAKE_N='1')                     # third wake-up: at the cap
    assert runs == []
    [line] = cap_lines(poller)
    assert 'example-org/x#1 (queue/ready) had 2 runs started in the last 24h (limit 2), not started' in line
    ref, n, cap, free = (poller.state / 'starts' / f'{KEY}.capped').read_text().strip().split('\t')
    assert (ref, n, cap) == ('example-org/x#1', '2', '2')
    assert time.time() + 86400 - 120 < int(free) <= time.time() + 86400   # when the oldest start leaves the window
    # queue/ready is found again from the label whatever the stamp says, so the cap does not hold the stamp
    assert 'stamp kept' not in (poller.state / 'run.log').read_text()
    assert (poller.state / 'last-run').read_text().strip() != '2026-11-20T00:00:00Z'

    calls, runs = poller(FAKE_N='1')                     # still capped: one more line, one per wake-up
    assert runs == [] and len(cap_lines(poller)) == 2


@mac_only
def test_run_cap_window_rolls_and_zero_means_no_cap(poller):
    (poller.state / 'max-runs-day').write_text('2\n')
    seed_starts(poller, [90000, 87000, 100])             # two of the three are older than 24 hours
    calls, runs = poller(FAKE_N='1')
    assert len(runs) == 1 and cap_lines(poller) == []
    assert len((poller.state / 'starts' / KEY).read_text().split()) == 2   # the old ones dropped, the new one added

    calls, runs = poller(FAKE_N='1')                     # two inside the window now
    assert runs == [] and len(cap_lines(poller)) == 1
    assert (poller.state / 'starts' / f'{KEY}.capped').exists()
    (poller.state / 'max-runs-day').write_text('0\n')    # 0: no cap
    calls, runs = poller(FAKE_N='1')
    assert len(runs) == 1 and len(cap_lines(poller)) == 1
    assert not (poller.state / 'starts' / f'{KEY}.capped').exists()        # a start clears the marker


@mac_only
def test_run_cap_default_is_24(poller):
    seed_starts(poller, range(100, 2400, 100))           # 23 starts in the window
    calls, runs = poller(FAKE_N='1')
    assert len(runs) == 1                                # the 24th
    calls, runs = poller(FAKE_N='1')
    assert runs == []
    assert 'had 24 runs started in the last 24h (limit 24)' in cap_lines(poller)[0]


@mac_only
def test_run_cap_keeps_the_stamp_for_a_waiting_comment(poller):
    fake = poller.state.parent / 'fake'
    (fake / 'issue.json').write_text(done_issue(ago(30), orch_at=ago(30)))   # new-comment: only found through the stamp
    (poller.state / 'max-runs-day').write_text('1\n')
    seed_starts(poller, [100])
    calls, runs = poller(FAKE_N='1')
    log = (poller.state / 'run.log').read_text()
    assert runs == [] and 'run cap: example-org/x#1 (new-comment) had 1 runs' in log
    assert 'unfinished (example-org/x#1 at the run cap with a new comment), stamp kept' in log
    assert (poller.state / 'last-run').read_text().strip() == '2026-11-20T00:00:00Z'

    seed_starts(poller, [90000])                         # the window has moved on
    calls, runs = poller(FAKE_N='1')
    assert len(runs) == 1 and 'new-comment' in (fake / 'prompt').read_text()   # the comment was not lost
    assert (poller.state / 'last-run').read_text().strip() != '2026-11-20T00:00:00Z'


@mac_only
def test_run_cap_logs_once_per_wake_up_and_leaves_other_issues_alone(poller):
    (poller.state / 'max-runs-day').write_text('1\n')
    seed_starts(poller, [100])                           # issue 1 is at the cap, issue 2 is not
    calls, runs = poller(FAKE_N='2')
    log = (poller.state / 'run.log').read_text()
    assert len(runs) == 1 and 'starting claude (1): example-org/x#2' in log
    assert log.count(' scan: ') >= 2                     # the finished run set off a second scan and fill
    assert len(cap_lines(poller)) == 1
