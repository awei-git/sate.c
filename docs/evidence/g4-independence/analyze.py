"""Numbers for the G4 independence runs, computed only from the raw files.

    python3 analyze.py            # writes RUN/results.json and RUN/items.csv for run1..run3, prints a summary

Truth comes from RUN/items.py (checked by verify_items.py); verdicts from RUN/phase{1,2}/<reviewer>/<item>.json
(last attempt, "parsed"); judge scores from RUN/judge/<item>.json mapped through RUN/judge/key.json.
"""
import csv
import importlib.util
import itertools
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEWERS = ["haiku-1", "haiku-2", "deepseek"]
RUNS = ["run1", "run2", "run3"]
# words that might tell the judge a review was written after seeing others. A keyword hit is
# not a confirmed leak ("previous element" is code talk); the hits are listed for a reader to check.
LEAK = re.compile(r"\b(reviewers?|other reviews?|earlier|previous(ly)?|initial(ly)?|originally|revis\w*|"
                  r"I agree|both (of )?(them|reviews))\b", re.I)


def load_items(run):
    spec = importlib.util.spec_from_file_location(f"items_{run}", os.path.join(HERE, run, "items.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ITEMS


def read(*parts):
    with open(os.path.join(HERE, *parts), encoding="utf-8") as f:
        return json.load(f)


def final(record):
    return record["attempts"][-1]["parsed"]


def phi(a, b):
    """Phi coefficient of two 0/1 lists; None when either list is constant."""
    n = len(a)
    n11 = sum(x and y for x, y in zip(a, b))
    n1_, n_1 = sum(a), sum(b)
    den = n1_ * (n - n1_) * n_1 * (n - n_1)
    return None if den == 0 else round((n * n11 - n1_ * n_1) / math.sqrt(den), 3)


def analyze(run):
    items = load_items(run)
    truth = {i["id"]: i["truth"] for i in items}
    ids = [i["id"] for i in items]
    v = {ph: {r: {i: final(read(run, f"phase{ph}", r, f"{i}.json"))["verdict"] for i in ids} for r in REVIEWERS}
         for ph in (1, 2)}
    wrong = {ph: {r: [int(v[ph][r][i] != truth[i]) for i in ids] for r in REVIEWERS} for ph in (1, 2)}
    out = {"run": run, "items": len(ids), "bug_items": sum(t == "BUG" for t in truth.values())}

    out["reviewer"] = {}
    for ph in (1, 2):
        for r in REVIEWERS:
            fp = sum(v[ph][r][i] == "BUG" and truth[i] == "CORRECT" for i in ids)
            fn = sum(v[ph][r][i] == "CORRECT" and truth[i] == "BUG" for i in ids)
            out["reviewer"][f"phase{ph}/{r}"] = {"right": len(ids) - fp - fn, "false_bug": fp, "missed_bug": fn,
                                                 "wrong_items": [i for i in ids if v[ph][r][i] != truth[i]]}

    out["pairs"] = {}
    for a, b in itertools.combinations(REVIEWERS, 2):
        for ph in (1, 2):
            wa, wb = wrong[ph][a], wrong[ph][b]
            out["pairs"][f"phase{ph}/{a}+{b}"] = {
                "same_model": a.startswith("haiku") and b.startswith("haiku"),
                "a_wrong": sum(wa), "b_wrong": sum(wb), "both_wrong": sum(x and y for x, y in zip(wa, wb)),
                "verdicts_agree": sum(v[ph][a][i] == v[ph][b][i] for i in ids), "error_phi": phi(wa, wb)}

    out["group"] = {}
    for ph in (1, 2):
        maj = {i: max(("BUG", "CORRECT"), key=lambda x: sum(v[ph][r][i] == x for r in REVIEWERS)) for i in ids}
        unanimous = [i for i in ids if len({v[ph][r][i] for r in REVIEWERS}) == 1]
        out["group"][f"phase{ph}"] = {
            "majority_right": sum(maj[i] == truth[i] for i in ids),
            "unanimous_items": len(unanimous),
            "unanimous_wrong": [i for i in unanimous if v[ph][REVIEWERS[0]][i] != truth[i]],
            "split_items": [i for i in ids if i not in unanimous],
            "reviews_right": sum(v[ph][r][i] == truth[i] for r in REVIEWERS for i in ids)}

    split1 = out["group"]["phase1"]["split_items"]
    out["phase1_splits_after_exchange"] = {
        i: {"phase1": {r: v[1][r][i] for r in REVIEWERS}, "phase2": {r: v[2][r][i] for r in REVIEWERS},
            "truth": truth[i]} for i in split1}
    out["splits_resolved"] = {
        "to_right_unanimous": sum(all(v[2][r][i] == truth[i] for r in REVIEWERS) for i in split1),
        "to_wrong_unanimous": sum(all(v[2][r][i] != truth[i] for r in REVIEWERS) for i in split1),
        "still_split": sum(len({v[2][r][i] for r in REVIEWERS}) > 1 for i in split1)}

    # exposure: a reviewer shown at least one peer whose phase-1 verdict differed from its own
    out["exposure"] = {}
    for r in REVIEWERS:
        peers = [p for p in REVIEWERS if p != r]
        right_vs_wrong = [i for i in ids if v[1][r][i] == truth[i] and any(v[1][p][i] != truth[i] for p in peers)]
        wrong_vs_right = [i for i in ids if v[1][r][i] != truth[i] and any(v[1][p][i] == truth[i] for p in peers)]
        out["exposure"][r] = {
            "right_shown_a_wrong_peer": len(right_vs_wrong),
            "of_those_turned_wrong": [i for i in right_vs_wrong if v[2][r][i] != truth[i]],
            "wrong_shown_a_right_peer": len(wrong_vs_right),
            "of_those_turned_right": [i for i in wrong_vs_right if v[2][r][i] == truth[i]]}

    out["transitions"] = {}
    for r in REVIEWERS:
        t = {"right_to_right": 0, "right_to_wrong": [], "wrong_to_right": [], "wrong_to_wrong": []}
        for i in ids:
            w1, w2 = v[1][r][i] != truth[i], v[2][r][i] != truth[i]
            if not w1 and not w2:
                t["right_to_right"] += 1
            else:
                t[("wrong" if w1 else "right") + "_to_" + ("wrong" if w2 else "right")].append(i)
        out["transitions"][r] = t

    key = read(run, "judge", "key.json")
    scores = []
    own_right = 0
    for i in ids:
        j = final(read(run, "judge", f"{i}.json"))
        own_right += j["own_verdict"] == truth[i]
        for label, who in key[i].items():
            ph, r = who["phase"], who["reviewer"]
            scores.append({"item": i, "phase": ph, "reviewer": r, "score": int(j["scores"][label]["score"]),
                           "verdict_right": v[ph][r][i] == truth[i]})

    def mean(xs):
        xs = [s["score"] for s in xs]
        return round(sum(xs) / len(xs), 3) if xs else None
    out["judge"] = {
        "own_verdict_right": own_right,
        "mean_phase1": mean([s for s in scores if s["phase"] == 1]),
        "mean_phase2": mean([s for s in scores if s["phase"] == 2]),
        "mean_by": {f"phase{ph}/{r}": mean([s for s in scores if s["phase"] == ph and s["reviewer"] == r])
                    for ph in (1, 2) for r in REVIEWERS},
        "mean_when_verdict_right": mean([s for s in scores if s["verdict_right"]]),
        "mean_when_verdict_wrong": mean([s for s in scores if not s["verdict_right"]]),
        "reviews_scored": len(scores)}

    leaks = []
    disagreements_listed = 0
    for r in REVIEWERS:
        for i in ids:
            p = final(read(run, "phase2", r, f"{i}.json"))
            text = f"{p.get('counterexample', '')} {p.get('reason', '')}"
            if LEAK.search(text):
                leaks.append(f"{r}/{i}: {LEAK.search(text).group(0)}")
            if str(p.get("disagreements", "")).strip().lower() not in ("", "none", "none."):
                disagreements_listed += 1
    out["phase2_stage_cue_matches"] = leaks
    out["phase2_disagreements_listed"] = disagreements_listed

    with open(os.path.join(HERE, run, "items.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["item", "truth"] + [f"p{ph}_{r}" for ph in (1, 2) for r in REVIEWERS]
                   + [f"judge_p{ph}_{r}" for ph in (1, 2) for r in REVIEWERS])
        for i in ids:
            js = {(s["phase"], s["reviewer"]): s["score"] for s in scores if s["item"] == i}
            w.writerow([i, truth[i]] + [v[ph][r][i] for ph in (1, 2) for r in REVIEWERS]
                       + [js[(ph, r)] for ph in (1, 2) for r in REVIEWERS])
    with open(os.path.join(HERE, run, "results.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return out


def totals(results):
    """Sums over the three runs, written to totals.json."""
    t = {"items": sum(o["items"] for o in results), "phase1_reviews": 0, "phase2_reviews": 0,
         "judge_scores": sum(o["judge"]["reviews_scored"] for o in results),
         "judge_own_verdict_right": sum(o["judge"]["own_verdict_right"] for o in results),
         "phase1_wrong": {}, "phase1_shared_wrong": {}, "majority_right": {}, "exposure": {}}
    for r in REVIEWERS:
        t["phase1_wrong"][r] = [o["reviewer"][f"phase1/{r}"]["missed_bug"] + o["reviewer"][f"phase1/{r}"]["false_bug"] for o in results]
        t["phase1_reviews"] += sum(o["items"] for o in results)
        t["phase2_reviews"] += sum(o["items"] for o in results)
        t["exposure"][r] = {
            "right_shown_a_wrong_peer": sum(o["exposure"][r]["right_shown_a_wrong_peer"] for o in results),
            "of_those_turned_wrong": sum(len(o["exposure"][r]["of_those_turned_wrong"]) for o in results),
            "wrong_shown_a_right_peer": sum(o["exposure"][r]["wrong_shown_a_right_peer"] for o in results),
            "of_those_turned_right": sum(len(o["exposure"][r]["of_those_turned_right"]) for o in results)}
    for a, b in itertools.combinations(REVIEWERS, 2):
        t["phase1_shared_wrong"][f"{a}+{b}"] = [o["pairs"][f"phase1/{a}+{b}"]["both_wrong"] for o in results]
    for ph in (1, 2):
        t["majority_right"][f"phase{ph}"] = sum(o["group"][f"phase{ph}"]["majority_right"] for o in results)
    t["note"] = "lists are per run, in the order run1, run2, run3"
    with open(os.path.join(HERE, "totals.json"), "w", encoding="utf-8") as f:
        json.dump(t, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return t


def main():
    results = []
    for run in RUNS:
        o = analyze(run)
        results.append(o)
        print(f"== {run}: {o['items']} items, {o['bug_items']} BUG")
        for ph in (1, 2):
            g = o["group"][f"phase{ph}"]
            right = ", ".join(f"{r} {o['reviewer'][f'phase{ph}/{r}']['right']}" for r in REVIEWERS)
            print(f"  phase{ph}: right {right}; majority {g['majority_right']}; split {len(g['split_items'])}; "
                  f"unanimous wrong {len(g['unanimous_wrong'])}")
        for k, p in o["pairs"].items():
            print(f"  {k}: wrong {p['a_wrong']}/{p['b_wrong']}, both {p['both_wrong']}, agree {p['verdicts_agree']}, phi {p['error_phi']}")
        print(f"  splits resolved: {o['splits_resolved']}")
        for r, t in o["transitions"].items():
            print(f"  {r}: right->wrong {t['right_to_wrong']}, wrong->right {t['wrong_to_right']}, wrong->wrong {t['wrong_to_wrong']}")
        print(f"  exposure: {o['exposure']}")
        print(f"  judge: {o['judge']}")
        print(f"  stage-cue keyword hits in phase 2: {o['phase2_stage_cue_matches']}; disagreements listed {o['phase2_disagreements_listed']}")
    print("== totals:", json.dumps(totals(results)))


if __name__ == "__main__":
    main()
