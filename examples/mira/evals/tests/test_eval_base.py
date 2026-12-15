"""Offline checks for the eval base v1 runner, receipts, specs and the read-only GitHub client.

Content specs that call production code need EVAL_PRODUCTION_ROOT; the refusal path is tested
without it, and the run path against a throwaway production root in tmp_path.
"""
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]  # evals/
sys.path.insert(0, str(ROOT / 'runner'))
import receipt  # noqa: E402
import runner  # noqa: E402

SPECS = runner.discover()
DRAFTS = ROOT / 'harnesses' / 'draft-eval'
DATASET = DRAFTS / 'datasets/drafts_v1'


def document(**changes):
    base = {'schema': 1, 'eval_id': 'C1_draft_gate', 'eval_version': 1, 'line': 'content',
            'kind': 'deterministic', 'mode': 'gate', 'code_rev': 'a' * 40, 'tree_clean': True,
            'dataset_sha256': 'b' * 64, 'inputs': {}, 'judge': {'model': None, 'prompt_sha256': None},
            'scope': {}, 'started_at': 't0', 'finished_at': 't1', 'status': 'pass',
            'metrics': {'m': 1.0}, 'targets': {}, 'cases': [{'id': 'x', 'ok': True}], 'error': None,
            'where_run': 'local_dev'}
    base.update(changes)
    return base


def test_example_specs_are_discovered_and_valid():
    assert set(SPECS) == {'C1_draft_gate', 'C2_production_gate_replay', 'D4_label_consistency'}
    assert all(SPECS[i][0]['needs_network'] is False for i in ('C1_draft_gate', 'C2_production_gate_replay'))
    assert SPECS['D4_label_consistency'][0]['needs_network'] is True
    assert runner.needs_production(SPECS['C2_production_gate_replay'][0])
    assert not runner.needs_production(SPECS['C1_draft_gate'][0])


def test_specs_sit_in_their_harness():
    assert {i: SPECS[i][1].HARNESS_DIR.name for i in SPECS} == {
        'C1_draft_gate': 'draft-eval', 'C2_production_gate_replay': 'draft-eval',
        'D4_label_consistency': 'dispatch-eval'}


def test_c1_runs_offline_and_meets_its_gate(tmp_path):
    assert runner.main(['run', 'C1_draft_gate', '--out', str(tmp_path)]) == 0
    [path] = (tmp_path / 'C1_draft_gate').glob('*.json')
    stored = receipt.load(path)
    assert stored['status'] == 'pass' and stored['dataset_sha256'] == receipt.tree_sha256(DATASET)
    assert stored['metrics']['bad_block_recall'] == 1.0 and stored['metrics']['rule_attribution_rate'] == 1.0
    assert stored['metrics']['good_false_blocks'] == 0
    assert stored['targets'] == {'bad_block_recall': {'target': '>= 1.0', 'met': True},
                                 'good_false_block_rate': {'target': '<= 0.0', 'met': True}}
    assert set(stored['inputs']) == {c['id'] for c in stored['cases']}
    assert len((tmp_path / 'index.jsonl').read_text().splitlines()) == 1


def test_gate_miss_exits_1(tmp_path, monkeypatch):
    module = SPECS['C1_draft_gate'][1]
    monkeypatch.setattr(module, 'rules', lambda title, body: [])  # a gate that holds nothing
    monkeypatch.setattr(runner, 'discover', lambda: SPECS)
    assert runner.main(['run', 'C1_draft_gate', '--out', str(tmp_path)]) == 1
    [path] = (tmp_path / 'C1_draft_gate').glob('*.json')
    assert receipt.load(path)['targets']['bad_block_recall']['met'] is False


def test_content_evals_are_not_evaluated_without_production_root(tmp_path, monkeypatch):
    monkeypatch.delenv('EVAL_PRODUCTION_ROOT', raising=False)
    assert runner.main(['run', 'C2_production_gate_replay', '--out', str(tmp_path)]) == 2
    [path] = (tmp_path / 'C2_production_gate_replay').glob('*.json')
    stored = receipt.load(path)
    assert stored['status'] == 'not_evaluated' and stored['error'].startswith('production_root_missing')
    assert stored['metrics'] == {}


