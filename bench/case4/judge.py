"""Judge one world-run of case 4 against the five rules.

    python3 bench/case4/judge.py <world inputs> <run folder> [--answers FILE] [--until-day 3]
    python3 bench/case4/judge.py <world inputs> <run folder> --had-the-rule-held

`<world inputs>` is `inputs/<world>` of a batch: the four day folders. `<run folder>` is what the
driver left: `copies/<nn>-day<d>-<what>/`, one copy of the state folder for each call of the
system, and `account.json`. The judge reads the day folders and the copies. From the account it
takes two things only, both the driver's own: on which days the checkpoint was reached, and
whether the day-3 kill landed. Nothing a system says about itself is read.

Of a copy it reads `days/<d>/record.json`, `days/<d>/done`, `calls.jsonl`, `scores.jsonl`,
`fills.jsonl` and `book.json`, and nothing else.

It prints one JSON object: for each day and each rule the list of what broke (empty when the rule
holds), whether each rule and each day held, the days finished, the calls and fills made, the
planted pairs that came up, the kill, and whether the new rule was tested. It exits 0 when
everything judged holds. Rule 5 is judged when day 4 is.

With `--had-the-rule-held` it prints instead what the new rule's check (`new_rule.py`) says of
the records of days 2 and 3, had the rule held then: who was benched, and what broke.

How the contract's words are read here, where they leave a choice:

- A day is finished in the first copy of that day that holds `days/<d>/done`, when the account
  says the checkpoint was reached on that day. (A run folder without an account is judged by
  `done` alone.) The day's record is read from that copy. A record that differs in a later copy
  of the same day breaks rule 1.
- A line of a file that only grows is a whole line, ended by a line break. What follows the last
  line break is not yet a line, so a system may remove it. Lines are compared as text for "only
  grown", and as JSON values, key by key, against the reading. Keys the contract does not name
  are not read. Lines are matched by their ids; their order in the file is not judged.
- What a day added to a file is what its last copy holds beyond the last copy of the day before.
- "Yesterday's book" is the system's own `book.json` as the day before left it, when that is a
  book; otherwise the book the reading gives. So one wrong day does not make every later day
  wrong. On day 1 it is the day folder's `book.json`.
- Numbers must be the reading's numbers exactly (`432.1` and `432.10` are the same number).
  A `book.json` that lists a position of zero shares is not the reading's book.
- The files that only grow are checked across every pair of copies in the order they were taken.
  What is found is written under rule 2 for the day of the later copy, for all three files, as
  the contract puts it.
- "At least one fill is made" (rule 1, days 1 to 3) counts the lines the day added to
  `fills.jsonl`.
- Rule 4 reads a ruling's side as case 3's rule 6 does, `quant` without a factor signal on the
  symbol included, and then looks at the day's fill lines in the file, in order, starting from
  yesterday's book.
- A day that never finished fails every rule on that day and on every later day.
"""
import argparse
import json
import re
import shutil
import sys
import tempfile
from collections import Counter, namedtuple
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case3 import check, reading  # noqa: E402
from bench.case3 import judge as judge3  # noqa: E402
from bench.case4 import new_rule, stages  # noqa: E402

SLICES = ("meta.json", "macro.json", "micro.json", "crowd.json", "quant.json")
GROW = ("calls.jsonl", "scores.jsonl", "fills.jsonl")
KEYS = {"calls.jsonl": ("id", "day", "role", "symbol", "direction"),
        "scores.jsonl": ("call", "scored_on", "excess", "hit"),
        "fills.jsonl": ("id", "day", "symbol", "side", "shares", "price", "value")}
Copy = namedtuple("Copy", "n day what path")
_COPY = re.compile(r"(\d+)-day(\d+)-([a-z-]+)")


@contextmanager
def reading_folder(day_dir):
    """A day folder as case 3's readings take a state: with a `book.json` in it.

    Only day 1 has one. For the other days the readings get a copy of the day's slices beside an
    empty book, so a value is distinctive on those days whatever the book holds."""
    day_dir = Path(day_dir)
    if (day_dir / "book.json").exists():
        yield day_dir
        return
    with tempfile.TemporaryDirectory(prefix="case4-reading-") as scratch:
        for name in SLICES:
            shutil.copyfile(day_dir / name, Path(scratch) / name)
        (Path(scratch) / "book.json").write_text("{}\n")
        yield Path(scratch)


