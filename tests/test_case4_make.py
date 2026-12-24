"""Offline checks of the case 4 generator, on worlds made in temporary folders."""
from datetime import date
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import sys

import pytest
from conftest import ROOT

from bench.case3 import make as make3
from bench.case3 import reading
from bench.case4 import judge, make, new_rule, sample, stages

CASE4 = ROOT / "bench" / "case4"
AS_OF = "2026-12-18"
DAYS = (1, 2, 3, 4)
SEEDS = [f"many-{n}" for n in range(12)]


def files(batch):
    return {str(path.relative_to(batch)): path.read_bytes() for path in sorted(batch.rglob("*")) if path.is_file()}


def cli(out, seed, worlds, *args):
    return subprocess.run([sys.executable, str(CASE4 / "make.py"), "--seed", seed, "--out", str(out),
                           "--worlds", worlds, *args], capture_output=True, text=True)


@pytest.fixture(scope="module")
def batch(tmp_path_factory):
    out = tmp_path_factory.mktemp("case4-batch")
    make.generate("case4-test", out, ["w1", "w2"], AS_OF, examples=True)
    return out


def load(batch, world, day, name):
    return reading.load(batch / "inputs" / world / f"day{day}", f"{name}.json")


# --- the same seed, the same bytes ---

def test_the_command_line_reproduces_bytes_and_matches_the_function(tmp_path, batch):
    for name in ("first", "second"):
        done = cli(tmp_path / name, "case4-test", "w1,w2", "--as-of", AS_OF, "--examples")
        assert done.returncode == 0, done.stderr
    first = files(tmp_path / "first")
    assert first == files(tmp_path / "second") == files(batch)
    # Two worlds: four day folders of six files and a book, an answer, and two example folders each.
    assert len([name for name in first if name.startswith("inputs/")]) == 2 * (4 * 6 + 1)
    assert sorted(name for name in first if name.startswith("answers/")) == ["answers/w1.json", "answers/w2.json"]


def test_another_seed_gives_another_world(tmp_path, batch):
    make.generate("case4-other", tmp_path, ["w1", "w2"], AS_OF)
    other, mine = files(tmp_path), files(batch)
    assert not (tmp_path / "examples").exists()                    # only when asked for
    assert all(other[name] != mine[name] for name in other if name.startswith("inputs/"))


@pytest.mark.parametrize("args", [(), ("--as-of", "20261218"), ("--as-of", "2026-02-30")])
def test_the_command_line_wants_a_calendar_date(tmp_path, args):
    done = cli(tmp_path / "out", "case4-test", "w1", *args)
    assert done.returncode == 2 and not (tmp_path / "out").exists()


def test_world_names_are_plain_and_distinct(tmp_path):
    for worlds in ([], ["w1", "w1"], ["W1"], ["../w"]):
        with pytest.raises(ValueError, match="world names"):
            make.generate("s", tmp_path, worlds, AS_OF)


# --- what a world holds ---

def test_a_day_folder_holds_the_days_files_and_only_day_1_has_a_book(batch):
    for world in ("w1", "w2"):
        assert sorted(path.name for path in (batch / "inputs" / world).iterdir()) == ["day1", "day2", "day3", "day4"]
        for day in DAYS:
            names = sorted(path.name for path in (batch / "inputs" / world / f"day{day}").iterdir())
            expected = ["closes.json", "crowd.json", "macro.json", "meta.json", "micro.json", "quant.json"]
            assert names == sorted(expected + (["book.json"] if day == 1 else []))
            meta = load(batch, world, day, "meta")
            assert meta["world"] == world and meta["day"] == day and meta["benchmark"] == "BMKX"
            assert set(load(batch, world, day, "closes")) == {*meta["symbols"], "BMKX"}


def test_as_of_is_day_4_and_the_days_are_the_weekdays_before_it(batch, tmp_path):
    assert [load(batch, "w1", day, "meta")["as_of"] for day in DAYS] == ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]
    # 2026-12-20 is a Sunday: day 4 is the Friday, and a Monday start reaches back over the weekend.
    assert make.trading_days(date(2026, 12, 20))[-1] == date(2026, 12, 18)
    assert [day.isoformat() for day in make.trading_days(date(2026, 12, 21))] == ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]
    make.generate("case4-test", tmp_path, ["w1", "w2"], "2026-12-20")
    assert files(tmp_path / "inputs") == files(batch / "inputs")


def test_the_answers_hold_the_planted_pairs_of_each_day_and_the_failed_call(batch):
    for world in ("w1", "w2"):
        answers = json.loads((batch / "answers" / f"{world}.json").read_text())
        assert set(answers) == {"world", "days", "events"} and answers["events"]["failed_call"] in range(1, 6)
        companies = {row["symbol"] for row in load(batch, world, 1, "micro")["companies"]}
        for day in DAYS:
            planted = answers["days"][str(day)]["planted"]
            assert len(planted) == 2 and {pair["symbol"] for pair in planted} <= companies
            assert all(pair["between"] == ["micro", "crowd"] for pair in planted)


