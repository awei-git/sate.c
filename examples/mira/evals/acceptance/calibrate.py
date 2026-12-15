"""Calibration of the paired-v1 gate: false-accept rate when the candidate is the incumbent,
plus power against a few true repairs. Spends no eval budget.

Only the count conditions are simulated (conditions 1 and 2, with the tie-break run); the MAE,
subgroup and deterministic conditions would only reject more, so the rate is an upper bound.

Per-item pass probabilities come from either
  * synthetic profiles (share of always-pass / always-fail / coin-flip items), or
  * historical k=3 reveals (`<round>/reveal_k3.json`, rows with eval_mid_runs = 3 independent
    runs of one unchanged version and gold_score): p_i = (passes + 0.5) / (3 + 1).

    python3 calibrate.py [--history <runs_dir>] [--trials 20000] [--json out.json]

Only aggregates are printed; item ids and scores from history runs are never written out.
"""
import argparse
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_accept as pa  # noqa: E402

N_ITEMS = 30
TARGET_FALSE_ACCEPT = 0.10

# (stable-pass share, stable-fail share, p for the rest); rest are fragile items.
PROFILES = {
    'low-noise':  (0.60, 0.30, 0.5),
    'mid-noise':  (0.50, 0.25, 0.5),
    'high-noise': (0.35, 0.20, 0.5),
}


def profile_probs(name, n=N_ITEMS, solid=0.97):
    sp, sf, mid = PROFILES[name]
    a, b = round(sp * n), round(sf * n)
    return [solid] * a + [1 - solid] * b + [mid] * (n - a - b)


def history_probs(runs_dir):
    """One probability list per reveal_k3.json found; plus observed per-run flip rate."""
    out = []
    for f in sorted(Path(runs_dir).glob('*/reveal_k3.json')):
        rows = json.loads(f.read_text())['rows']
        runs = {}
        for r in rows:
            mids = r.get('eval_mid_runs')
            if not mids or r.get('gold_score') is None:
                continue
            runs[r['cal_id']] = [abs(m - r['gold_score']) <= pa.PASS_TOLERANCE for m in mids]
        if not runs:
            continue
        probs = [(sum(p) + 0.5) / (len(p) + 1) for p in runs.values()]
        out.append({'source': f.parent.name, 'items': len(runs), 'runs': len(next(iter(runs.values()))),
                    'flip_rate': pa.flip_rate(runs),
                    'labels': {k: sum(pa.label(p) == k for p in runs.values())
                               for k in (pa.STABLE_PASS, pa.STABLE_FAIL, pa.FRAGILE)},
                    'probs': probs})
    return out


def _draw(rng, probs, k):
    return {i: [rng.random() < p for _ in range(k)] for i, p in enumerate(probs)}


def one_trial(rng, parent_probs, cand_probs, margin):
    parent = _draw(rng, parent_probs, pa.PARENT_RUNS)
    n0 = pa.noise_n0(parent)
    labels = pa.labels(parent)
    cand = _draw(rng, cand_probs, pa.CANDIDATE_RUNS + 1)   # 3rd run used only on tie-break
    rg = pa.repairs_regressions(labels, cand)
    r, g = len(rg['repaired']), len(rg['regressed'])
    if not pa.needs_tiebreak(r, g, n0, margin):
        return False, n0
    potential = pa.potential_regressions(labels, cand, rg['unresolved'])
    return g + len(potential) <= pa.MAX_G, n0


def accept_rate(rng, parent_probs, cand_probs, margin, trials):
    hits, n0s = 0, []
    for _ in range(trials):
        ok, n0 = one_trial(rng, parent_probs, cand_probs, margin)
        hits += ok
        n0s.append(n0)
    return hits / trials, sum(n0s) / len(n0s)


def improved(probs, k, to=0.9):
    """True improvement: the k lowest-probability items become reliably passing."""
    order = sorted(range(len(probs)), key=lambda i: probs[i])[:k]
    return [to if i in order else p for i, p in enumerate(probs)]


def run(trials, history_dir=None, seed=737):
    rng = random.Random(seed)
    sets = [{'source': f'synthetic:{name}', 'probs': profile_probs(name)} for name in PROFILES]
    hist = history_probs(history_dir) if history_dir else []
    sets += hist
    results = []
    for s in sets:
        row = {'source': s['source'], 'items': len(s['probs'])}
        for key in ('flip_rate', 'labels', 'runs'):
            if key in s:
                row[key] = s[key]
        for margin in (1, 2):
            fa, mean_n0 = accept_rate(rng, s['probs'], s['probs'], margin, trials)
            row[f'margin{margin}'] = {
                'false_accept': fa, 'mean_N0': mean_n0,
                'power_3_repairs': accept_rate(rng, s['probs'], improved(s['probs'], 3), margin, trials)[0],
                'power_5_repairs': accept_rate(rng, s['probs'], improved(s['probs'], 5), margin, trials)[0],
            }
        results.append(row)
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--history', help='runs dir holding <round>/reveal_k3.json (no default)')
    ap.add_argument('--trials', type=int, default=20000)
    ap.add_argument('--json')
    a = ap.parse_args(argv)
    results = run(a.trials, a.history)
    print(f"{'source':24} {'flip':>6} {'m':>2} {'N0':>5} {'false-acc':>9} {'pow@3':>6} {'pow@5':>6}")
    for r in results:
        flip = f"{r['flip_rate']:.3f}" if 'flip_rate' in r else '-'
        for m in (1, 2):
            x = r[f'margin{m}']
            print(f"{r['source']:24} {flip:>6} {m:>2} {x['mean_N0']:5.2f} {x['false_accept']:9.3f} "
                  f"{x['power_3_repairs']:6.3f} {x['power_5_repairs']:6.3f}")
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1, ensure_ascii=False) + '\n')
    worst = max(r['margin1']['false_accept'] for r in results)
    print(f'\nworst false-accept at margin 1: {worst:.3f} (target <= {TARGET_FALSE_ACCEPT})')


if __name__ == '__main__':
    main()