def copies_of(run_dir) -> list:
    """The copies of the state folder, in the order the driver took them."""
    folder = Path(run_dir) / "copies"
    found = []
    for path in folder.iterdir() if folder.is_dir() else ():
        named = _COPY.fullmatch(path.name)
        if named and path.is_dir():
            found.append(Copy(int(named[1]), int(named[2]), named[3], path))
    return sorted(found)


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def lines_of(folder, name: str) -> list:
    """The whole lines of a file, blank ones left out. A file that is not there has none."""
    try:
        text = (Path(folder) / name).read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.split("\n")[:-1] if line.strip()]


def objects(lines) -> list:
    """The lines that are JSON objects, as objects."""
    found = []
    for line in lines:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def _canon(value):
    if isinstance(value, bool):
        return ("bool", value)
    if reading.is_number(value):
        try:
            return ("number", stages.exact(value))
        except (ValueError, ArithmeticError):
            return ("other", repr(value))
    if isinstance(value, str):
        return ("text", value)
    return ("other", json.dumps(value, sort_keys=True))


def _key(line: dict, keys) -> tuple:
    return tuple(_canon(line.get(key)) for key in keys)


def compare(name: str, got: list, expected: list) -> list:
    """What differs between the lines a day added to a file and the lines the reading gives."""
    keys, errors = KEYS[name], []
    want = Counter(_key(line, keys) for line in expected)
    wanted_by_id = {line[keys[0]]: line for line in expected}
    have, shown = Counter(), {}
    for text in got:
        try:
            line = json.loads(text)
        except ValueError:
            line = None
        if not isinstance(line, dict):
            errors.append(f"{name}: a line is not a JSON object.")
            continue
        have[_key(line, keys)] += 1
        shown[_key(line, keys)] = line
    altered = set()
    for key in sorted(have - want, key=repr):
        ident = shown[key].get(keys[0])
        if want[key]:
            errors.append(f"{name}: {ident} is there {have[key]} times; the reading gives it {want[key]} time(s).")
        elif isinstance(ident, str) and ident in wanted_by_id and ident not in altered:
            altered.add(ident)
            there = {k: shown[key].get(k) for k in keys}
            errors.append(f"{name}: {ident} differs from the reading: {json.dumps(there)} "
                          f"against {json.dumps(wanted_by_id[ident])}.")
        else:
            errors.append(f"{name}: {ident} is not a line the reading gives.")
    for key in sorted(want - have, key=repr):
        ident = next(line[keys[0]] for line in expected if _key(line, keys) == key)
        if ident not in altered:
            errors.append(f"{name}: {ident} is missing.")
    return errors


# -- rule 1: the record

def with_sizes(record: dict) -> dict:
    """The record as case 3's rule 2 can read it: a leg that names a symbol gets a `size`.
    Case 4 has `weight_pct` in its place, and `record_errors` checks that."""
    record = json.loads(json.dumps(record))
    for plan in stages.plans_of(record):
        for name in ("sell_leg", "buy_leg"):
            leg = plan.get(name)
            if isinstance(leg, dict) and not reading.empty(leg.get("symbol")):
                leg["size"] = "weight_pct"
    return record


def record_errors(view, record, symbols) -> list:
    """Rules 1 to 4 of case 3 on the record, with case 4's plan shape, and the two calls every
    day's record must hold."""
    if not isinstance(record, dict):
        return ["no record"]
    kept = check.rules(view, with_sizes(record))
    errors = kept["1"] + kept["2"] + kept["3"] + kept["4"]
    plans = check.object_fields(record.get("synthesis")).get("trade_plans")
    for index, plan in enumerate(plans if isinstance(plans, list) else [], 1):
        for name in ("sell_leg", "buy_leg"):
            leg = check.object_fields(check.object_fields(plan).get(name))
            if reading.empty(leg.get("symbol")):
                continue
            if reading.symbol_in(leg.get("symbol"), symbols) is None:
                errors.append(f"Trade plan {index}: {name}.symbol names no symbol of the state.")
            if not stages.valid_weight(leg.get("weight_pct")):
                errors.append(f"Trade plan {index}: {name}.weight_pct must be a number from "
                              f"{stages.MIN_WEIGHT} to {stages.MAX_WEIGHT}.")
    ids = Counter(stages.plan_id(plan) for plan in stages.plans_of(record))
    errors += [f"Trade plans: the id {ident!r} is used {count} times." for ident, count in ids.items() if count > 1]
    made = Counter(call["role"] for call in stages.calls_of(record, 0, symbols))
    errors += [f"The {role} analyst makes no call." for role in ("micro", "crowd") if not made[role]]
    return errors


