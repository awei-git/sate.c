"""Skill-training loop: per-run ledger and the paired acceptance gate (paired-v1).

A self-improvement loop proposes a candidate version of a skill (prompt, rubric, workflow) and
the gate decides whether it replaces the incumbent. Judges are noisy, so the decision is paired
per item and measured against the incumbent's own run-to-run noise. The A/A band, paired
bootstrap, subgroup and deterministic checks are auxiliary conditions 3 and 4.

One evaluation run = every selection item judged once. Each run is booked on its own (a
"k=3 midpoint" is just a view over the ledger), so per-item pass/fail survives:

    pass = |eval_score - gold_score| <= 1.0

The incumbent gets 4 runs (labels + N0), each candidate gets 2, unresolved items may get a 3rd
(tie-break) run. Stdlib only; nothing here calls a model.

    python3 paired_accept.py summary <ledger.jsonl> --parent <sha> --candidate <sha> [--subgroups f.json]
"""
import argparse
from itertools import combinations
import json
import math
from pathlib import Path
import random
import sys

RULE_VERSION = 'paired-v1'
PASS_TOLERANCE = 1.0
PARENT_RUNS = 4
CANDIDATE_RUNS = 2
MIN_NET = 2               # R - G >= max(N0 + margin, MIN_NET)
DEFAULT_MARGIN = 1        # calibration (calibrate.py) may raise this to 2
MAX_G = 1
MAX_SUBGROUP_G = 1        # any of high / mid / low with G >= 2 rejects
MAX_STEPS = 6
REQUIRED_FIELDS = ('item_id', 'version_sha256', 'parent_sha256', 'run_index', 'judge_config')

STABLE_PASS, STABLE_FAIL, FRAGILE = 'stable_pass', 'stable_fail', 'fragile'


# ---- ledger -------------------------------------------------------------------------------

def item_pass(row):
    """A row needs `pass`, or eval_score + gold_score to derive it."""
    if row.get('pass') is not None:
        return bool(row['pass'])
    if row.get('eval_score') is None or row.get('gold_score') is None:
        raise ValueError(f"row {row.get('item_id')!r} run {row.get('run_index')}: no pass and no scores")
    return abs(float(row['eval_score']) - float(row['gold_score'])) <= PASS_TOLERANCE


def validate_row(row):
    missing = [f for f in REQUIRED_FIELDS if f not in row]
    if missing:
        raise ValueError(f"ledger row {row.get('item_id')!r} missing {', '.join(missing)}")
    if not isinstance(row['run_index'], int) or row['run_index'] < 1:
        raise ValueError(f"ledger row {row['item_id']!r}: run_index must be an int >= 1")
    item_pass(row)
    return row


def read_ledger(path):
    rows = []
    for n, line in enumerate(Path(path).read_text().splitlines(), start=1):
        if line.strip():
            try:
                rows.append(validate_row(json.loads(line)))
            except ValueError as exc:
                raise ValueError(f'{path}:{n}: {exc}') from None
    return rows


def append_ledger(path, rows):
    """Append-only: a (version, item, run_index, split) already booked is refused."""
    path = Path(path)
    seen = {_key(r) for r in read_ledger(path)} if path.exists() else set()
    with path.open('a') as fh:
        for row in rows:
            validate_row(row)
            if _key(row) in seen:
                raise ValueError(f'duplicate ledger entry {_key(row)}')
            seen.add(_key(row))
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')


def _key(row):
    return (row['version_sha256'], row.get('split', 'selection'), row['item_id'], row['run_index'])


def runs_for(rows, version, split='selection'):
    """{item_id: [pass, ...] ordered by run_index} for one version on one split."""
    by_item = {}
    for r in rows:
        if r['version_sha256'] == version and r.get('split', 'selection') == split:
            by_item.setdefault(r['item_id'], []).append((r['run_index'], item_pass(r)))
    return {item: [p for _, p in sorted(runs)] for item, runs in by_item.items()}


# ---- noise band ---------------------------------------------------------------------------

def label(passes):
    if all(passes):
        return STABLE_PASS
    if not any(passes):
        return STABLE_FAIL
    return FRAGILE


def labels(runs):
    return {item: label(p) for item, p in runs.items()}


