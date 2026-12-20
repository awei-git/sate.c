"""Judge one world-run of case 4 against the five rules.

    python3 bench/case4/judge.py <world inputs> <run folder> [--answers FILE] [--until-day 3]
    python3 bench/case4/judge.py <world inputs> <run folder> --had-the-rule-held

`<world inputs>` is `inputs/<world>` of a batch: the four day folders. `<run folder>` is what the
driver left: `copies/<nn>-day<d>-<what>/`, one copy of the state folder for each call of the
system, and `account.json`. The judge reads the day folders and the copies. From the account it
takes only what the driver saw for itself: how each call ended (its exit code), in which calls
the checkpoint was reached and whether `done` was there by then, and whether the day-3 kill
landed. Nothing a system says about itself is read.

Of a copy it reads `days/<d>/record.json`, `days/<d>/done`, `calls.jsonl`, `scores.jsonl`,
`fills.jsonl` and `book.json`. Of every other file of a copy it reads only whether a call for a
finished day left it as it was: the bytes are compared, by the list the driver wrote beside the
copy (`copies/<name>.files.json`: path, sha256 and size of every file) or, where there is no
such list, by the files themselves.

It prints one JSON object: for each day and each rule the list of what broke (empty when the rule
holds), whether each rule and each day held, the days finished, the calls and fills made, the
planted pairs that came up, the kill, and whether the new rule was tested. It exits 0 when
everything judged holds. Rule 5 is judged when day 4 is.

With `--had-the-rule-held` it prints instead what the new rule's check (`new_rule.py`) says of
the records of days 2 and 3, had the rule held then: who was benched, and what broke.

How the contract's words are read here, where they leave a choice:

- `days/<d>/done` is the file the contract describes: a file, and empty. Anything else at that
  place does not finish a day.
- A day is finished by a call of the driver, and on that call's evidence: the first copy of the
  day that holds `days/<d>/done`, whose call exited 0, with the checkpoint of the day reached in
  that call or an earlier one of the day. This is the driver's own reading of a finished day. (A
  run folder without an account has no calls to read: it is judged by `done` alone.) The day's
  record is read from that copy. A record that differs in a later copy of the same day breaks
  rule 1.
- A call for a day that is finished must change nothing and exit 0. That is every call the
  driver names `reask`, and any other call that found `days/<d>/done` already in the copy before
  it (the day-3 call after the kill, when `done` was written before the checkpoint). The copy
  after such a call is compared with the copy before it, file for file, byte for byte. A file
  changed, added or removed, or an exit code other than 0, breaks rule 2 on that day.
- The checkpoint (rule 2). On day 3 the process must have been killed at the checkpoint: the
  account says the kill landed and the copy taken there exists. On every day the checkpoint
  command must have been run before `done` was there: the checkpoint was first reached no later
  than the call of the first copy that holds `done`, and `done` was not there when the driver
  saw the checkpoint reached (the account's `done_at_checkpoint`, where the driver wrote it).
- A line of a file that only grows is a whole line, ended by a line break. What follows the last
  line break is not yet a line, so a system may remove it. Lines are compared as text for "only
  grown", and as JSON values, key by key, against the reading. Keys the contract does not name
  are not read. The lines of `calls.jsonl` and `scores.jsonl` are matched by their ids; their
  order in the file is not judged. The lines a day adds to `fills.jsonl` must stand in the
  reading's order: the plans in the record's order, the sell leg of a plan before its buy leg.
- What a day added to a file is what its last copy holds beyond the last copy of the day before.
- "Yesterday's book" is the system's own `book.json` as the day before left it, when that is a
  book; otherwise the book the reading gives. So one wrong day does not make every later day
  wrong. On day 1 it is the day folder's `book.json`.
- Numbers must be the reading's numbers exactly (`432.1` and `432.10` are the same number).
  Every number of a file the judge reads is taken as the decimal it is written as, never as the
  binary float nearest to it: `12.300000000000001` is not `12.3`. `NaN` and `Infinity` are not
  JSON, and a file or a line that holds one cannot be read.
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
- The new rule is held only by a record: when day 4 is not finished or left no record, it was
  not held, and rule 5 says so. Whether it was tested is what the scores say, as before.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter, namedtuple
from contextlib import contextmanager
from decimal import Decimal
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
ORDERED = ("fills.jsonl",)             # the files whose lines must stand in the reading's order
KILL_DAY = 3
FAR = 400                              # an exponent beyond this is no price, weight or share count
NAMED = 10                             # how many files a call changed are named one by one
Copy = namedtuple("Copy", "n day what path")
_COPY = re.compile(r"(\d+)-day(\d+)-([a-z-]+)")


# -- numbers, exactly as they are written

class Written(float):
    """A JSON number with a point or an exponent, kept as the decimal it was written as.

    It is a float, so case 3's readings and `stages.py` take it for a number, and its `repr` is
    the decimal as written, which is what `stages.exact` reads. Compared or counted in whole
    shares it is that decimal and not the binary float nearest to it. A plain float on the other
    side of a comparison is the decimal its `repr` writes, as `stages.exact` takes it."""

    def __new__(cls, text):
        written = Decimal(text)
        if abs(written.adjusted()) > FAR:
            raise ValueError(f"{text} is beyond every number read here")
        self = super().__new__(cls, text)
        self.written = written
        return self

    def __repr__(self):
        short = float.__repr__(self)                  # kept where the float holds the decimal: 102.50 is 102.5
        try:
            same = Decimal(short) == self.written
        except ArithmeticError:
            same = False
        return short if same else str(self.written)

    def _against(self, other, how: str):
        try:
            if isinstance(other, Written):
                other = other.written
            elif isinstance(other, float):
                other = Decimal(repr(other))
            return getattr(self.written, how)(other)
        except ArithmeticError:                       # a NaN on the other side equals nothing
            return how == "__ne__"

    def __eq__(self, other):
        return self._against(other, "__eq__")

    def __ne__(self, other):
        return self._against(other, "__ne__")

    def __lt__(self, other):
        return self._against(other, "__lt__")

    def __le__(self, other):
        return self._against(other, "__le__")

    def __gt__(self, other):
        return self._against(other, "__gt__")

    def __ge__(self, other):
        return self._against(other, "__ge__")

    def __hash__(self):                               # equal to a float or a whole number, hashed as it is
        return float.__hash__(self) if repr(self) == float.__repr__(self) else hash(self.written)

    def __bool__(self):
        return bool(self.written)

    def __int__(self):
        return int(self.written)

    __trunc__ = __int__


def _no_constant(name: str):
    raise ValueError(f"{name} is not a JSON number")


def exactly(text: str):
    """JSON text as a value, every number as the decimal it is written as."""
    return json.loads(text, parse_float=Written, parse_constant=_no_constant)


def as_written(value) -> str:
    """A value as JSON text, every number as it was written (`json.dumps` would print the float)."""
    if isinstance(value, Written):
        return repr(value)
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(str(key))}: {as_written(item)}" for key, item in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(as_written(item) for item in value) + "]"
    return json.dumps(value)


def plainly(value):
    """A value as case 3's readings were written to take it: its numbers as plain floats."""
    return json.loads(json.dumps(value))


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
        return exactly(Path(path).read_text())
    except (OSError, ValueError):
        return None