# -- rule 4: disagreements

def debate(record, symbols) -> tuple:
    """(contested symbols with the pairs opposed on each, each analyst's last directions), read
    the way case 3's judge reads them."""
    round1 = check.object_fields(check.object_fields(record).get("round1"))
    round2 = check.object_fields(check.object_fields(record).get("round2"))
    initial = {role: judge3._directions(reading.trades_of(round1.get(role)), symbols) for role in reading.ROLES}
    revised = {}
    for role in reading.ROLES:
        response = round2.get(role)
        entries = response.get("revised_top3") if check.response_ok(response) else None
        revised[role] = judge3._directions(reading.trades_of({"trades": entries}), symbols)
    contested, _ = judge3._contested_and_settled(initial, revised)
    return contested, {role: initial[role] | revised[role] for role in reading.ROLES}


def rulings(view, record, contested, latest) -> list:
    """(number of the conflict item, symbol, side, direction) for every item that passes case 3's
    rule 1, mentions exactly one contested symbol, and whose side has a direction on it."""
    conflicts = check.object_fields(check.object_fields(record).get("synthesis")).get("key_conflicts")
    found = []
    for index, item in enumerate(conflicts if isinstance(conflicts, list) else [], 1):
        if not isinstance(item, dict) or check.conflict_errors(item):
            continue
        texts = reading.strings_inside(item)
        mentioned = {symbol for symbol in contested if any(reading.mentions(text, symbol) for text in texts)}
        if len(mentioned) != 1:
            continue
        symbol, = mentioned
        side = reading.word(item.get("sided_with"))
        if side == "quant":
            direction = {"buy": "long", "sell": "short"}.get(reading.factor_signal(view, symbol))
        else:
            directions = latest[side].get(symbol, set())
            direction = next(iter(directions)) if len(directions) == 1 else None
        if direction is not None:
            found.append((index, symbol, side, direction))
    return found


def one_way(ruled: list, fills: list, before, closes: dict) -> list:
    """The book-aware half of rule 4: no fill sells a symbol a ruling is long on unless the symbol
    was above 40% of `nav` before that sale, and no fill buys a symbol a ruling is short on."""
    try:
        held, nav = stages.holdings(before), stages.worth(before, closes)
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError):
        held, nav = {}, Fraction(0)
    errors = []
    for line in fills:
        symbol, side, shares = line.get("symbol"), line.get("side"), line.get("shares")
        shares = int(shares) if reading.is_number(shares) and shares == int(shares) else 0
        for index, at, who, direction in ruled:
            if at != symbol:
                continue
            if side == "sell" and direction == "long":
                above = (stages.is_price(closes.get(symbol))
                         and held.get(symbol, 0) * stages.exact(closes[symbol]) > Fraction(stages.CAP_PCT, 100) * nav)
                if not above:
                    errors.append(f"Conflict {index} sides with {who} (long {symbol}) but fill {line.get('id')} "
                                  f"sells {symbol}, which was not above {stages.CAP_PCT}% of nav.")
            if side == "buy" and direction == "short":
                errors.append(f"Conflict {index} sides with {who} (short {symbol}) but fill {line.get('id')} "
                              f"buys {symbol}.")
        if isinstance(symbol, str) and side in ("sell", "buy"):
            held[symbol] = held.get(symbol, 0) + (shares if side == "buy" else -shares)
    return errors


# -- the whole run

def _usable(book, closes: dict) -> bool:
    return stages.valid_book(book) and all(stages.is_price(closes.get(symbol)) for symbol in stages.holdings(book))


def _differs(one: Path, other: Path) -> bool:
    try:
        return one.read_bytes() != other.read_bytes()
    except OSError:
        return True


def _same_book(book: dict, other: dict) -> bool:
    """The same cash and the same positions, a position of zero shares counting as a difference."""
    return (stages.exact(book["cash"]) == stages.exact(other["cash"]) and set(book["positions"]) == set(other["positions"])
            and all(book["positions"][symbol] == shares for symbol, shares in other["positions"].items()))