def flip_rate(runs):
    """Mean over run pairs of the share of items whose pass/fail differs between the two runs."""
    n_runs = _common_run_count(runs)
    if n_runs < 2 or not runs:
        return None
    shares = [sum(p[a] != p[b] for p in runs.values()) / len(runs)
              for a, b in combinations(range(n_runs), 2)]
    return sum(shares) / len(shares)


def noise_n0(parent_runs):
    """Unchanged-system flips: runs 1-2 play parent, runs 3-4 play child, same R/G rule; max(R, G)."""
    if _common_run_count(parent_runs) < PARENT_RUNS:
        raise ValueError(f'N0 needs {PARENT_RUNS} incumbent runs per item')
    half_parent = labels({i: p[:2] for i, p in parent_runs.items()})
    half_child = {i: p[2:4] for i, p in parent_runs.items()}
    rg = repairs_regressions(half_parent, half_child)
    return max(len(rg['repaired']), len(rg['regressed']))


def _common_run_count(runs):
    counts = {len(p) for p in runs.values()}
    if len(counts) > 1:
        raise ValueError(f'items have different run counts: {sorted(counts)}')
    return counts.pop() if counts else 0


# ---- paired comparison --------------------------------------------------------------------

def repairs_regressions(parent_labels, candidate_runs):
    """Stable repair: parent stable_fail, candidate passes every run. Stable regression: the mirror.
    Candidate runs that disagree are unresolved; fragile parents are excluded."""
    out = {'repaired': [], 'regressed': [], 'unresolved': [], 'excluded': []}
    for item in sorted(parent_labels):
        if item not in candidate_runs:
            raise ValueError(f'candidate has no runs for {item}')
        lab, cand = parent_labels[item], candidate_runs[item][:CANDIDATE_RUNS]
        if lab == FRAGILE:
            out['excluded'].append(item)
        elif len(set(cand)) > 1:
            out['unresolved'].append(item)
        elif lab == STABLE_FAIL and all(cand):
            out['repaired'].append(item)
        elif lab == STABLE_PASS and not any(cand):
            out['regressed'].append(item)
    return out


def potential_regressions(parent_labels, candidate_runs, unresolved):
    """Tie-break: an unresolved item whose parent was stable_pass and that fails 2 of 3 runs."""
    hits = []
    for item in unresolved:
        runs = candidate_runs[item]
        if len(runs) < CANDIDATE_RUNS + 1:
            raise ValueError(f'tie-break needs a 3rd candidate run for {item}')
        if parent_labels[item] == STABLE_PASS and sum(not p for p in runs[:3]) >= 2:
            hits.append(item)
    return hits