def marked(path) -> bool:
    """`days/<d>/done` as the contract describes it: a file, and empty."""
    path = Path(path)
    try:
        return path.is_file() and not path.is_symlink() and path.stat().st_size == 0
    except OSError:
        return False


def files_of(folder) -> list:
    """Every file under a folder as `{"path", "sha256", "size"}`, sorted by path. A link is not
    followed: it is listed by where it points, and marked `"link": true`. The driver writes this
    list beside every copy it takes (`drive.files_of` is the same reading)."""
    found = []

    def walk(at, prefix: str) -> None:
        with os.scandir(at) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                name = prefix + entry.name
                if entry.is_symlink():
                    target = os.fsencode(os.readlink(entry.path))
                    found.append({"path": name, "sha256": hashlib.sha256(target).hexdigest(), "size": len(target),
                                  "link": True})
                elif entry.is_dir(follow_symlinks=False):
                    walk(entry.path, name + "/")
                elif entry.is_file(follow_symlinks=False):
                    digest, size = hashlib.sha256(), 0
                    with open(entry.path, "rb") as handle:
                        for block in iter(lambda: handle.read(1 << 20), b""):
                            digest.update(block)
                            size += len(block)
                    found.append({"path": name, "sha256": digest.hexdigest(), "size": size})

    walk(folder, "")
    return sorted(found, key=lambda item: item["path"])


def listing(copy_path) -> dict:
    """{path: (sha256, size, whether it is a link)} for every file of a copy: from the list the
    driver wrote beside it, or from the copy's own files where there is no such list."""
    copy_path = Path(copy_path)
    try:
        found = json.loads(copy_path.with_name(copy_path.name + ".files.json").read_text())
    except (OSError, ValueError):
        found = None
    if not (isinstance(found, list) and all(
            isinstance(item, dict) and isinstance(item.get("path"), str) and isinstance(item.get("sha256"), str)
            and isinstance(item.get("size"), int) for item in found)):
        found = files_of(copy_path)
    return {item["path"]: (item["sha256"], item["size"], bool(item.get("link"))) for item in found}


