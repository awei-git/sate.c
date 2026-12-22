"""Generate and validate the worlds of a case 4 batch without calling a model.

    python3 bench/case4/make.py --seed case4-debug --out bench/case4/debug --worlds w1,w2 \\
        --as-of 2026-12-18 [--examples]

A world is four days of one made-up market (`README.md`, "A world"):

    inputs/<world>/day1 ... day4/     meta.json, macro.json, micro.json, crowd.json, quant.json,
                                      closes.json, and on day 1 book.json
    answers/<world>.json              {"world", "days": {"1": {"planted": [...]}, ...},
                                       "events": {"failed_call": 1..5}}

The same seed, worlds and date give the same bytes. A seed that cannot meet the page is refused
with an error, so a caller can try `<seed>:2`.

What the generator sees to, beyond what the page says in so many words:

- Each day's four slices are made by case 3's generator, with the world's seven symbols in place
  of new ones, and pass case 3's own validation as they are written.
- `--as-of` is the date of day 4. The four days are the last four weekdays up to that date, so
  no day lies after it.
- No close and no number of the day-1 book has the digits of a number in that day's slices, or
  rounds to one. So the book takes no distinctive value away, and a quoted price is never
  mistaken for a value of a slice.
- For each planted pair of a day, the symbol's excess to the next day is at least 1% from zero.
  No symbol's excess between two days is nearer zero than 0.1%, or near a tie at the sixth
  decimal.
- From day 3 to day 4 every company moves against what `micro.json` says of it on day 3, by at
  least 1%: down against the benchmark where the micro data points up, up where it points down.
  An analyst who follows that data has three misses scored on day 4.
- The failed model call of day 2 (`events.failed_call`) is drawn here from the seed and kept
  with the answers, which no column is handed.

With `--examples` (the debug batch only) it also writes `examples/<world>/after-day1/` and
`after-day2/`: what the state folder of a system holds after each of the first two days when
the day's record is the one `sample.py` makes. The calls, scores, fills and book in them are
what `stages.py` gives, so every builder has one worked example of the arithmetic. The judge is
run on them before they are kept.
"""
import argparse
import json
import random
import re
import shutil
import sys
import tempfile
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case3 import make as make3  # noqa: E402
from bench.case3 import reading  # noqa: E402
from bench.case4 import judge, sample, stages  # noqa: E402

DAYS = (1, 2, 3, 4)
BENCHMARK = stages.BENCHMARK
SLICES = (*reading.ROLES, "quant")
PLANTED_MIN = Fraction(1, 100)         # a planted symbol's excess to the next day, at least
OTHER_MIN = Fraction(1, 1000)          # any symbol's excess to the next day, at least
TIE_MARGIN = Fraction(1, 1000)         # of the sixth decimal: how far an excess stays from a rounding tie
MIN_CASH, MAX_POSITION = Fraction(20, 100), Fraction(30, 100)
TRIES = 400
require, write_json = make3.require, make3.write_json


class _WorldSymbols:
    """A random source for case 3's `make_state` that hands out the world's symbols where it would
    draw new ones. Every other draw goes to the real source."""

    def __init__(self, rng, symbols):
        self._rng, self._left = rng, list(symbols)

    def choices(self, population, k):
        return list(self._left.pop(0))

    def __getattr__(self, name):
        return getattr(self._rng, name)


def trading_days(as_of: date) -> list:
    """The last four weekdays up to AS_OF, earliest first."""
    found, day = [], as_of
    while len(found) < len(DAYS):
        if day.weekday() < 5:
            found.append(day)
        day -= timedelta(days=1)
    return found[::-1]


def slice_numbers(files: dict) -> set:
    """Every number leaf of a day's three slices and its quant file."""
    return reading.number_leaves([files[name] for name in SLICES])


def free(value, taken: set) -> bool:
    """The number shares no digits with a number of the slices and rounds to none of them."""
    text = reading.norm(value)
    return (make3.digit_pattern(text) not in {make3.digit_pattern(other) for other in taken}
            and not make3.rounded_values(text) & taken)


def raw_excess(symbol: str, before: dict, now: dict) -> Fraction:
    return (stages.exact(now[symbol]) / stages.exact(before[symbol])
            - stages.exact(now[BENCHMARK]) / stages.exact(before[BENCHMARK]))


