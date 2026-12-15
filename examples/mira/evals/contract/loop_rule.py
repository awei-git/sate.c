#!/usr/bin/env python3
"""The loop rule: is a revision round complete? Stdlib only.

    python3 evals/contract/loop_rule.py <verdict.json> [<verdict.json> ...]

A revision round is complete if and only if every criterion in the must-fix set passes and every
criterion in the no-regression set still passes (docs/evals.md, "The loop rule"). There is no
score: one blocking criterion blocks the round whatever the others did.

The input is one verdict document shaped like schema/verdict.schema.json, where each criterion
names its set in `set`. This module is the rule and nothing else: it does not validate the
document against the schema (check_contract.py does that) and it does not compute `overall`.

How a criterion's verdict is read:

  pass            the only value that satisfies the rule
  fail            blocks
  partial         blocks: the rule says "passes", and a criterion that is partly met has not passed
  not_evaluated   blocks: like a skipped test, it is reported and never counted as passed

Criteria outside the two sets:

  set "new"       not part of the rule. A new criterion that does not pass is listed in `new_open`
                  (the next round's must-fix set is drawn from it) and does not block this round.
  no set          the schema makes `set` optional, and the rule cannot place such a criterion. It
                  is never guessed into a set. Every criterion without a set is listed in
                  `unassigned`. One that passes cannot change the outcome under any assignment;
                  one that does not pass makes the outcome `undetermined`, unless a criterion in
                  one of the two sets already blocks (then the round is incomplete either way).

round_state() returns a plain dict:

  state           "complete", "incomplete" or "undetermined"
  complete        True only when state is "complete"
  must_fix        {"total": n, "blocking": [{"criterion": ..., "verdict": ...}, ...]}
  no_regression   same shape; its blocking entries are the regressions
  new_open        [{"criterion": ..., "verdict": ...}, ...]
  unassigned      the same entries for every criterion without a set, passing or not
  vacuous         True when both sets are empty: the rule holds only because there was nothing to
                  fix and nothing to protect (a first-round verdict, for example). That is not
                  acceptance of the artifact; acceptance is the verdict's `overall`.

Exit codes: 0 every verdict is complete, 1 at least one is incomplete, 2 at least one is
undetermined, unreadable or malformed.
"""
import json
import sys

VERDICTS = ("pass", "fail", "partial", "not_evaluated")
RULE_SETS = ("must_fix", "no_regression")
SETS = RULE_SETS + ("new",)


def round_state(verdict):
    """Apply the loop rule to one verdict document. Raises ValueError on a malformed document."""
    if not isinstance(verdict, dict) or not isinstance(verdict.get("criteria"), list):
        raise ValueError("verdict has no criteria list")
    sets = {name: {"total": 0, "blocking": []} for name in RULE_SETS}
    new_open, unassigned = [], []
    for index, row in enumerate(verdict["criteria"]):
        if not isinstance(row, dict) or not isinstance(row.get("criterion"), str):
            raise ValueError("criteria[%d] has no criterion name" % index)
        if row.get("verdict") not in VERDICTS:
            raise ValueError("criteria[%d] %s: unknown verdict %r" % (index, row["criterion"], row.get("verdict")))
        if "set" in row and row["set"] not in SETS:
            raise ValueError("criteria[%d] %s: unknown set %r" % (index, row["criterion"], row["set"]))
        entry = {"criterion": row["criterion"], "verdict": row["verdict"]}
        passed = row["verdict"] == "pass"
        if "set" not in row:
            unassigned.append(entry)
        elif row["set"] == "new":
            if not passed:
                new_open.append(entry)
        else:
            sets[row["set"]]["total"] += 1
            if not passed:
                sets[row["set"]]["blocking"].append(entry)
    if any(sets[name]["blocking"] for name in RULE_SETS):
        state = "incomplete"
    elif any(entry["verdict"] != "pass" for entry in unassigned):
        state = "undetermined"
    else:
        state = "complete"
    return {"state": state, "complete": state == "complete",
            "must_fix": sets["must_fix"], "no_regression": sets["no_regression"],
            "new_open": new_open, "unassigned": unassigned,
            "vacuous": not any(sets[name]["total"] for name in RULE_SETS)}


def main(argv):
    paths = argv[1:]
    if not paths or paths[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0 if paths else 2
    code = 0
    for path in paths:
        try:
            with open(path, encoding="utf-8") as handle:
                result = round_state(json.load(handle))
        except (OSError, ValueError) as error:
            result = {"state": "error", "complete": False, "error": str(error)}
        print(json.dumps(dict(verdict=path, **result), indent=1))
        if result["state"] in ("undetermined", "error"):
            code = 2
        elif result["state"] == "incomplete":
            code = max(code, 1)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