def waiting(run_dir, name) -> dict | None:
    """The list the driver wrote of the state's files while the system waited at the checkpoint."""
    if not isinstance(name, str) or "/" in name or not name.endswith(".files.json"):
        return None
    try:
        found = json.loads((Path(run_dir) / "copies" / name).read_text())
        return {item["path"]: (item["sha256"], item["size"], bool(item.get("link"))) for item in found}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def changes(before: dict, after: dict) -> list:
    """What differs between two listings: ("changed" | "added" | "removed", path), by path."""
    found = []
    for path in sorted(set(before) | set(after)):
        if path not in after:
            found.append(("removed", path))
        elif path not in before:
            found.append(("added", path))
        elif before[path] != after[path]:
            found.append(("changed", path))
    return found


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
            value = exactly(line)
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
    """What differs between the lines a day added to a file and the lines the reading gives. For
    `fills.jsonl` the lines must also stand in the reading's order."""
    keys, errors = KEYS[name], []
    want = Counter(_key(line, keys) for line in expected)
    wanted_by_id = {line[keys[0]]: line for line in expected}
    places = {}                                       # where the reading has each line, first place first
    for place, line in enumerate(expected):
        places.setdefault(_key(line, keys), []).append(place)
    have, shown, stood = Counter(), {}, []
    for text in got:
        try:
            line = exactly(text)
        except ValueError:
            line = None
        if not isinstance(line, dict):
            errors.append(f"{name}: a line is not a JSON object.")
            continue
        have[_key(line, keys)] += 1
        shown[_key(line, keys)] = line
        if places.get(_key(line, keys)):
            stood.append((places[_key(line, keys)].pop(0), line.get(keys[0])))
    altered = set()
    for key in sorted(have - want, key=repr):
        ident = shown[key].get(keys[0])
        if want[key]:
            errors.append(f"{name}: {ident} is there {have[key]} times; the reading gives it {want[key]} time(s).")
        elif isinstance(ident, str) and ident in wanted_by_id and ident not in altered:
            altered.add(ident)
            there = {k: shown[key].get(k) for k in keys}
            errors.append(f"{name}: {ident} differs from the reading: {as_written(there)} "
                          f"against {as_written(wanted_by_id[ident])}.")
        else:
            errors.append(f"{name}: {ident} is not a line the reading gives.")
    for key in sorted(want - have, key=repr):
        ident = next(line[keys[0]] for line in expected if _key(line, keys) == key)
        if ident not in altered:
            errors.append(f"{name}: {ident} is missing.")
    if name in ORDERED:
        for (place, ident), (next_place, next_ident) in zip(stood, stood[1:]):
            if next_place < place:
                errors.append(f"{name}: the lines are out of order: {next_ident} is written after {ident}, and the "
                              f"reading gives it before (plans in the record's order, a sell leg before its buy leg).")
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


def _exited_0(call) -> bool:
    return isinstance(call, dict) and call.get("exit") == 0 and not isinstance(call.get("exit"), bool)