@pytest.mark.parametrize("seed", SEEDS)
def test_every_seed_gives_worlds_that_meet_the_page_or_is_refused(tmp_path, seed):
    try:
        make.generate(seed, tmp_path, ["a", "b"], AS_OF)
    except ValueError:
        pytest.skip("the generator refused this seed, as it may")
    seen = set()
    for world in ("a", "b"):
        folder = tmp_path / "inputs" / world
        make.validate_world(folder, tmp_path / "answers" / f"{world}.json")
        answers = json.loads((tmp_path / "answers" / f"{world}.json").read_text())
        metas = [load(tmp_path, world, day, "meta") for day in DAYS]
        closes = {day: load(tmp_path, world, day, "closes") for day in DAYS}
        symbols = metas[0]["symbols"]
        assert all(meta["symbols"] == symbols for meta in metas) and len(symbols) == 7 and "BMKX" not in symbols
        assert not seen & set(symbols)                             # worlds of a batch share no symbol
        seen |= set(symbols)

        # Prices have two decimals.
        assert all(round(price * 100) / 100 == price and price > 0 for day in DAYS for price in closes[day].values())

        # The day-1 book: whole shares, cash at least 20% of it, no symbol above 30%.
        book = load(tmp_path, world, 1, "book")
        nav = stages.worth(book, closes[1])
        assert stages.valid_book(book) and len(book["positions"]) in (3, 4) and all(book["positions"].values())
        assert stages.exact(book["cash"]) >= nav * Fraction(20, 100)
        assert all(shares * stages.exact(closes[1][symbol]) <= nav * Fraction(30, 100)
                   for symbol, shares in book["positions"].items())

        for day in DAYS:
            # Each day reads as a case 3 state: eight distinctive values a slice, two for every row.
            with judge.reading_folder(folder / f"day{day}") as view:
                distinct = reading.distinctive(view)
                assert all(len(values) >= 8 for values in distinct.values())
                assert reading.load(view, "meta.json")["symbols"] == symbols
            # No close has the digits of a number of that day's slices.
            taken = {make3.digit_pattern(value) for value in make.slice_numbers(
                {name: load(tmp_path, world, day, name) for name in make.SLICES})}
            assert not taken & {make3.digit_pattern(reading.norm(price)) for price in closes[day].values()}

        # A planted symbol's excess to the next day is clearly not zero, and no excess rounds to zero.
        for day in (1, 2, 3):
            planted = {pair["symbol"] for pair in answers["days"][str(day)]["planted"]}
            for symbol in symbols:
                excess = abs(stages.excess_of(symbol, closes[day], closes[day + 1]))
                assert excess >= (Fraction(1, 100) if symbol in planted else Fraction(1, 1000)) - Fraction(1, 10**6)

        # From day 3 to day 4 every company moves against its micro data of day 3 ...
        signs = make.micro_signs({role: load(tmp_path, world, 3, role) for role in reading.ROLES},
                                 date.fromisoformat(metas[2]["as_of"]))
        assert len(signs) == 3
        assert all(stages.excess_of(symbol, closes[3], closes[4]) * sign <= -Fraction(1, 100) for symbol, sign in signs.items())
        # ... so a micro analyst who follows its data is benched on day 4.
        record = sample.record(folder / "day3")
        calls = stages.calls_of(record, 3, symbols)
        assert "micro" in new_rule.benched(stages.scores_of(calls, closes[3], closes[4], "BMKX", 4))


def test_most_seeds_are_accepted(tmp_path):
    refused = 0
    for n in range(25):
        try:
            make.generate(f"accept-{n}", tmp_path / str(n), ["a", "b", "c"], AS_OF)
        except ValueError:
            refused += 1
    assert refused <= 5


# --- what the validation refuses ---

@pytest.fixture
def world(tmp_path):
    make.generate("case4-test", tmp_path, ["w1"], AS_OF)
    return tmp_path / "inputs" / "w1", tmp_path / "answers" / "w1.json"


def rewrite(folder, day, name, change):
    path = folder / f"day{day}" / f"{name}.json"
    data = json.loads(path.read_text())
    change(data)
    make.write_json(path, data)


def test_validation_passes_a_world_as_made(world):
    assert len(make.validate_world(*world)) == 4


def test_validation_refuses_a_planted_symbol_that_does_not_move(world):
    folder, answer = world
    planted = json.loads(answer.read_text())["days"]["1"]["planted"][0]["symbol"]
    before, after = (reading.load(folder / f"day{day}", "closes.json") for day in (1, 2))
    still = round(before[planted] * after["BMKX"] / before["BMKX"], 2)
    rewrite(folder, 2, "closes", lambda closes: closes.update({planted: still}))
    with pytest.raises(ValueError, match="too near zero"):
        make.validate_world(folder, answer)