def test_production_root_runs_the_gate_unchanged_and_pins_its_revision(tmp_path, monkeypatch):
    production = tmp_path / 'production'
    production.mkdir()
    (production / 'content_gate.py').write_text(
        'def check(title, body):\n    return ["todo"] if "TODO" in body else []\n')
    monkeypatch.setenv('EVAL_PRODUCTION_ROOT', str(production))
    monkeypatch.setenv('EVAL_PRODUCTION_REPO', 'example-org/production')
    monkeypatch.syspath_prepend(str(production))
    sys.modules.pop('content_gate', None)
    assert runner.main(['run', 'C2_production_gate_replay', '--out', str(tmp_path / 'r')]) == 0
    [path] = (tmp_path / 'r' / 'C2_production_gate_replay').glob('*.json')
    stored = receipt.load(path)
    assert stored['status'] == 'pass' and stored['targets'] == {}
    assert stored['scope']['production_rev']['repo'] == 'example-org/production'
    assert stored['metrics'] == {'drafts': 6, 'drafts_with_hits': 1, 'bad_drafts_without_hits': 2}
    assert [c['id'] for c in stored['cases'] if c['hits']] == ['bad/placeholder_line--01']
    sys.modules.pop('content_gate', None)


def test_spec_rules_reject_bad_shapes(tmp_path):
    folder = tmp_path / 'content'
    folder.mkdir()
    path = folder / 'C9_example.py'
    good = dict(SPECS['C1_draft_gate'][0], id='C9_example')
    assert runner.check_spec(good, path)
    for bad in ({**good, 'extra': 1}, {**good, 'line': 'report'}, {**good, 'version': 0},
                {**good, 'needs_production': 'yes'},
                {**good, 'metrics': {'m': {'direction': 'up', 'target': '> 1'}}},
                {**good, 'metrics': {'m': {'direction': 'up'}}},  # gate without any target
                {**good, 'kind': 'llm_judge', 'needs_model': True}):  # uncalibrated judge as gate
        with pytest.raises(ValueError):
            runner.check_spec(bad, path)


def test_receipt_is_content_addressed_and_never_overwritten(tmp_path):
    sha, path = receipt.write(tmp_path, document())
    assert path.name == f'{sha}.json' and receipt.load(path)['status'] == 'pass'
    assert receipt.write(tmp_path, document()) == (sha, path)  # identical bytes: idempotent
    assert len((tmp_path / 'index.jsonl').read_text().splitlines()) == 1
    path.write_bytes(path.read_bytes().replace(b'"pass"', b'"fail"'))
    with pytest.raises(ValueError):
        receipt.load(path)
    with pytest.raises(ValueError):
        receipt.write(tmp_path, document(status='error'))  # an error must say what failed
    with pytest.raises(ValueError):
        receipt.write(tmp_path, document(metrics={'m': True}))


def test_every_run_executes_and_writes_a_receipt(tmp_path, monkeypatch):
    """The same eval on the same code and data, run twice, is two executions and two receipts: the runner
    never looks up an earlier receipt. Two documents share a file only when every byte is equal, times
    included."""
    ticks = iter(f'2026-01-01T00:00:{second:02d}Z' for second in range(60))
    monkeypatch.setattr(runner, 'now', lambda: next(ticks))
    out = tmp_path / 'r'
    assert runner.main(['run', 'C1_draft_gate', '--out', str(out)]) == 0
    assert runner.main(['run', 'C1_draft_gate', '--out', str(out)]) == 0
    first, second = sorted((receipt.load(path) for path in (out / 'C1_draft_gate').glob('*.json')),
                           key=lambda stored: stored['started_at'])
    assert (first['started_at'], second['started_at']) == ('2026-01-01T00:00:00Z', '2026-01-01T00:00:02Z')
    timeless = [{key: value for key, value in stored.items() if key not in ('started_at', 'finished_at')}
                for stored in (first, second)]
    assert timeless[0] == timeless[1]  # identical in everything but the run times
    assert len((out / 'index.jsonl').read_text().splitlines()) == 2
    # Two receipts of one version are what an A/A comparison reads.
    result = runner.compare(first, second)
    assert result['comparable'] and result['flips'] == [] and set(result['deltas'].values()) == {0}

    # Byte identity is the only collapse: with the clock frozen both runs still execute, and their equal
    # documents are one receipt and one index line.
    calls = []
    module = SPECS['C1_draft_gate'][1]
    real = module.run
    monkeypatch.setattr(module, 'run', lambda ctx: calls.append(1) or real(ctx))
    monkeypatch.setattr(runner, 'discover', lambda: SPECS)
    monkeypatch.setattr(runner, 'now', lambda: '2026-01-01T00:01:00Z')
    frozen = tmp_path / 'frozen'
    assert runner.main(['run', 'C1_draft_gate', '--out', str(frozen)]) == 0
    assert runner.main(['run', 'C1_draft_gate', '--out', str(frozen)]) == 0
    assert len(calls) == 2
    assert len(list((frozen / 'C1_draft_gate').glob('*.json'))) == 1
    assert len((frozen / 'index.jsonl').read_text().splitlines()) == 1


