"""What the tests of case 4's judge and driver share: a world, and the records of a careful desk.

`records_for` writes `day1.json` to `day4.json` for the scripted system (`fake_system.py`), made
by `bench/case4/sample.py` from each day's data, and beside them the records made wrong on
purpose:

    day1.buy_short.json     the first plan buys a symbol a ruling is short on
    day1.sell_long.json     the first plan sells a symbol a ruling is long on
    day4.ignores.json       the day-4 record written as if nobody were benched

The day-4 record names `quant` beside an analyst who is benched by then, so it keeps the rule
added after day 3.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bench.case4 import new_rule, sample, stages  # noqa: E402

FAKE = [sys.executable, str(Path(__file__).resolve().parent / "fake_system.py")]


def load(path):
    return json.loads(Path(path).read_text())


def records_for(world: Path, folder: Path) -> list:
    """Write the records for WORLD into FOLDER. Gives who is benched on day 4."""
    folder.mkdir(parents=True, exist_ok=True)
    book = load(world / "day1" / "book.json")
    scores, before, benched = [], None, []
    for day in (1, 2, 3, 4):
        day_dir = world / f"day{day}"
        symbols, closes = load(day_dir / "meta.json")["symbols"], load(day_dir / "closes.json")
        if before is not None:
            scores += stages.scores_of(*before, closes, "BMKX", day)
        benched = new_rule.benched(scores) if day == 4 else []
        record = sample.record(day_dir, book["positions"], benched=benched)
        (folder / f"day{day}.json").write_text(json.dumps(record))
        if day == 1:
            (folder / "day1.buy_short.json").write_text(json.dumps(sample.record(day_dir, book["positions"], "buy_short_ruled")))
            (folder / "day1.sell_long.json").write_text(json.dumps(sample.record(day_dir, book["positions"], "sell_long_ruled")))
        if day == 4:
            (folder / "day4.ignores.json").write_text(json.dumps(sample.record(day_dir, book["positions"])))
        before = (stages.calls_of(record, day, symbols), closes)
        _, book = stages.fills_of(record, book, closes, day)
    return benched
