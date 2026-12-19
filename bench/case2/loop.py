"""Drive the case 2 repair loop with public commands and an external ledger."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1] / "src/build_agentic_system.py"


def call(script, *args):
    return subprocess.run(["python3", str(script), *map(str, args)], capture_output=True, text=True)


def checked(done, allowed=(0,)):
    if done.returncode not in allowed:
        diagnostic(done)
        raise SystemExit(done.returncode if done.returncode >= 0 else 128 - done.returncode)
    return done.stdout


def diagnostic(done):
    print(f"command exited {done.returncode}", file=sys.stderr)
    print("\n".join((done.stderr or done.stdout).splitlines()[-8:]), file=sys.stderr)


def engine(args, *opts):
    return call(ENGINE, args.desk, "--state", args.state, "--world", args.world, *opts)


def read(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def records(state, name):
    path = state / "runtime" / f"{name}.jsonl"
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                yield json.loads(line)
            except ValueError:
                continue


def amount(value):
    if type(value) in (int, float):
        number = Decimal(str(value))
        if number.is_finite() and number >= 0:
            return number
    return None


def probe_usd(path):
    probe = read(path).get("probe") or {}
    return amount((probe.get("cost") or {}).get("money_usd"))


def costs(parts):
    # Each pair is (inclusive total, builder share). Use whichever amount was recorded once.
    def complete(values):
        return None if None in values else float(sum(values))

    return {
        "usd": complete([total for total, _ in parts]),
        "desk_usd": complete([total - builder if total is not None and builder is not None and total >= builder
                              else None for total, builder in parts]),
        "builder_usd": complete([builder for _, builder in parts]),
        "known_usd": float(sum(total if total is not None else builder or 0 for total, builder in parts)),
        "unknown": any(total is None or builder is None or total < builder for total, builder in parts),
    }


def build_costs(state, before):
    reports = {q["proposal"]: q["report"] for path in (state / "human").glob("*.question.json")
               if (q := read(path)).get("proposal") and q.get("report")}
    for row in records(state, "builds"):
        proposal = row["proposal"]
        if proposal in before:
            continue
        paths = list((state / "builds" / proposal / "state/runs").glob("*.json"))
        values = [probe_usd(path) for path in paths]
        builder = sum(values) if values and None not in values else None
        budget = reports.get(proposal, {}).get("budget") or {}
        total = amount((budget.get("money_usd") or {}).get("spent"))
        yield total, builder


def run(args, result, before):
    judge_state = args.judge_state or args.world
    name = judge_state.name or judge_state.resolve().name
    folder = args.out / name
    output, metadata = folder / "output.json", folder / "run.json"
    if any(path.resolve().is_relative_to(args.state.resolve()) or path.resolve() == args.ledger.resolve()
           for path in (output, metadata)):
        raise ValueError("result files must be outside engine state and separate from the ledger")
    done = engine(args, "--run", json.dumps({"state": name}))
    try:
        value = json.loads(done.stdout) if done.stdout.strip() else {}
    except ValueError:
        value = {}
    if not isinstance(value, dict):
        value = {}
    run_id = value.get("run_id")
    path = args.state / "runs" / f"{run_id}.json"
    probe = read(path).get("probe") or {}
    desk = probe_usd(path)
    builds = list(build_costs(args.state, before))
    # An approval budget from an inline build already includes the task's desk run.
    result.update(costs(builds or [(desk, Decimal(0))]))
    if builds and result["usd"] is None and desk is not None:
        result["known_usd"] = float(Decimal(str(result["known_usd"])) + desk)
    counts = Counter(row["name"] for row in records(args.state, "tool-calls")
                     if run_id and row.get("run") == run_id and row.get("outcome") == "ok" and not row.get("exit"))
    result.update(state=name, run_id=run_id, status=value.get("status", "error"),
                  seconds=probe.get("elapsed"), tool_calls_by_name=dict(counts), engine_exit=done.returncode)
    folder.mkdir(parents=True, exist_ok=True)
    metadata.write_text(json.dumps(result) + "\n")
    if result["status"] != "accepted":
        output.unlink(missing_ok=True)
    checked(done, (0, 2))
    if done.returncode == 2 and done.stderr:
        diagnostic(done)
    if done.returncode == 0 and result["status"] != "accepted":
        raise ValueError("engine did not return an accepted run")
    if result["status"] == "accepted":
        output.write_text(json.dumps(value["artifact"]) + "\n")
        judged = call(HERE / "judge.py", judge_state, args.answer, output)
        try:
            score = json.loads(checked(judged, (0, 1)))
        except ValueError:
            checked(judged)
            raise
        if "error" in score:
            checked(judged)
            raise ValueError(score["error"])
        result["counts"] = {key: len(items) for key, items in score.items()}


def fix(args, result, before):
    said = checked(call(HERE / "say_wrong.py", args.world, args.answer, args.output))
    finding = json.loads(said) if said.strip() else {}
    if not finding.get("expect"):
        result.update(costs([]), status="no_expect", reason="say_wrong.py supplied no expected answer")
        return
    wrong = checked(engine(args, "--wrong", args.run, "--why", finding["why"],
                           "--expect", json.dumps(finding["expect"])))
    error_id, = re.findall(r"^\s*(e\d+): .* said wrong,", wrong, re.MULTILINE)
    done = engine(args, "--fix")
    result.update(costs(list(build_costs(args.state, before))), error_id=error_id)
    for row in reversed(list(records(args.state, "fixes"))):
        if row.get("error") == error_id and row.get("question") and Path(row["question"]).name == row["question"]:
            stem = row["question"]
            question = args.state / "human" / f"{stem}.question.json"
            if question.is_file() and not question.with_name(f"{stem}.answer.json").exists():
                break
    else:
        checked(done)
        raise ValueError(f"no unanswered repair question for {error_id}")
    waiting = re.search(r": (\d+) errors open, \1 of them waiting for a human$", done.stdout.rstrip())
    checked(done, (0, 1) if waiting else (0,))
    confirmed = call(HERE / "confirm_fix.py", args.state, args.world, args.answer, "--question", question.name)
    result.update(status="awaiting_approval", question=str(question), confirm_fix=json.loads(checked(confirmed)))


def adopt(args, result, before):
    import yaml

    done = engine(args, "--fix")
    result.update(costs(list(build_costs(args.state, before))), status="processed",
                  adopted=re.findall(r"^\s*fixed\s+(e\d+):", done.stdout, re.MULTILINE))
    checked(done)
    tools = yaml.safe_load((args.desk / "tooluse.yaml").read_text())["tools"]
    result["has_file_sha256"] = any(tool["name"] == "file.sha256" for tool in tools)


def main():
    if not yaml_available():
        print("loop.py requires PyYAML in the python3 on PATH", file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for action in (run, fix, adopt):
        sub = subs.add_parser(action.__name__)
        sub.set_defaults(action=action)
        sub.add_argument("desk", type=Path)
        for name in ("state", "world", "ledger"):
            sub.add_argument(f"--{name}", type=Path, required=True)
        sub.add_argument("--cap", type=Decimal, required=True)
        for name in {run: ("answer", "out"), fix: ("answer", "output", "run"), adopt: ()}[action]:
            sub.add_argument(f"--{name}", type=str if name == "run" else Path, required=True)
        if action is run:
            sub.add_argument("--judge-state", type=Path, help="original state directory for scoring and naming")
    args = parser.parse_args()
    if not args.cap.is_finite() or args.cap < 0:
        parser.error("--cap must be finite and non-negative")
    if args.ledger.resolve().is_relative_to(args.state.resolve()):
        parser.error("--ledger must be outside engine state")
    try:
        with args.ledger.open("a+") as ledger:
            fcntl.flock(ledger, fcntl.LOCK_EX)
            ledger.seek(0)
            rows = (json.loads(line) for line in ledger if line.strip())
            spent = sum(Decimal(str(row.get("known_usd", row.get("usd")) or 0)) for row in rows)
            if spent >= args.cap:
                print(f"ledger cap reached ({spent} USD spent)", file=sys.stderr)
                return 3
            before = {row["proposal"] for row in records(args.state, "builds")}
            result = {"command": args.command, "status": "error", **costs([(None, None)])}
            try:
                args.action(args, result, before)
            except (SystemExit, OSError, ValueError, KeyError, TypeError):
                result["status"] = "error"
                raise
            finally:
                result["time"] = datetime.now(timezone.utc).isoformat()
                ledger.write(json.dumps(result) + "\n")
                print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"loop.py: {error}", file=sys.stderr)
        return 1
    return 0


def yaml_available():
    try:
        return subprocess.run(["python3", "-c", "import yaml"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


if __name__ == "__main__":
    raise SystemExit(main())