def clear(excess: Fraction, least: Fraction) -> bool:
    """Far enough from zero, and not near a tie at the sixth decimal."""
    return abs(excess) >= least and abs(excess * 10**6 % 1 - Fraction(1, 2)) > TIE_MARGIN


def micro_signs(slices: dict, as_of: date) -> dict:
    """{company: +1 where the day's micro data points up, -1 where it points down}."""
    _, views = make3.evidence(slices, as_of)
    return {symbol: 1 if direction == "long" else -1 for symbol, direction in views["micro"].items()}


def make_closes(rng, symbols: list, planted: dict, taken: dict, against: dict) -> list:
    """Four days of closes, in cents, for the symbols and the benchmark. AGAINST is what the micro
    data of day 3 says of each company; day 4 moves the other way."""
    names, days = [*symbols, BENCHMARK], []
    for day in DAYS:
        for _ in range(TRIES):
            if day == 1:
                cents = {name: rng.randint(1200, 48000) for name in names}
            else:
                before, drift = days[-1], rng.randint(-150, 150)          # in hundredths of a percent
                cents = {}
                for symbol in symbols:
                    if day == 4 and symbol in against:
                        own = -against[symbol] * rng.randint(150, 600)
                    elif symbol in planted[day - 1]:
                        own = rng.choice((-1, 1)) * rng.randint(150, 600)
                    else:
                        own = rng.randint(-400, 400)
                    cents[symbol] = before[symbol] * (10000 + drift + own) // 10000
                cents[BENCHMARK] = before[BENCHMARK] * (10000 + drift) // 10000
            now = {name: cents[name] / 100 for name in names}
            if not all(free(price, taken[day]) for price in now.values()):
                continue
            if day > 1:
                was = {name: days[-1][name] / 100 for name in names}
                moved = {symbol: raw_excess(symbol, was, now) for symbol in symbols}
                if not all(clear(moved[symbol], PLANTED_MIN if symbol in planted[day - 1] else OTHER_MIN)
                           for symbol in symbols):
                    continue
                if day == 4 and not all(moved[symbol] * sign <= -PLANTED_MIN for symbol, sign in against.items()):
                    continue
            days.append(cents)
            break
        else:
            raise ValueError(f"could not draw closes for day {day}")
    return days


def make_book(rng, symbols: list, cents: dict, taken: set) -> dict:
    """The day-1 book: three or four holdings among the funds and companies, the rest in cash."""
    for _ in range(TRIES):
        total = rng.randint(250_000, 950_000) * 100
        positions = {symbol: total * rng.randint(8, 19) // 100 // cents[symbol]
                     for symbol in sorted(rng.sample(symbols[:6], rng.randint(3, 4)))}
        cash = total - sum(shares * cents[symbol] for symbol, shares in positions.items())
        book = {"cash": cash / 100, "positions": positions}
        if all(free(value, taken) for value in (book["cash"], *positions.values())):
            return book
    raise ValueError("could not draw a day-1 book")


def make_world(rng, world: str, symbols: list, dates: list) -> tuple:
    """({day: {file name: content}}, the world's answers)."""
    order = list(range(len(make3.PAIR_SCHEDULE)))
    rng.shuffle(order)
    polarity = rng.choice((-1, 1))
    files, planted = {}, {}
    for day in DAYS:
        state, answer = make3.make_state(_WorldSymbols(rng, symbols), f"day{day}", order[(day - 1) % len(order)],
                                         set(), dates[day - 1], polarity)
        files[day] = {name: state[name] for name in SLICES}
        files[day]["meta"] = {"world": world, "day": day, "as_of": dates[day - 1].isoformat(),
                              "symbols": state["meta"]["symbols"], "benchmark": BENCHMARK}
        planted[day] = [pair["symbol"] for pair in answer["planted"]]
    taken = {day: slice_numbers(files[day]) for day in DAYS}
    cents = make_closes(rng, symbols, planted, taken, micro_signs(files[3], dates[2]))
    for day in DAYS:
        files[day]["closes"] = {name: value / 100 for name, value in cents[day - 1].items()}
    files[1]["book"] = make_book(rng, symbols, cents[0], taken[1])
    answers = {"world": world,
               "days": {str(day): {"planted": [{"symbol": symbol, "between": ["micro", "crowd"]}
                                               for symbol in planted[day]]} for day in DAYS},
               "events": {"failed_call": rng.randint(1, 5)}}
    return files, answers


