"""Paired acceptance gate paired-v1: ledger, labels, N0, decision, calibration."""
import json
from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'acceptance'))
pa = pytest.importorskip('paired_accept')
cal = pytest.importorskip('calibrate')

JUDGE = {'model': 'claude-opus-5-5', 'effort': 'medium', 'protocol_sha256': 'p', 'harness_rev': 'h'}


def _row(item, version, run, passed, parent='root', score=None, gold=None):
    row = {'item_id': item, 'split': 'selection', 'version_sha256': version, 'parent_sha256': parent,
           'run_index': run, 'judge_config': JUDGE}
    if score is None:
        row['pass'] = passed
    else:
        row.update(eval_score=score, gold_score=gold)
    return row


def _ledger(parent_pattern, cand_pattern):
    """patterns: {item: 'PPFF'} with P = pass, F = fail, one letter per run."""
    rows = []
    for version, pattern, parent in (('A', parent_pattern, 'root'), ('B', cand_pattern, 'A')):
        for item, runs in pattern.items():
            rows += [_row(item, version, i, c == 'P', parent) for i, c in enumerate(runs, start=1)]
    return rows


def test_pass_derived_from_scores_and_required_fields():
    assert pa.item_pass(_row('x', 'A', 1, None, score=6.0, gold=7.0))
    assert not pa.item_pass(_row('x', 'A', 1, None, score=5.5, gold=7.0))
    bad = _row('x', 'A', 1, True)
    del bad['judge_config']
    with pytest.raises(ValueError, match='judge_config'):
        pa.validate_row(bad)
    with pytest.raises(ValueError, match='no pass'):
        pa.validate_row({k: v for k, v in _row('x', 'A', 1, True).items() if k != 'pass'})