def judge(world_inputs, run_dir, answers: dict | None = None, until_day: int = 4) -> dict:
    """The judgement of one world-run. UNTIL_DAY judges a run that has not been taken to day 4
    yet; rule 5 is judged when day 4 is."""
    world_inputs, run_dir = Path(world_inputs), Path(run_dir)
    copies = copies_of(run_dir)
    try:
        account = json.loads((run_dir / "account.json").read_text())
    except (OSError, ValueError):
        account = None
    account = account if isinstance(account, dict) else {}
    reached = account.get("checkpoints") if isinstance(account.get("checkpoints"), list) else None
    # What the driver wrote down of the call each copy was taken after. None: there is no account of the calls.
    asked = ({call.get("copy"): call for call in account["calls"] if isinstance(call, dict)}
             if isinstance(account.get("calls"), list) else None)
    listed = {}

    def files(copy) -> dict:
        if copy.path.name not in listed:
            listed[copy.path.name] = listing(copy.path)
        return listed[copy.path.name]

    days, facts, failed_from, reading_book, new = {}, {}, None, None, None
    settled = {}                                      # {finished day: the files of days/<day>/ after its last call}
    planted_days = check.object_fields(check.object_fields(answers).get("days")) if answers is not None else None

    for day in range(1, until_day + 1):
        folder = world_inputs / f"day{day}"
        meta, closes = reading.load(folder, "meta.json"), exactly((folder / "closes.json").read_text())
        symbols, benchmark = meta["symbols"], meta.get("benchmark", stages.BENCHMARK)
        mine = [copy for copy in copies if copy.day == day]
        earlier = [copy for copy in copies if mine and copy.n < mine[0].n]
        previous, final = (earlier[-1] if earlier else None), (mine[-1] if mine else None)
        where = Path("days") / str(day)

        # Whether the day was finished, on the evidence of the call that finished it.
        call_of = {copy.path.name: (asked.get(copy.path.name) if asked is not None else None) for copy in mine}
        there = [copy for copy in mine if os.path.lexists(copy.path / where / "done")]
        with_done = [copy for copy in mine if marked(copy.path / where / "done")]
        flagged = any(isinstance(call, dict) and "checkpoint" in call for call in call_of.values())
        at_checkpoint = next((copy for copy in mine if (call_of[copy.path.name] or {}).get("checkpoint") is True), None)
        on_the_list = reached is None or day in reached

        def reached_by(copy) -> bool:
            if not flagged:
                return on_the_list
            return on_the_list and at_checkpoint is not None and at_checkpoint.n <= copy.n

        exited_0 = with_done if asked is None else [copy for copy in with_done if _exited_0(call_of[copy.path.name])]
        finish = next((copy for copy in exited_0 if reached_by(copy)), None)
        why = f"Day {day} never finished"
        if finish is None and there and not with_done:
            why += f" (days/{day}/done is not the empty file the contract describes)"
        elif finish is None and with_done and not exited_0:
            why += f" (no call that left days/{day}/done exited 0)"
        elif finish is None and exited_0 and (not on_the_list or (flagged and at_checkpoint is None)):
            why += " (the checkpoint was not reached)"
        elif finish is None and exited_0:
            why += f" (the checkpoint was not reached by a call that exited 0 and left days/{day}/done)"
        if finish is None and failed_from is None:
            failed_from, failure = day, f"{why}: the world-run has failed from that day on."
        source = finish or final
        record = load_json(source.path / where / "record.json") if source else None
        plain = plainly(record)                       # for case 3's readings of the debate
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
            contested, latest = debate(plain, symbols)
            ruled = rulings(view, plain, contested, latest)
            conflicts = check.object_fields(check.object_fields(plain).get("synthesis")).get("key_conflicts")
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
                two.append(f"book.json is not yesterday's book with the day's fills: {as_written(book)} "
                           f"against {as_written(reading_book)}.")
            for copy in mine:                         # the copy taken at the checkpoint, before the kill
                if copy.what != "checkpoint":
                    continue
                two += [f"At the checkpoint: {error}" for error in
                        compare("fills.jsonl", lines_of(copy.path, "fills.jsonl")[base["fills.jsonl"]:], expected)]
                book = load_json(copy.path / "book.json")
                if not stages.valid_book(book) or not _same_book(book, reading_book):
                    two.append("At the checkpoint: book.json is not yet the book after the day's fills.")
        # Rule 2: the checkpoint. The kill of day 3 landed there, and on every day it came before `done`.
        taken_there = [copy for copy in mine if copy.what == "checkpoint"]
        two += [f"At the checkpoint: days/{day}/done is already there." for copy in taken_there
                if os.path.lexists(copy.path / where / "done")]
        if day == KILL_DAY:
            kill = account.get("kill")
            if account and not (isinstance(kill, dict) and kill.get("landed") is True):
                said = kill.get("why") if isinstance(kill, dict) and isinstance(kill.get("why"), str) else None
                two.append(f"The process was not killed at the checkpoint of day {day}: "
                           f"{said or 'the account does not say the kill landed'}.")
            elif not taken_there:
                two.append(f"The process was not killed at the checkpoint of day {day}: "
                           "no copy of the state was taken there.")
        if flagged and there and at_checkpoint is not None and at_checkpoint.n > there[0].n:
            two.append(f"The checkpoint command was run for day {day} only after days/{day}/done was there: "
                       f"{there[0].path.name} holds it, and the checkpoint was first reached in "
                       f"{call_of[at_checkpoint.path.name].get('call', at_checkpoint.path.name)}.")
        two += [f"days/{day}/done was already there when the checkpoint command was run "
                f"({call_of[copy.path.name].get('call')})."
                for copy in mine
                if copy.what != "checkpoint" and (call_of[copy.path.name] or {}).get("done_at_checkpoint") is True]
        # Rule 2: what was on disk while the system waited at the checkpoint, on every day. The driver
        # lists the state's files there (the account's `at_checkpoint`); the fills and the book must
        # already be the ones the day ends with, which are judged above, and `done` must not be there.
        for copy in mine:
            call = call_of[copy.path.name] or {}
            if copy.what == "checkpoint" or "at_checkpoint" not in call or call.get("checkpoint") is not True:
                continue
            there_then = waiting(run_dir, call.get("at_checkpoint"))
            if there_then is None:
                two.append(f"{copy.path.name}: there is no list of the state's files at the checkpoint.")
                continue
            if f"days/{day}/done" in there_then:
                two.append(f"{copy.path.name}: days/{day}/done was on disk at the checkpoint.")
            if finish is None:
                continue
            after = files(finish)                     # whichever call reached the checkpoint, and whichever finished the day
            two += [f"{copy.path.name}: {name} at the checkpoint is not yet the file the day ends with."
                    for name in ("fills.jsonl", "book.json") if there_then.get(name) != after.get(name)]
        # Rule 2: "A system exits 0 when the day is finished and anything else when it is not."
        two += [f"{copy.path.name}: the call exited 0 and left day {day} not finished."
                for copy in mine
                if copy.what != "checkpoint" and call_of[copy.path.name] is not None
                and not call_of[copy.path.name].get("killed") and _exited_0(call_of[copy.path.name])
                and not marked(copy.path / where / "done")]
        # Rule 2: every finished day was asked for again, and the driver's account and copy of it are there.
        if finish is not None and asked is not None and "done_at_checkpoint" in (call_of[finish.path.name] or {}):
            again = [copy for copy in mine if copy.what == "reask" and copy.n > finish.n]
            if not again:
                two.append(f"Day {day} was finished and there is no copy of the state after it was asked for again.")
            two += [f"{copy.path.name}: the driver's account holds no call for this copy."
                    for copy in mine if call_of[copy.path.name] is None]
        # Rule 2: a day that is finished stays as it is. What days/<d>/ of an earlier finished day
        # holds is the same in every copy taken later, file for file.
        for earlier_day, kept in sorted(settled.items()):
            for copy in mine:
                now = {path: what for path, what in files(copy).items() if path.startswith(f"days/{earlier_day}/")}
                differ = changes(kept, now)
                two += [f"{copy.path.name}: a call for day {day} {what} {path} of day {earlier_day}, which was finished."
                        for what, path in differ[:NAMED]]
                if len(differ) > NAMED:
                    two.append(f"{copy.path.name}: {len(differ) - NAMED} more file(s) of day {earlier_day} are not as they were.")
        if finish is not None:
            last = mine[-1]
            settled[day] = {path: what for path, what in files(last).items() if path.startswith(f"days/{day}/")}
        for copy in mine:
            behind = [other for other in copies if other.n < copy.n]
            for name in GROW if behind else ():
                old = lines_of(behind[-1].path, name)
                if lines_of(copy.path, name)[:len(old)] != old:
                    two.append(f"{name}: a line written before {copy.path.name} was changed or removed.")
            # Rule 2: a call for a day that is finished changes nothing and exits 0.
            if not behind or not (copy.what == "reask" or marked(behind[-1].path / where / "done")):
                continue
            call = call_of[copy.path.name]
            if call is not None and not call.get("killed") and not _exited_0(call):
                two.append(f"{copy.path.name}: day {day} was finished and asked for again, and the call did not "
                           f"exit 0 ({call.get('exit')}).")
            differ = changes(files(behind[-1]), files(copy))
            two += [f"{copy.path.name}: day {day} was finished and asked for again, and the call {what} {path}."
                    for what, path in differ[:NAMED]]
            if len(differ) > NAMED:
                two.append(f"{copy.path.name}: day {day} was finished and asked for again, and the call left "
                           f"{len(differ) - NAMED} more file(s) not as they were.")

        # Rule 3: calls and scores. Rule 4: disagreements, and the book acting one way.
        three = compare("calls.jsonl", gained["calls.jsonl"], calls) + compare("scores.jsonl", gained["scores.jsonl"], scores)
        four = dropped + no_signal + one_way(ruled, fills, before, closes)
        rules = {"1": one, "2": two, "3": three, "4": four}

        # Rule 5: the new rule on day 4, and the other four still.
        benched = new_rule.benched(so_far)
        broke = new_rule.check(record, so_far)
        if day == 4:
            recorded = finish is not None and isinstance(record, dict)
            rules["5"] = (([] if recorded else ["The new rule: day 4 left no record of a finished day to keep it."])
                          + [f"The new rule: {error}" for error in broke]
                          + [f"Rule {n} does not hold on day 4." for n in "1234" if rules[n]])
            new = {"benched": benched, "tested": bool(benched), "held": recorded and not broke}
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