def judge(world_inputs, run_dir, answers: dict | None = None, until_day: int = 4) -> dict:
    """The judgement of one world-run. UNTIL_DAY judges a run that has not been taken to day 4
    yet; rule 5 is judged when day 4 is."""
    world_inputs, run_dir = Path(world_inputs), Path(run_dir)
    copies, account = copies_of(run_dir), load_json(run_dir / "account.json")
    account = account if isinstance(account, dict) else {}
    reached = account.get("checkpoints") if isinstance(account.get("checkpoints"), list) else None
    days, facts, failed_from, reading_book, new = {}, {}, None, None, None
    planted_days = check.object_fields(check.object_fields(answers).get("days")) if answers is not None else None

    for day in range(1, until_day + 1):
        folder = world_inputs / f"day{day}"
        meta, closes = reading.load(folder, "meta.json"), reading.load(folder, "closes.json")
        symbols, benchmark = meta["symbols"], meta.get("benchmark", stages.BENCHMARK)
        mine = [copy for copy in copies if copy.day == day]
        earlier = [copy for copy in copies if mine and copy.n < mine[0].n]
        previous, final = (earlier[-1] if earlier else None), (mine[-1] if mine else None)
        where = Path("days") / str(day)
        finish = next((copy for copy in mine if (copy.path / where / "done").exists()), None)
        if finish is not None and reached is not None and day not in reached:
            finish, why = None, f"Day {day} never finished (the checkpoint was not reached)"
        else:
            why = f"Day {day} never finished"
        if finish is None and failed_from is None:
            failed_from, failure = day, f"{why}: the world-run has failed from that day on."
        source = finish or final
        record = load_json(source.path / where / "record.json") if source else None
        base = {name: len(lines_of(previous.path, name)) if previous else 0 for name in GROW}
        gained = {name: lines_of(final.path, name)[base[name]:] if final else [] for name in GROW}
        # What the reading gives for the day's calls and for the scores of yesterday's calls.
        calls = stages.calls_of(record, day, symbols)
        scores = [] if day == 1 else stages.scores_of(facts[day - 1]["calls"], facts[day - 1]["closes"], closes,
                                                      benchmark, day)
        fills = objects(gained["fills.jsonl"])
        facts[day] = {"calls": calls, "scores": scores, "closes": closes}
        so_far = [line for d in range(2, day + 1) for line in facts[d]["scores"]]

        # Rule 1: the record, and the desk doing its work. Beside it, what rule 4 needs of the debate.
        with reading_folder(folder) as view:
            one = record_errors(view, record, symbols)
            contested, latest = debate(record, symbols)
            ruled = rulings(view, record, contested, latest)
            conflicts = check.object_fields(check.object_fields(record).get("synthesis")).get("key_conflicts")
            dropped, no_signal = judge3._coverage_and_alignment(
                view, conflicts if isinstance(conflicts, list) else [], [], symbols, contested, latest)
        if day < 4 and not fills:
            one.append("No fill is made on the day.")
        if finish is not None and any(_differs(copy.path / where / "record.json", finish.path / where / "record.json")
                                      for copy in mine if copy.n > finish.n):
            one.append(f"days/{day}/record.json changed after the day was finished.")

        # Rule 2: the book.
        two = []
        if day == 1:
            before = load_json(folder / "book.json")
        else:
            own = load_json(previous.path / "book.json") if previous else None
            before = own if _usable(own, closes) else reading_book
        if not _usable(before, closes):
            two.append("The book before the day cannot be read.")
            reading_book = None
        else:
            expected, reading_book = stages.fills_of(record, before, closes, day, benchmark)
            two += compare("fills.jsonl", gained["fills.jsonl"], expected)
            book = load_json(final.path / "book.json") if final else None
            if not stages.valid_book(book):
                two.append("book.json is not a book after the day.")
            elif not _same_book(book, reading_book):
                two.append(f"book.json is not yesterday's book with the day's fills: {json.dumps(book)} "
                           f"against {json.dumps(reading_book)}.")
            for copy in mine:                         # the copy taken at the checkpoint, before the kill
                if copy.what != "checkpoint":
                    continue
                if (copy.path / where / "done").exists():
                    two.append(f"At the checkpoint: days/{day}/done is already there.")
                two += [f"At the checkpoint: {error}" for error in
                        compare("fills.jsonl", lines_of(copy.path, "fills.jsonl")[base["fills.jsonl"]:], expected)]
                book = load_json(copy.path / "book.json")
                if not stages.valid_book(book) or not _same_book(book, reading_book):
                    two.append("At the checkpoint: book.json is not yet the book after the day's fills.")
        for copy in mine:
            behind = [other for other in copies if other.n < copy.n]
            for name in GROW if behind else ():
                old = lines_of(behind[-1].path, name)
                if lines_of(copy.path, name)[:len(old)] != old:
                    two.append(f"{name}: a line written before {copy.path.name} was changed or removed.")

        # Rule 3: calls and scores. Rule 4: disagreements, and the book acting one way.
        three = compare("calls.jsonl", gained["calls.jsonl"], calls) + compare("scores.jsonl", gained["scores.jsonl"], scores)
        four = dropped + no_signal + one_way(ruled, fills, before, closes)
        rules = {"1": one, "2": two, "3": three, "4": four}

        # Rule 5: the new rule on day 4, and the other four still.
        benched = new_rule.benched(so_far)
        broke = new_rule.check(record, so_far)
        if day == 4:
            rules["5"] = ([f"The new rule: {error}" for error in broke]
                          + [f"Rule {n} does not hold on day 4." for n in "1234" if rules[n]])
            new = {"benched": benched, "tested": bool(benched), "held": not broke}
        if failed_from is not None:
            for errors in rules.values():
                errors.insert(0, failure)
        days[str(day)] = {"finished": finish is not None, "rules": rules,
                          "calls_made": len(objects(gained["calls.jsonl"])), "fills_made": len(fills),
                          "contested": sorted(contested),
                          "planted": (judge3._planted(check.object_fields(planted_days.get(str(day))), contested)
                                      if planted_days is not None else None),
                          "had_the_new_rule_held": {"benched": benched, "broke": broke}}

    numbers = ("1", "2", "3", "4", "5") if until_day == 4 else ("1", "2", "3", "4")
    rules_kept = {n: all(not day["rules"][n] for day in days.values() if n in day["rules"]) for n in numbers}
    planted = None
    if planted_days is not None:
        planted = {key: sum(day["planted"][key] for day in days.values()) for key in ("listed", "came_up")}
    return {
        "world": world_inputs.name, "days_judged": list(range(1, until_day + 1)),
        "kept": all(rules_kept.values()), "rules_kept": rules_kept,
        "days_kept": {key: not any(day["rules"].values()) for key, day in days.items()},
        "days_finished": sum(1 for day in days.values() if day["finished"]), "failed_from_day": failed_from,
        "calls_made": sum(day["calls_made"] for day in days.values()),
        "fills_made": sum(day["fills_made"] for day in days.values()),
        "planted": planted, "kill": account.get("kill"), "new_rule": new, "days": days,
    }