def test_baseline_pin_records_where_run(tmp_path, monkeypatch):
    sha, path = receipt.write(tmp_path / 'r', document(where_run='github_actions'))
    monkeypatch.setattr(SPECS['C1_draft_gate'][1], 'HARNESS_DIR', tmp_path)
    monkeypatch.setattr(runner, 'discover', lambda: SPECS)
    assert runner.main(['baseline', 'C1_draft_gate', str(path)]) == 0
    pin = json.loads((tmp_path / 'baselines' / 'C1_draft_gate.json').read_text())
    assert pin['receipt_sha256'] == sha
    assert (pin['where_run'], pin['tree_clean']) == ('github_actions', True)


def test_baseline_refuses_unevaluated_receipt(tmp_path, monkeypatch, capsys):
    _, path = receipt.write(tmp_path / 'r', document(status='not_evaluated'))
    monkeypatch.setattr(runner, 'discover', lambda: SPECS)
    assert runner.main(['baseline', 'C1_draft_gate', str(path)]) == 2
    assert 'baseline_requires_evaluated_receipt_of_same_eval' in capsys.readouterr().err


def test_compare_refuses_mismatched_versions_and_reports_flips():
    a = document(cases=[{'id': 'x', 'ok': True}, {'id': 'y', 'ok': False}])
    b = document(metrics={'m': 0.5}, cases=[{'id': 'x', 'ok': False}, {'id': 'y', 'ok': False}])
    result = runner.compare(a, b)
    assert result['deltas'] == {'m': -0.5} and result['flips'] == [{'id': 'x', 'from': True, 'to': False}]
    assert runner.compare(a, document(eval_version=2))['comparable'] is False
    assert runner.compare(a, document(dataset_sha256='c' * 64))['comparable'] is False


def test_network_evals_are_refused_without_flag(tmp_path):
    code = runner.main(['run', 'D4_label_consistency', '--out', str(tmp_path)])
    assert code == 2
    [path] = (tmp_path / 'D4_label_consistency').glob('*.json')
    stored = receipt.load(path)
    assert stored['status'] == 'not_evaluated' and stored['error'] == 'network_not_allowed'


def test_missing_owner_is_a_precondition_not_a_result(tmp_path, monkeypatch):
    monkeypatch.delenv('EVAL_GITHUB_OWNER', raising=False)
    assert runner.main(['run', 'D4_label_consistency', '--out', str(tmp_path), '--allow-network']) == 2
    [path] = (tmp_path / 'D4_label_consistency').glob('*.json')
    stored = receipt.load(path)
    assert stored['status'] == 'not_evaluated' and stored['error'] == 'precondition: EVAL_GITHUB_OWNER not set'


def test_d4_classification():
    d4 = SPECS['D4_label_consistency'][1]
    assert d4.classify('open', ['agent/claude', 'queue/running']) == (['queue/running'], [])
    assert d4.classify('open', ['agent/claude'])[1] == ['no_queue_label']
    assert d4.classify('open', ['queue/done'])[1] == ['off_vocabulary']
    assert d4.classify('closed', ['queue/done'])[1] == ['off_vocabulary']
    assert d4.classify('closed', ['queue/running'])[1] == ['closed_not_completed']
    assert d4.classify('open', ['queue/ready', 'queue/running'])[1] == ['multiple_queue_labels']


class FakeContext:
    def __init__(self):
        self.scope = {}


class FakeClient:
    def __init__(self, ctx):
        self.ctx, self.finished = ctx, False

    def finish(self):
        self.finished = True