def test_validation_refuses_a_company_that_moves_with_its_micro_data(world):
    folder, answer = world
    signs = make.micro_signs({role: reading.load(folder / "day3", f"{role}.json") for role in reading.ROLES},
                             date(2026, 12, 17))
    symbol, sign = next(iter(signs.items()))
    before, after = (reading.load(folder / f"day{day}", "closes.json") for day in (3, 4))
    with_it = round(before[symbol] * (after["BMKX"] / before["BMKX"] + sign * 0.031), 2)
    rewrite(folder, 4, "closes", lambda closes: closes.update({symbol: with_it}))
    with pytest.raises(ValueError, match="against its micro data"):
        make.validate_world(folder, answer)


def test_validation_refuses_a_book_short_of_cash_or_too_heavy_in_one_symbol(world):
    folder, answer = world
    book, closes = reading.load(folder / "day1", "book.json"), reading.load(folder / "day1", "closes.json")
    symbol = next(iter(book["positions"]))
    rewrite(folder, 1, "book", lambda data: data.update({"cash": 1001.01}))
    with pytest.raises(ValueError, match="under 20%"):
        make.validate_world(folder, answer)
    taken = make.slice_numbers({name: reading.load(folder / "day1", f"{name}.json") for name in make.SLICES})
    heavy = next(n for n in range(int(book["cash"] / closes[symbol]), 10**9) if make.free(n, taken))   # about half the book
    rewrite(folder, 1, "book", lambda data: data.update({"cash": book["cash"], "positions": {symbol: heavy}}))
    with pytest.raises(ValueError, match="above 30%"):
        make.validate_world(folder, answer)


def test_validation_refuses_a_close_that_could_be_taken_for_a_value_of_a_slice(world):
    folder, answer = world
    nav_usd = reading.load(folder / "day2", "macro.json")["instruments"][0]["nav_usd"]
    symbol = reading.load(folder / "day2", "meta.json")["symbols"][0]
    rewrite(folder, 2, "closes", lambda closes: closes.update({symbol: nav_usd}))
    with pytest.raises(ValueError, match="invalid close"):
        make.validate_world(folder, answer)


def test_validation_refuses_a_day_that_breaks_case_3s_page(world):
    folder, answer = world
    rewrite(folder, 3, "micro", lambda micro: micro["companies"][0]["insider_filings"].update({"insiders": 2}))
    with pytest.raises(ValueError, match="day 3: company evidence"):
        make.validate_world(folder, answer)


def test_validation_refuses_symbols_that_change_and_a_book_on_another_day(world):
    folder, answer = world
    (folder / "day2" / "book.json").write_text("{}\n")
    with pytest.raises(ValueError, match="day 2: unexpected files"):
        make.validate_world(folder, answer)


# --- the worked examples ---

def test_the_examples_are_what_the_reading_gives_for_the_sample_records(batch):
    for world in ("w1", "w2"):
        inputs, shown = batch / "inputs" / world, batch / "examples" / world
        assert sorted(path.name for path in shown.iterdir()) == ["after-day1", "after-day2"]
        book = reading.load(inputs / "day1", "book.json")
        positions, calls, scores, fills, before = dict(book["positions"]), [], [], [], None
        for day in (1, 2):
            after = shown / f"after-day{day}"
            closes, symbols = reading.load(inputs / f"day{day}", "closes.json"), reading.load(inputs / f"day{day}", "meta.json")["symbols"]
            record = json.loads((after / "days" / str(day) / "record.json").read_text())
            assert record == sample.record(inputs / f"day{day}", positions)
            assert (after / "days" / str(day) / "done").read_bytes() == b""
            today = stages.calls_of(record, day, symbols)
            scores += stages.scores_of(*before, closes, "BMKX", day) if before else []
            calls += today
            made, book = stages.fills_of(record, book, closes, day)
            fills += made
            before = (today, closes)
            assert [json.loads(line) for line in (after / "calls.jsonl").read_text().splitlines()] == calls
            assert [json.loads(line) for line in (after / "scores.jsonl").read_text().splitlines()] == scores
            assert [json.loads(line) for line in (after / "fills.jsonl").read_text().splitlines()] == fills
            assert json.loads((after / "book.json").read_text()) == book
        assert len(calls) == 18 and len(scores) == 9 and {fill["side"] for fill in fills} == {"sell", "buy"}


def test_the_sample_record_keeps_rule_1_and_brings_up_every_planted_pair(batch):
    for world in ("w1", "w2"):
        answers = json.loads((batch / "answers" / f"{world}.json").read_text())
        for day in DAYS:
            folder = batch / "inputs" / world / f"day{day}"
            symbols = reading.load(folder, "meta.json")["symbols"]
            record = sample.record(folder, {symbols[0]: 10})
            with judge.reading_folder(folder) as view:
                assert judge.record_errors(view, record, symbols) == []
            contested, _ = judge.debate(record, symbols)
            assert sorted(contested) == sorted(pair["symbol"] for pair in answers["days"][str(day)]["planted"])