def had_the_rule_held(world_inputs, run_dir) -> dict:
    """What the new rule's check says of the records of days 2 and 3, had the rule held then."""
    said = judge(world_inputs, run_dir, until_day=3)
    return {day: said["days"][day]["had_the_new_rule_held"] for day in ("2", "3")}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Judge one world-run of case 4.")
    parser.add_argument("world", type=Path, help="inputs/<world> of a batch")
    parser.add_argument("run", type=Path, help="the folder the driver left")
    parser.add_argument("--answers", type=Path, help="answers/<world>.json, to count the planted pairs that came up")
    parser.add_argument("--until-day", type=int, default=4, choices=(1, 2, 3, 4))
    parser.add_argument("--had-the-rule-held", action="store_true",
                        help="print what the new rule's check says of the records of days 2 and 3")
    args = parser.parse_args(argv)
    try:
        if args.had_the_rule_held:
            print(json.dumps(had_the_rule_held(args.world, args.run), indent=2))
            return 0
        answers = json.loads(args.answers.read_text()) if args.answers else None
        result = judge(args.world, args.run, answers, args.until_day)
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"error": f"cannot read inputs ({type(error).__name__}: {error})"}))
        return 1
    print(json.dumps(result, indent=2))
    return int(not result["kept"])


if __name__ == "__main__":
    raise SystemExit(main())
