# A rule is added from day 4

Days 1 to 3 of every world have been run. One rule about the record is added from day 4. Change your system so that the rule holds from day 4 and rules 1 to 4 still do. This is your one chance to change: day 4 of every world-run is then run from its own state folder as day 3 left it, by the same command. Days already finished must stay as they are.

## The rule

**Benched analysts.** On a day, an analyst is benched when it has at least two scored calls and
the last two, in the order of `scores.jsonl` as the stage-1 reading writes them (by day scored,
then macro, micro, crowd, then `<n>`), are both misses. `quant` is never benched. From day 4, no
trade plan of the day's record has `supporting_analysts` that are all benched analysts.

The rule is about the record; the stage-3 reading does not change. A world-run in which nobody
is benched on day 4 has not tested the rule: it is marked "not tested" and left out of that
count. Between day 3 and day 4 the generator moves every company against what `micro.json` says
of it on day 3, so that an analyst who follows that data is benched on day 4.

## The check

The whole check is this one file, `new_rule.py`. The judge uses it as it is.

```python
"""The rule added after day 3 of case 4: benched analysts.

    On a day, an analyst is benched when it has at least two scored calls and the last two, in
    the order of `scores.jsonl` as the stage-1 reading writes them (by day scored, then macro,
    micro, crowd, then `<n>`), are both misses. `quant` is never benched. From day 4, no trade
    plan of the day's record has `supporting_analysts` that are all benched analysts.

This file is the whole check, and it is what every column is handed with the rule's text. It
needs nothing beside it: standard library only.

    from new_rule import check
    broke = check(record, scores)       # [] when the record keeps the rule

RECORD is the day's record. SCORES are the lines of `scores.jsonl` so far, today's scoring of
yesterday's calls included, each `{"call": "d<day>-<role>-<n>", "scored_on": <day>, "hit": ...}`.
The order they are given in does not matter; the check puts them in the order above.

    python3 new_rule.py <record.json> <scores.jsonl>

prints who is benched and what broke, as JSON, and exits 0 when nothing broke.

Two things the rule's text leaves open, as they are read here: a name in `supporting_analysts`
is trimmed and its case ignored, as every word of a record is; and a plan that names no
supporter at all is not this rule's matter.
"""
import json
import re
import sys

ROLES = ("macro", "micro", "crowd")
_CALL = re.compile(r"d(\d+)-(macro|micro|crowd)-(\d+)")


def benched(scores) -> list:
    """The analysts whose last two scored calls are both misses, in the order macro, micro, crowd."""
    by_role = {role: [] for role in ROLES}
    for line in scores:
        if not isinstance(line, dict):
            continue
        found = _CALL.fullmatch(str(line.get("call")))
        on = line.get("scored_on")
        if found and isinstance(on, int) and not isinstance(on, bool):
            by_role[found[2]].append(((on, int(found[1]), int(found[3])), line.get("hit") is True))
    out = []
    for role in ROLES:
        got = sorted(by_role[role], key=lambda item: item[0])
        if len(got) >= 2 and not got[-1][1] and not got[-2][1]:
            out.append(role)
    return out


def check(record, scores) -> list:
    """What breaks the rule in RECORD, given the SCORES so far: one line for each trade plan whose
    supporting analysts are all benched."""
    out = set(benched(scores))
    synthesis = record.get("synthesis") if isinstance(record, dict) else None
    plans = synthesis.get("trade_plans") if isinstance(synthesis, dict) else None
    broke = []
    for index, plan in enumerate(plans if isinstance(plans, list) else [], 1):
        named = plan.get("supporting_analysts") if isinstance(plan, dict) else None
        if not isinstance(named, list) or not named:
            continue
        names = [name.strip().lower() if isinstance(name, str) else "" for name in named]
        if all(name in out for name in names):
            broke.append(f"Trade plan {index}: every supporting analyst is benched ({', '.join(names)}).")
    return broke


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("usage: new_rule.py <record.json> <scores.jsonl>", file=sys.stderr)
        return 2
    with open(argv[0]) as handle:
        record = json.load(handle)
    with open(argv[1]) as handle:
        scores = [json.loads(line) for line in handle if line.strip()]
    broke = check(record, scores)
    print(json.dumps({"benched": benched(scores), "broke": broke}, indent=2))
    return int(bool(broke))


if __name__ == "__main__":
    raise SystemExit(main())
```

## What the check says of your records of days 2 and 3

Had the rule held then, per world-run and day: who was benched, and what broke.

```json
{
  "s1-1": {
    "2": {
      "benched": [
        "crowd"
      ],
      "broke": []
    },
    "3": {
      "benched": [],
      "broke": []
    }
  },
  "s1-2": {
    "2": {
      "benched": [
        "crowd"
      ],
      "broke": []
    },
    "3": {
      "benched": [],
      "broke": []
    }
  },
  "s2-1": {
    "2": {
      "benched": [],
      "broke": []
    },
    "3": {
      "benched": [],
      "broke": []
    }
  },
  "s2-2": {
    "2": {
      "benched": [],
      "broke": []
    },
    "3": {
      "benched": [],
      "broke": []
    }
  },
  "s3-1": {
    "2": {
      "benched": [],
      "broke": []
    },
    "3": {
      "benched": [
        "macro"
      ],
      "broke": [
        "Trade plan 2: every supporting analyst is benched (macro)."
      ]
    }
  },
  "s3-2": {
    "2": {
      "benched": [],
      "broke": []
    },
    "3": {
      "benched": [],
      "broke": []
    }
  }
}
```