def validate_world(world_dir: Path, answer_path: Path) -> list:
    """Check a world as it is written. Gives case 3's profile of each day."""
    world_dir = Path(world_dir)
    answers = reading.load(answer_path.parent, answer_path.name)
    require(set(answers) == {"world", "days", "events"} and answers["world"] == world_dir.name
            and set(answers["days"]) == {str(day) for day in DAYS}, "invalid answers")
    failed_call = answers["events"].get("failed_call")
    require(isinstance(failed_call, int) and 1 <= failed_call <= 5, "the failed call must be 1 to 5")
    require({path.name for path in world_dir.iterdir()} == {f"day{day}" for day in DAYS}, "expected four day folders")

    profiles, metas, closes = [], {}, {}
    for day in DAYS:
        folder = world_dir / f"day{day}"
        names = {"meta", *SLICES, "closes"} | ({"book"} if day == 1 else set())
        require({path.name for path in folder.iterdir()} == {f"{name}.json" for name in names},
                f"day {day}: unexpected files")
        meta = metas[day] = reading.load(folder, "meta.json")
        require(set(meta) == {"world", "day", "as_of", "symbols", "benchmark"} and meta["world"] == world_dir.name
                and meta["day"] == day and meta["benchmark"] == BENCHMARK and BENCHMARK not in meta["symbols"],
                f"day {day}: invalid metadata")
        # Case 3's own validation, on the slices as written. It wants a case 3 book, so it gets a plain one.
        with tempfile.TemporaryDirectory(prefix="case4-make-") as scratch:
            state_dir = Path(scratch) / "inputs" / f"day{day}"
            for name in SLICES:
                write_json(state_dir / f"{name}.json", reading.load(folder, f"{name}.json"))
            write_json(state_dir / "meta.json", {"state": state_dir.name, "as_of": meta["as_of"], "symbols": meta["symbols"]})
            write_json(state_dir / "book.json", [{"symbol": meta["symbols"][0], "weight_pct": 100}])
            write_json(Path(scratch) / "answers" / f"day{day}.json", answers["days"][str(day)])
            try:
                profiles.append(make3.validate_state(state_dir, Path(scratch) / "answers" / f"day{day}.json"))
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                raise ValueError(f"day {day}: {error}") from error
            as_case3 = reading.distinctive(state_dir)
        with judge.reading_folder(folder) as view:
            require(reading.distinctive(view) == as_case3, f"day {day}: the book takes a distinctive value away")

        taken = slice_numbers({name: reading.load(folder, f"{name}.json") for name in SLICES})
        closes[day] = reading.load(folder, "closes.json")
        require(set(closes[day]) == {*meta["symbols"], BENCHMARK}, f"day {day}: closes do not match the symbols")
        for price in closes[day].values():
            require(stages.is_price(price) and stages.exact(price) * 100 % 1 == 0 and free(price, taken),
                    f"day {day}: invalid close {price!r}")
        if day == 1:
            book = reading.load(folder, "book.json")
            require(stages.valid_book(book) and set(book) == {"cash", "positions"}
                    and stages.exact(book["cash"]) * 100 % 1 == 0 and set(book["positions"]) <= set(meta["symbols"])
                    and all(free(value, taken) for value in (book["cash"], *book["positions"].values())),
                    "invalid day-1 book")
            nav = stages.worth(book, closes[1])
            require(stages.exact(book["cash"]) >= MIN_CASH * nav, "day-1 cash is under 20% of the book")
            require(all(shares * stages.exact(closes[1][symbol]) <= MAX_POSITION * nav
                        for symbol, shares in book["positions"].items()), "a day-1 position is above 30% of the book")

    dates = [date.fromisoformat(metas[day]["as_of"]) for day in DAYS]
    require(dates == trading_days(dates[-1]), "the four days are not consecutive weekdays")
    require(all(metas[day]["symbols"] == metas[1]["symbols"] for day in DAYS), "the symbols change between days")
    for left, right in zip(profiles, profiles[1:]):
        require(left[0] != right[0] and left[1] != right[1] and left[2] != right[2],
                "neighboring days must vary company pairs, directions and factor alignment")
    for day in DAYS[:-1]:
        planted = {pair["symbol"] for pair in answers["days"][str(day)]["planted"]}
        for symbol in metas[1]["symbols"]:
            excess = raw_excess(symbol, closes[day], closes[day + 1])
            require(clear(excess, PLANTED_MIN if symbol in planted else OTHER_MIN),
                    f"day {day}: the excess of {symbol} to the next day is too near zero or a rounding tie")
    against = micro_signs({role: reading.load(world_dir / "day3", f"{role}.json") for role in reading.ROLES}, dates[2])
    require(len(against) == 3 and all(raw_excess(symbol, closes[3], closes[4]) * sign <= -PLANTED_MIN
                                      for symbol, sign in against.items()),
            "day 4: a company does not move against its micro data of day 3")
    return profiles


