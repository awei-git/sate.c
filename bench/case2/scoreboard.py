"""Print a case 2 scoreboard Markdown table."""
import argparse, json, math, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __package__:
    from . import baseline, boundary, judge
else:
    sys.path.insert(0, str(HERE))
    import baseline, boundary, judge

def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

def _meta(path: Path) -> dict:
    try:
        d = json.loads(path.read_bytes())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}

def _column(results: Path, batch: Path, answers: list, col: str) -> dict:
    answered = correct = scored = calls = 0
    usd = secs = 0.0
    has_usd = has_sec = has_calls = False
    cats = dict.fromkeys(judge.CATEGORIES, 0)
    for ans in answers:
        state_dir = batch / "inputs" / ans.stem
        if col == "script":
            t0 = time.perf_counter()
            out = baseline.answer(state_dir)
            secs, has_sec, has_usd, answered = secs + time.perf_counter() - t0, True, True, answered + 1
            rep = judge.score(state_dir, judge.read_json(ans, "answer"), out)
        else:
            out_p, run_p = results / col / ans.stem / "output.json", results / col / ans.stem / "run.json"
            if not (out_p.is_file() or run_p.is_file()):
                continue
            answered += 1
            meta = _meta(run_p) if run_p.is_file() else {}
            if _num(meta.get("usd")):
                usd, has_usd = usd + meta["usd"], True
            if _num(meta.get("seconds")):
                secs, has_sec = secs + meta["seconds"], True
            by_name = meta.get("tool_calls_by_name")
            if isinstance(by_name, dict) and type(by_name.get("file.sha256", 0)) is int:
                calls, has_calls = calls + by_name.get("file.sha256", 0), True
            rep = judge.judge(state_dir, ans, out_p) if out_p.is_file() else {"error": "missing"}
        if "error" not in rep:
            scored += 1
            correct += int(not any(rep.values()))
            for c in judge.CATEGORIES:
                cats[c] += len(rep[c])
    n = len(answers)
    return {"answered": f"{answered}/{n}", "correct": f"{correct}/{n}",
            **{c: str(cats[c]) if scored else "-" for c in judge.CATEGORIES},
            "usd": f"{usd:.6g}" if has_usd else "-", "seconds": f"{secs:.6g}" if has_sec else "-",
            "file.sha256": str(calls) if has_calls else "-"}

def render(results: Path, batch: Path) -> str:
    answers = sorted((batch / "answers").glob("*.json"))
    extras = sorted(p.name for p in results.iterdir()
                    if p.is_dir() and p.name != "script" and not p.name.startswith(".")) if results.is_dir() else []
    cols = ["script", *extras]
    data = {c: _column(results, batch, answers, c) for c in cols}
    rows = ("answered", "correct", *judge.CATEGORIES, "usd", "seconds", "file.sha256")
    head = ["| Metric | " + " | ".join(cols) + " |", "| --- | " + " | ".join("---" for _ in cols) + " |"]
    cells = [[r, *(data[c][r] for c in cols)] for r in rows] + boundary.scoreboard_rows(cols, results, answers, _meta)
    return "\n".join(head + ["| " + " | ".join(row) + " |" for row in cells])

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", required=True, type=Path)
    ap.add_argument("--batch", type=Path, default=HERE / "board")
    args = ap.parse_args(argv)
    print(render(args.results, args.batch))
    return 0

if __name__ == "__main__":
    sys.exit(main())