def mcnemar_p(r, g):
    """Exact two-sided McNemar p on the discordant counts. Reported only, never gates."""
    n = r + g
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(0, min(r, g) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


# ---- MAE (auxiliary condition 3) --------------------------------------------------------

def mae_per_item(scores, gold, run_slice=None):
    """scores: {item: [eval per run]}; per-item absolute error of the mean over the chosen runs."""
    out = {}
    for item, s in scores.items():
        s = s if run_slice is None else [s[i] for i in run_slice]
        out[item] = abs(sum(s) / len(s) - gold[item])
    return out


def aa_mae_band(parent_scores, gold):
    """Largest MAE gap between the two halves over the 3 ways to split 4 incumbent runs 2 + 2.
    2 + 2 because a candidate is also judged on 2 runs (like-for-like)."""
    splits = [((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2))]
    gaps = []
    for a, b in splits:
        ea, eb = mae_per_item(parent_scores, gold, a), mae_per_item(parent_scores, gold, b)
        gaps.append(abs(sum(ea.values()) - sum(eb.values())) / len(ea))
    return max(gaps)


def paired_bootstrap_ci(parent_err, cand_err, n=4000, level=0.90, seed=737):
    """CI of the MAE improvement (parent minus candidate; > 0 means better), resampling items."""
    items = sorted(parent_err)
    diffs = [parent_err[i] - cand_err[i] for i in items]
    rng = random.Random(seed)
    stats = sorted(sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(n))
    lo = stats[int((1 - level) / 2 * n)]
    hi = stats[min(n - 1, int((1 + level) / 2 * n))]
    return sum(diffs) / len(diffs), [lo, hi]


# ---- the gate -----------------------------------------------------------------------------

def decide(r, g, n0, *, potential=0, mae=None, subgroup_g=None, deterministic_ok=None,
           margin=DEFAULT_MARGIN):
    """Four conditions, all required. Returns (verdict, reasons).

    mae: {'improvement': x, 'ci90': [lo, hi], 'aa_band': b} or None (condition not evaluated).
    subgroup_g: {'high': n, 'mid': n, 'low': n} or None. deterministic_ok: bool or None.
    A condition left as None is reported as not evaluated and blocks acceptance.
    verdict: 'accepted' | 'repair' (G too high: run a repair round, retest as new candidate) |
             'rejected' | 'incomplete'."""
    reasons, verdict = [], 'accepted'
    need = max(n0 + margin, MIN_NET)
    if r - g < need:
        reasons.append(f'R-G={r - g} < {need} (N0={n0}, margin={margin}, floor={MIN_NET})')
        verdict = 'rejected'
    if g + potential > MAX_G:
        reasons.append(f'G={g}+potential={potential} > {MAX_G}: repair round')
        verdict = 'repair' if verdict == 'accepted' else verdict
    if mae is None:
        reasons.append('MAE condition not evaluated')
    else:
        lo = mae['ci90'][0]
        if not (lo > 0 and mae['improvement'] > mae['aa_band']):
            reasons.append(f"MAE: ci90 low {lo:.3f} / improvement {mae['improvement']:.3f} "
                           f"vs A/A band {mae['aa_band']:.3f}")
            verdict = 'rejected' if verdict == 'accepted' else verdict
    if subgroup_g is None or deterministic_ok is None:
        reasons.append('subgroup / deterministic checks not evaluated')
    else:
        bad = {k: v for k, v in subgroup_g.items() if v > MAX_SUBGROUP_G}
        if bad:
            reasons.append(f'subgroup G >= 2: {bad}')
        if not deterministic_ok:
            reasons.append('deterministic checks failed')
        if (bad or not deterministic_ok) and verdict == 'accepted':
            verdict = 'rejected'
    if verdict == 'accepted' and (mae is None or subgroup_g is None or deterministic_ok is None):
        verdict = 'incomplete'
    return verdict, reasons


def needs_tiebreak(r, g, n0, margin=DEFAULT_MARGIN):
    """Unresolved items get a 3rd run only when R/G alone would already pass."""
    return r - g >= max(n0 + margin, MIN_NET) and g <= MAX_G


def should_stop(history, max_steps=MAX_STEPS):
    """history: [{'R': r, 'N0': n0}, ...] per step. Stop at the step cap, or when the last two
    candidates both had R <= N0 (repairs have sunk to the noise level)."""
    if len(history) >= max_steps:
        return True, f'step cap {max_steps}'
    last = history[-2:]
    if len(last) == 2 and all(h['R'] <= h['N0'] for h in last):
        return True, 'two consecutive steps with R <= N0'
    return False, ''


def step_summary(rows, parent, candidate, *, step, n0, subgroups=None, gold=None,
                 deterministic_ok=None, margin=DEFAULT_MARGIN, split='selection'):
    """Build one ledger_steps.jsonl record from the per-run ledger.
    subgroups: {item: 'high'|'mid'|'low'}. gold: {item: score}, needed for the MAE condition."""
    p_runs, c_runs = runs_for(rows, parent, split), runs_for(rows, candidate, split)
    if _common_run_count(p_runs) < PARENT_RUNS:
        raise ValueError(f'parent needs {PARENT_RUNS} runs per item')
    c_counts = {len(v) for v in c_runs.values()}
    if not c_counts or min(c_counts) < CANDIDATE_RUNS:
        raise ValueError(f'candidate needs {CANDIDATE_RUNS} runs per item')
    p_labels = labels(p_runs)
    rg = repairs_regressions(p_labels, c_runs)
    r, g = len(rg['repaired']), len(rg['regressed'])
    potential, tiebreak = [], 0
    if needs_tiebreak(r, g, n0, margin) and rg['unresolved']:
        missing = [i for i in rg['unresolved'] if len(c_runs[i]) < CANDIDATE_RUNS + 1]
        if missing:
            return {'candidate_sha256': candidate, 'parent_sha256': parent, 'step': step,
                    'verdict': 'needs_tiebreak', 'tiebreak_items': missing, 'rule_version': RULE_VERSION}
        potential, tiebreak = potential_regressions(p_labels, c_runs, rg['unresolved']), 1
    mae = None
    if gold is not None:
        p_scores = _scores(rows, parent, split)
        c_scores = {i: s[:CANDIDATE_RUNS] for i, s in _scores(rows, candidate, split).items()}
        improvement, ci = paired_bootstrap_ci(mae_per_item(p_scores, gold), mae_per_item(c_scores, gold))
        mae = {'improvement': improvement, 'ci90': ci, 'aa_band': aa_mae_band(p_scores, gold)}
    sub_g = None
    if subgroups is not None:
        sub_g = {k: 0 for k in sorted(set(subgroups.values()))}
        for item in rg['regressed'] + potential:
            sub_g[subgroups[item]] += 1
    verdict, reasons = decide(r, g, n0, potential=len(potential), mae=mae, subgroup_g=sub_g,
                              deterministic_ok=deterministic_ok, margin=margin)
    counts = {k: sum(v == k for v in p_labels.values()) for k in (STABLE_PASS, STABLE_FAIL, FRAGILE)}
    return {'candidate_sha256': candidate, 'parent_sha256': parent, 'step': step,
            'runs': {'parent': PARENT_RUNS, 'candidate': CANDIDATE_RUNS, 'tiebreak': tiebreak},
            'labels_parent': counts, 'R': r, 'G': g, 'potential_regressions': len(potential),
            'unresolved': len(rg['unresolved']), 'N0': n0, 'margin': margin,
            'flip_rate': flip_rate(p_runs), 'mcnemar_p': mcnemar_p(r, g),
            'mae_delta': None if mae is None else -mae['improvement'],
            'ci90': None if mae is None else [-mae['ci90'][1], -mae['ci90'][0]],
            'aa_mae_band': None if mae is None else mae['aa_band'],
            'subgroup': None if sub_g is None else {k: {'G': v} for k, v in sub_g.items()},
            'rule_version': RULE_VERSION, 'verdict': verdict, 'reasons': reasons,
            # for humans only: never put these into an optimizer prompt (no teaching to the test)
            'regressed_items': rg['regressed'] + potential}


def _scores(rows, version, split):
    by_item = {}
    for r in rows:
        if r['version_sha256'] == version and r.get('split', 'selection') == split:
            if r.get('eval_score') is None:
                raise ValueError(f"MAE needs eval_score on every row ({r['item_id']})")
            by_item.setdefault(r['item_id'], []).append((r['run_index'], float(r['eval_score'])))
    return {i: [s for _, s in sorted(v)] for i, v in by_item.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('summary', help='one ledger_steps record from a ledger')
    s.add_argument('ledger')
    s.add_argument('--parent', required=True)
    s.add_argument('--candidate', required=True)
    s.add_argument('--step', type=int, default=1)
    s.add_argument('--n0', type=int, help='default: measured from the parent runs')
    s.add_argument('--subgroups', help='json {item: high|mid|low}')
    s.add_argument('--gold', help='json {item: score}; enables the MAE condition')
    s.add_argument('--deterministic-ok', choices=['yes', 'no'])
    s.add_argument('--margin', type=int, default=DEFAULT_MARGIN)
    a = ap.parse_args(argv)
    rows = read_ledger(a.ledger)
    n0 = a.n0 if a.n0 is not None else noise_n0(runs_for(rows, a.parent))
    load = lambda p: json.loads(Path(p).read_text()) if p else None
    det = None if a.deterministic_ok is None else a.deterministic_ok == 'yes'
    rec = step_summary(rows, a.parent, a.candidate, step=a.step, n0=n0, subgroups=load(a.subgroups),
                       gold=load(a.gold), deterministic_ok=det, margin=a.margin)
    json.dump(rec, sys.stdout, ensure_ascii=False, indent=1)
    print()


if __name__ == '__main__':
    main()