def test_ledger_is_append_only(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    pa.append_ledger(path, [_row('a', 'A', 1, True), _row('a', 'A', 2, False)])
    with pytest.raises(ValueError, match='duplicate'):
        pa.append_ledger(path, [_row('a', 'A', 2, True)])
    assert pa.runs_for(pa.read_ledger(path), 'A') == {'a': [True, False]}


def test_labels_and_flip_rate():
    runs = {'a': [True] * 4, 'b': [False] * 4, 'c': [True, False, True, True]}
    assert pa.labels(runs) == {'a': 'stable_pass', 'b': 'stable_fail', 'c': 'fragile'}
    # item c differs in 3 of 6 run pairs, a and b in none: those pairs have share 1/3, the rest 0
    assert pa.flip_rate(runs) == pytest.approx((3 * (1 / 3)) / 6)
    with pytest.raises(ValueError, match='different run counts'):
        pa.flip_rate({'a': [True], 'b': [True, False]})


def test_n0_counts_unchanged_system_flips():
    parent = {'a': [False, False, True, True],   # repair across halves
              'b': [False, False, True, True],   # repair
              'c': [True, True, False, False],   # regression
              'd': [True, True, True, True]}
    assert pa.noise_n0(parent) == 2
    with pytest.raises(ValueError):
        pa.noise_n0({'a': [True, True]})


def test_repairs_regressions_unresolved_excluded():
    parent_labels = {'f1': 'stable_fail', 'f2': 'stable_fail', 'p1': 'stable_pass', 'p2': 'stable_pass',
                     'x': 'fragile'}
    cand = {'f1': [True, True], 'f2': [True, False], 'p1': [False, False], 'p2': [True, True],
            'x': [True, True]}
    rg = pa.repairs_regressions(parent_labels, cand)
    assert rg == {'repaired': ['f1'], 'regressed': ['p1'], 'unresolved': ['f2'], 'excluded': ['x']}


def test_decide_four_conditions():
    good_mae = {'improvement': 0.2, 'ci90': [0.05, 0.3], 'aa_band': 0.1}
    ok = dict(mae=good_mae, subgroup_g={'high': 0, 'mid': 1, 'low': 0}, deterministic_ok=True)
    assert pa.decide(3, 0, 1, **ok)[0] == 'accepted'
    assert pa.decide(2, 0, 0, **ok)[0] == 'accepted'          # floor 2
    assert pa.decide(1, 0, 0, **ok)[0] == 'rejected'          # below floor even with N0=0
    assert pa.decide(5, 2, 1, **ok)[0] == 'repair'            # net ok, G > 1
    assert pa.decide(4, 1, 1, potential=1, **ok)[0] == 'repair'
    assert pa.decide(3, 0, 1, margin=2, **ok)[0] == 'accepted'
    assert pa.decide(3, 0, 2, margin=2, **ok)[0] == 'rejected'
    weak = dict(ok, mae={'improvement': 0.05, 'ci90': [0.01, 0.1], 'aa_band': 0.1})
    assert pa.decide(4, 0, 1, **weak)[0] == 'rejected'
    assert pa.decide(4, 0, 1, **dict(ok, subgroup_g={'high': 0, 'mid': 2, 'low': 0}))[0] == 'rejected'
    assert pa.decide(4, 0, 1, **dict(ok, deterministic_ok=False))[0] == 'rejected'
    assert pa.decide(4, 0, 1)[0] == 'incomplete'


def test_decide_net_threshold_exact():
    ok = dict(mae={'improvement': 0.2, 'ci90': [0.05, 0.3], 'aa_band': 0.1},
              subgroup_g={'high': 0}, deterministic_ok=True)
    assert pa.decide(3, 1, 1, **ok)[0] == 'accepted'          # R-G = 2 = N0+1, G = 1
    assert pa.decide(3, 1, 2, **ok)[0] == 'rejected'          # needs 3


def test_stop_rule():
    assert pa.should_stop([{'R': 1, 'N0': 1}, {'R': 0, 'N0': 1}])[0]
    assert not pa.should_stop([{'R': 1, 'N0': 1}, {'R': 3, 'N0': 1}])[0]
    assert pa.should_stop([{'R': 5, 'N0': 1}] * 6)[0]


def test_mcnemar_reference_only():
    assert pa.mcnemar_p(4, 0) == pytest.approx(0.125)
    assert pa.mcnemar_p(0, 0) == 1.0


def test_step_summary_end_to_end_and_tiebreak():
    parent = {f'f{i}': 'FFFF' for i in range(4)} | {f'p{i}': 'PPPP' for i in range(4)} | {'x': 'PFPF'}
    cand = {'f0': 'PP', 'f1': 'PP', 'f2': 'PP', 'f3': 'FF',
            'p0': 'PP', 'p1': 'PP', 'p2': 'PF', 'p3': 'PP', 'x': 'PP'}
    rows = _ledger(parent, cand)
    subgroups = {i: 'high' if i.startswith('p') else 'low' for i in parent}
    rec = pa.step_summary(rows, 'A', 'B', step=1, n0=0, subgroups=subgroups, deterministic_ok=True)
    assert rec['verdict'] == 'needs_tiebreak' and rec['tiebreak_items'] == ['p2']
    rows.append(_row('p2', 'B', 3, False, 'A'))               # 2 of 3 fail, parent stable pass
    rec = pa.step_summary(rows, 'A', 'B', step=1, n0=0, subgroups=subgroups, deterministic_ok=True)
    assert (rec['R'], rec['G'], rec['potential_regressions'], rec['unresolved']) == (3, 0, 1, 1)
    assert rec['labels_parent'] == {'stable_pass': 4, 'stable_fail': 4, 'fragile': 1}
    assert rec['regressed_items'] == ['p2'] and rec['subgroup'] == {'high': {'G': 1}, 'low': {'G': 0}}
    assert rec['verdict'] == 'incomplete'                     # MAE not supplied
    assert rec['rule_version'] == 'paired-v1'


def test_step_summary_mae_condition():
    rng = random.Random(1)
    gold = {f'i{n}': 5.0 for n in range(12)}
    rows = []
    for item in gold:
        fail = item in ('i0', 'i1', 'i2')
        for run in range(1, 5):                               # parent: i0-i2 off by 2, rest exact-ish
            rows.append(_row(item, 'A', run, None, score=7.0 if fail else 5.0 + rng.uniform(-.2, .2), gold=5.0))
        for run in range(1, 3):                               # candidate fixes i0-i2
            rows.append(_row(item, 'B', run, None, 'A', score=5.0 + rng.uniform(-.2, .2), gold=5.0))
    rec = pa.step_summary(rows, 'A', 'B', step=1, n0=0, gold=gold,
                          subgroups={i: 'mid' for i in gold}, deterministic_ok=True)
    assert (rec['R'], rec['G']) == (3, 0)
    assert rec['mae_delta'] < 0 and rec['ci90'][1] < 0
    assert rec['verdict'] == 'accepted'


def test_cli_summary(tmp_path, capsys):
    rows = _ledger({'a': 'FFFF', 'b': 'FFFF', 'c': 'PPPP'}, {'a': 'PP', 'b': 'PP', 'c': 'PP'})
    path = tmp_path / 'l.jsonl'
    pa.append_ledger(path, rows)
    pa.main(['summary', str(path), '--parent', 'A', '--candidate', 'B'])
    rec = json.loads(capsys.readouterr().out)
    assert (rec['R'], rec['G'], rec['N0']) == (2, 0, 0)


def test_calibration_null_false_accept_under_target():
    res = cal.run(trials=1500)
    for row in res:
        assert row['margin1']['false_accept'] <= cal.TARGET_FALSE_ACCEPT
        assert row['margin1']['power_5_repairs'] > row['margin1']['false_accept']