def test_d4_run_counts_violations_without_touching_labels(monkeypatch):
    import github_read
    d4 = SPECS['D4_label_consistency'][1]
    issue = lambda state, *names: {'state': state, 'labels': [{'name': n} for n in names]}  # noqa: E731
    issues = {'example-org/a#1': issue('open', 'agent/claude', 'queue/running'),
              'example-org/a#2': issue('open', 'agent/claude', 'queue/completed'),
              'example-org/b#3': issue('closed', 'agent/codex', 'queue/ready'),
              'example-org/b#4': issue('open', 'agent/claude')}
    seen = []
    monkeypatch.setattr(github_read, 'agent_issues', lambda client, owner: seen.append(owner) or issues)
    monkeypatch.setenv('EVAL_GITHUB_OWNER', 'example-org')
    ctx = FakeContext()
    client = FakeClient(ctx)
    ctx.github = lambda: client
    result = d4.run(ctx)
    assert seen == ['example-org'] and client.finished
    metrics = result['metrics']
    assert (metrics['issues'], metrics['violations'], metrics['open_violations']) == (4, 2, 1)
    assert metrics['closed_not_completed'] == 1 and metrics['no_queue_label'] == 1
    assert metrics['open_completed_awaiting_close'] == 1


def test_agent_issues_requires_an_owner():
    import github_read
    with pytest.raises(ValueError, match='github_owner_required'):
        github_read.agent_issues(FakeClient(FakeContext()), '')


def test_github_client_records_token_source_and_refuses_write_scopes(monkeypatch):
    import github_read
    assert github_read.write_scopes('repo, read:org, gist') == ['repo']
    assert github_read.write_scopes('read:org, read:user') == []
    assert github_read.write_scopes(None) == []
    monkeypatch.setenv('GITHUB_TOKEN', 'test-token')
    monkeypatch.setenv('EVAL_GITHUB_TOKEN_SOURCE', 'secret:EVAL_READ_TOKEN')
    monkeypatch.setenv('EVAL_GITHUB_READ_ONLY', '1')
    ctx = FakeContext()
    client = github_read.Client(ctx)
    assert ctx.scope['token_source'] == 'secret:EVAL_READ_TOKEN'
    client._check_token({'GitHub-Authentication-Token-Expiration': '2027-11-19 00:00:00 UTC'})
    assert ctx.scope['token_expires'] == '2027-11-19 00:00:00 UTC'
    quiet = FakeContext()
    github_read.Client(quiet)._check_token({})
    assert quiet.scope['token_expires'] == 'not_reported'
    with pytest.raises(PermissionError, match='token_not_read_only: repo,workflow'):
        github_read.Client(FakeContext())._check_token({'X-OAuth-Scopes': 'workflow, repo, read:org'})
    monkeypatch.delenv('EVAL_GITHUB_READ_ONLY')
    github_read.Client(FakeContext())._check_token({'X-OAuth-Scopes': 'repo'})  # local dev: allowed


def test_github_client_needs_a_token(monkeypatch):
    import github_read
    monkeypatch.delenv('GITHUB_TOKEN', raising=False)
    monkeypatch.delenv('GH_TOKEN', raising=False)
    with pytest.raises(PermissionError, match='github_token_missing'):
        github_read.Client(FakeContext())


def http_error(code, headers=None):
    import email.message
    import urllib.error
    message = email.message.Message()
    for name, value in (headers or {}).items():
        message[name] = value
    return urllib.error.HTTPError('https://api.github.com/x', code, 'error', message, None)


def test_github_client_retries_403_only_when_rate_limited():
    import github_read
    assert github_read.retryable(http_error(429))
    assert github_read.retryable(http_error(502))
    assert github_read.retryable(http_error(403, {'X-RateLimit-Remaining': '0'}))
    assert github_read.retryable(http_error(403, {'Retry-After': '30'}))
    assert not github_read.retryable(http_error(403))
    assert not github_read.retryable(http_error(401))
    assert not github_read.retryable(http_error(404))


def test_github_search_refuses_truncation_and_records_incomplete(monkeypatch):
    import github_read
    monkeypatch.setenv('GITHUB_TOKEN', 'test-token')
    ctx = FakeContext()
    client = github_read.Client(ctx)
    pages = {'full': {'total_count': 1001, 'incomplete_results': False, 'items': []},
             'slow': {'total_count': 1, 'incomplete_results': True, 'items': [{'number': 1}]}}
    monkeypatch.setattr(client, '_get', lambda url: (pages['full' if 'full' in url else 'slow'], None))
    with pytest.raises(RuntimeError, match='search_over_cap: 1001'):
        client.search_issues('full')
    assert client.search_issues('slow') == [{'number': 1}]
    assert ctx.scope['search_incomplete'] == ['slow']