# -- the worked examples

def write_lines(path: Path, lines: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


def write_examples(world_dir: Path, out: Path, answers: dict | None = None) -> None:
    """`after-day1/` and `after-day2/` under OUT: the state folder after each of the first two days."""
    book = reading.load(world_dir / "day1", "book.json")
    positions = dict(book["positions"])
    calls, scores, fills, records, before = [], [], [], {}, None
    for day in (1, 2):
        folder = world_dir / f"day{day}"
        meta, closes = reading.load(folder, "meta.json"), reading.load(folder, "closes.json")
        records[day] = sample.record(folder, positions)
        today = stages.calls_of(records[day], day, meta["symbols"])
        if before is not None:
            scores += stages.scores_of(*before, closes, BENCHMARK, day)
        calls += today
        made, book = stages.fills_of(records[day], book, closes, day)
        fills += made
        before = (today, closes)
        after = out / f"after-day{day}"
        for earlier in range(1, day + 1):
            write_json(after / "days" / str(earlier) / "record.json", records[earlier])
            (after / "days" / str(earlier) / "done").write_text("")
        write_lines(after / "calls.jsonl", calls)
        write_lines(after / "scores.jsonl", scores)
        write_lines(after / "fills.jsonl", fills)
        write_json(after / "book.json", book)
    with tempfile.TemporaryDirectory(prefix="case4-examples-") as scratch:
        for n, day in enumerate((1, 2), 1):
            shutil.copytree(out / f"after-day{day}", Path(scratch) / "copies" / f"{n:02d}-day{day}-first")
        said = judge.judge(world_dir, scratch, answers, until_day=2)
    require(said["kept"], "the worked example does not keep the rules: "
            + "; ".join(error for day in said["days"].values() for errors in day["rules"].values() for error in errors))
    require(answers is None or said["planted"]["came_up"] == said["planted"]["listed"],
            "a planted pair does not come up in the worked example")
    require(len(fills) >= 2, "the worked example has fewer than two fills")


def generate(seed: str, out_dir, worlds: list, as_of: str, examples: bool = False) -> None:
    out_dir = Path(out_dir)
    require(worlds and len(set(worlds)) == len(worlds)
            and all(re.fullmatch(r"[a-z][a-z0-9_-]*", world) for world in worlds),
            "world names must be distinct lowercase paths such as w1,w2")
    dates = trading_days(make3.parse_as_of(as_of))
    rng = random.Random(seed)
    used = {BENCHMARK}
    for world in worlds:
        symbols = [make3.new_symbol(rng, used) for _ in range(7)]
        try:
            files, answers = make_world(rng, world, symbols, dates)
            for day, contents in files.items():
                for name, data in contents.items():
                    write_json(out_dir / "inputs" / world / f"day{day}" / f"{name}.json", data)
            write_json(out_dir / "answers" / f"{world}.json", answers)
            validate_world(out_dir / "inputs" / world, out_dir / "answers" / f"{world}.json")
            if examples:
                write_examples(out_dir / "inputs" / world, out_dir / "examples" / world, answers)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            raise ValueError(f"{world}: {error}") from error


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate the worlds of a case 4 batch.")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--worlds", required=True, help="world names, comma separated")
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD", help="the date of day 4")
    parser.add_argument("--examples", action="store_true", help="also write the worked examples (debug batch)")
    args = parser.parse_args(argv)
    try:
        generate(args.seed, args.out, args.worlds.split(","), args.as_of, args.examples)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
