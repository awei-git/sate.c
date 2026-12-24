"""The desk's one oracle: rules 1 to 4 of case 3, applied where a part is made.

    python3 rules.py view <role>          a round-1 view: it holds a trade, and rule 3 on its trades
    python3 rules.py response <role>      a round-2 response: an object without an `error` key
    python3 rules.py synthesis all        the synthesis: rules 1 and 2
    python3 rules.py record all           the chair's artifact, as the record it stands for: rules 1 to 4

It reads the task, the candidate and what came back accepted from standard input, and the state's
files from the folder it is started in. The last line it prints is one JSON object: `holds`,
`reasons`, and for a record `accepted`, the name of each agent's result that stands.

No rule is written here. `check.py`, `reading.py` and `run_package.py` of `bench/case3` are
imported: they are looked for in the folders on PATH, the one thing of the caller's environment
the engine passes to a script, and `run_package.py` puts its own folder there. Where they are not
found, nothing is accepted.
"""
import json
import os
import sys
from pathlib import Path

NEEDED = ("check.py", "reading.py", "run_package.py")
NO_TRADE = ("The view holds no trade as the contract reads one: an object with a `trades` list of trade objects, "
            "or one trade object with a top-level `symbol` or `ticker`.")
NO_RESPONSE = "The response must be one JSON object, and it must not hold an `error` key."


def rules_folder() -> str:
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if folder and all((Path(folder) / name).is_file() for name in NEEDED):
            return folder
    raise SystemExit("the rules of case 3 (bench/case3) are not in a folder on PATH; nothing is accepted without them")


def reasons(part: str, role: str, facts: dict) -> tuple:
    """(why the candidate is not accepted, what else the answer says)."""
    sys.path.insert(0, rules_folder())
    import check
    import reading
    import run_package

    artifact, payload = facts.get("artifact"), facts.get("payload") or {}
    if part == "view":
        no_trade = [] if reading.trades_of(artifact) else [NO_TRADE]
        return no_trade + check.rules(Path("."), {"round1": {role: artifact}})["3"], {}
    if part == "response":
        return ([] if check.response_ok(artifact) else [NO_RESPONSE]), {}
    if part == "synthesis":
        found = check.rules(Path("."), {"synthesis": artifact})
        return found["1"] + found["2"], {}
    returned = facts.get("returned") or []
    record = run_package.record_of(payload.get("state"), artifact, returned)
    found = check.rules(Path("."), record)
    return ([failure["message"] for failure in record["failures"]] + found["1"] + found["2"] + found["3"] + found["4"],
            {"accepted": run_package.standing(returned)})


if __name__ == "__main__":
    why, more = reasons(sys.argv[1], sys.argv[2], json.load(sys.stdin))
    print(json.dumps({"holds": not why, "reasons": why, **more}, ensure_ascii=False))
    sys.exit(1 if why else 0)
