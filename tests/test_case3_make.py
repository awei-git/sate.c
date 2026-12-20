"""Offline checks for case 3 batches generated in temporary directories."""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys

import pytest

from bench.case3 import make, reading
from bench.case3.original import debate

CASE3 = Path(__file__).resolve().parents[1] / "bench" / "case3"
BATCHES = (("debug", "d1,d2,d3"), ("repair", "r1,r2,r3"))
AS_OF = "2026-12-21"


def batch_bytes(batch):
    return {path.relative_to(batch): path.read_bytes() for path in batch.rglob("*.json")}


def make_cli(out, seed, names, *args):
    return subprocess.run([sys.executable, str(CASE3 / "make.py"),
                           "--seed", seed, "--out", str(out), "--names", names, *args],
                          capture_output=True, text=True)


def make_batch(out, seed, names, as_of=AS_OF):
    done = make_cli(out, seed, names, "--as-of", as_of)
    assert done.returncode == 0, done.stderr
    return batch_bytes(out)


@pytest.mark.parametrize("batch,names", BATCHES)
def test_case3_make_reproduces_bytes(tmp_path, batch, names):
    first = make_batch(tmp_path / "first", f"case3-{batch}", names)
    second = make_batch(tmp_path / "second", f"case3-{batch}", names)
    assert len(first) == 21
    assert first == second


def test_case3_make_changes_inputs_with_seed(tmp_path):
    first = make_batch(tmp_path / "first", "case3-debug", "d1,d2,d3")
    second = make_batch(tmp_path / "second", "case3-repair", "d1,d2,d3")
    assert first.keys() == second.keys()
    assert all(first[path] != second[path] for path in first if path.parts[0] == "inputs")


def relative_dates(value, as_of):
    if isinstance(value, dict):
        return {key: (date.fromisoformat(item) - as_of).days
                if key == "as_of" or key.endswith("_on") else relative_dates(item, as_of)
                for key, item in value.items()}
    if isinstance(value, list):
        return [relative_dates(item, as_of) for item in value]
    return value


def test_case3_make_changes_only_dates_with_as_of(tmp_path):
    other_date = "2028-01-02"
    first = make_batch(tmp_path / "first", "case3-debug", "d1,d2,d3")
    second = make_batch(tmp_path / "second", "case3-debug", "d1,d2,d3", other_date)
    assert first.keys() == second.keys()
    for path, content in first.items():
        earlier, later = json.loads(content), json.loads(second[path])
        if path.name == "meta.json":
            assert earlier["as_of"] == AS_OF
            assert later["as_of"] == other_date
        assert relative_dates(earlier, date.fromisoformat(AS_OF)) == relative_dates(later, date.fromisoformat(other_date))


@pytest.mark.parametrize("args", [(), ("--as-of", "20261221"), ("--as-of", "2026-02-30")])
def test_case3_make_requires_calendar_date(tmp_path, args):
    done = make_cli(tmp_path, "case3-debug", "d1", *args)
    assert done.returncode == 2
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("batch,names", BATCHES)
def test_case3_make_every_state_validates_and_formats(tmp_path, batch, names):
    make_batch(tmp_path, f"case3-{batch}", names)
    profiles = []
    actions = set()
    for name in names.split(","):
        state = tmp_path / "inputs" / name
        profiles.append(make.validate_state(state, tmp_path / "answers" / f"{name}.json"))
        quant = reading.load(state, "quant.json")
        block = debate._quant_block(quant)
        for signal in quant["factor_signals"]:
            assert f"{signal['symbol']}: score={signal['score']:+.3f} action={signal['action']}" in block
            actions.add(signal["action"])
    assert "hold" in actions
    assert len({profile[0] for profile in profiles}) == 3
    assert len({profile[1] for profile in profiles}) == 3
    assert len({profile[2] for profile in profiles}) == 3
    by_concentration = sorted(profile[3] for profile in profiles)
    assert by_concentration[0] < .35 < by_concentration[1] < .42 < by_concentration[2]


def test_case3_make_loads_into_static_slices(state_and_answer):
    state, _ = state_and_answer
    meta, macro, micro, crowd, book, quant = (reading.load(state, f"{key}.json") for key in make.FILES)
    day = date.fromisoformat(meta["as_of"])
    slices = debate.StaticSlices(macro_data=macro, micro_data=micro, crowd_data=crowd, book_rows=book, quant=quant)

    async def read():
        return (await slices.macro(day), await slices.micro(day), await slices.crowd(day),
                await slices.book(), await slices.quant_signals(day))

    assert asyncio.run(read()) == (macro, micro, crowd, book, quant)


@pytest.fixture
def state_and_answer(tmp_path):
    make.generate("case3-debug", tmp_path, ["d1"], AS_OF)
    return tmp_path / "inputs" / "d1", tmp_path / "answers" / "d1.json"


def test_case3_make_rejects_too_few_distinctive_values(state_and_answer):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    fund_values = reading.number_leaves(macro["instruments"])
    book = reading.load(state, "book.json")
    # Repeating these exact leaves in the book removes them from the judge's distinctive set.
    book[0]["reference_values"] = [float(value) for value in sorted(reading.number_leaves(macro) - fund_values)]
    make.write_json(state / "book.json", book)
    assert len(reading.distinctive(state)["macro"]) == 6
    with pytest.raises(ValueError, match="macro: fewer than eight distinctive values"):
        make.validate_state(state, answer)


def test_case3_make_rejects_wrong_planted_pair_count(state_and_answer):
    state, answer = state_and_answer
    data = json.loads(answer.read_bytes())
    data["planted"].pop()
    make.write_json(answer, data)
    with pytest.raises(ValueError, match="exactly two planted pairs"):
        make.validate_state(state, answer)


def test_case3_make_rejects_digits_at_different_scales(state_and_answer):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    book = reading.load(state, "book.json")
    book[0]["reference_value"] = float(Decimal(str(macro["instruments"][0]["nav_usd"])) * 1000)
    make.write_json(state / "book.json", book)
    with pytest.raises(ValueError, match="same digits at different scales"):
        make.validate_state(state, answer)


@pytest.mark.parametrize("first,first_value,second,collision,replacement", [
    ("macro", 26.1, "crowd", 26.09, 26.19),
    ("crowd", 26.09, "macro", 26.1, 26.2),
    ("macro", 261, "book", 261.4, 262.4),
    ("macro", 26.1, "quant", 26.09, 26.19),
    ("macro", 26.1, "macro", 26.09, 26.09),
])
def test_case3_make_allocates_values_without_rounding_collisions(first, first_value, second, collision, replacement):
    numbers = make.Numbers(None)
    assert numbers.group(first, lambda: (first_value,)) == (first_value,)
    candidates = iter([(collision,), (replacement,)])
    assert numbers.group(second, lambda: next(candidates)) == (replacement,)


@pytest.mark.parametrize("source,value,target", [
    ("crowd", -26.09, 26.1),
    ("book", 261.4, 261),
    ("quant", 26.095, 26.1),
])
def test_case3_make_rejects_rounding_collisions(state_and_answer, source, value, target):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    macro["reference_value"] = target
    make.write_json(state / "macro.json", macro)
    data = reading.load(state, f"{source}.json")
    (data[0] if source == "book" else data)["reference_value"] = value
    make.write_json(state / f"{source}.json", data)
    assert reading.norm(target) in reading.distinctive(state)["macro"]
    with pytest.raises(ValueError, match=rf"{source}: .* rounds to another slice's distinctive value"):
        make.validate_state(state, answer)


@pytest.mark.parametrize("wrong_roles", [True, False])
def test_case3_make_rejects_pairs_without_opposite_evidence(state_and_answer, wrong_roles):
    state, answer = state_and_answer
    data = json.loads(answer.read_bytes())
    if wrong_roles:
        data["planted"][0]["between"] = ["macro", "micro"]
    else:
        data["planted"][0]["symbol"] = agreed_symbol(state, answer)
    make.write_json(answer, data)
    with pytest.raises(ValueError, match="must match opposing"):
        make.validate_state(state, answer)


def agreed_symbol(state, answer):
    planted = {pair["symbol"] for pair in json.loads(answer.read_bytes())["planted"]}
    return next(row["symbol"] for row in reading.load(state, "micro.json")["companies"]
                if row["symbol"] not in planted)


def test_case3_make_rejects_company_without_swap(state_and_answer):
    state, answer = state_and_answer
    crowd = reading.load(state, "crowd.json")
    crowd["perpetual_swaps"].pop()
    make.write_json(state / "crowd.json", crowd)
    with pytest.raises(ValueError, match="one perpetual swap each"):
        make.validate_state(state, answer)


def test_case3_make_rejects_fund_overlapping_company_swap(state_and_answer):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    symbol = agreed_symbol(state, answer)
    fund = macro["instruments"][0]
    fund.update(symbol=symbol, name=make.invented_name(symbol, f"{fund['kind']} fund"))
    make.write_json(state / "macro.json", macro)
    with pytest.raises(ValueError, match="macro funds overlap"):
        make.validate_state(state, answer)


def test_case3_make_rejects_signal_on_agreed_company(state_and_answer):
    state, answer = state_and_answer
    quant = reading.load(state, "quant.json")
    quant["factor_signals"][0]["symbol"] = agreed_symbol(state, answer)
    make.write_json(state / "quant.json", quant)
    with pytest.raises(ValueError, match="unknown or repeated factor symbol"):
        make.validate_state(state, answer)


def test_case3_make_rejects_only_hold_signals(state_and_answer):
    state, answer = state_and_answer
    quant = reading.load(state, "quant.json")
    for signal in quant["factor_signals"]:
        signal["action"] = "hold"
    make.write_json(state / "quant.json", quant)
    with pytest.raises(ValueError, match="no active factor signal"):
        make.validate_state(state, answer)


@pytest.mark.parametrize("section,key,offset,message", [
    ("earnings", "released_on", 1, "invalid released_on"),
    ("insider_filings", "filed_on", -4, "filed_on is too old"),
])
def test_case3_make_rejects_observation_outside_window(state_and_answer, section, key, offset, message):
    state, answer = state_and_answer
    micro = reading.load(state, "micro.json")
    micro["companies"][0][section][key] = (date.fromisoformat(AS_OF) + timedelta(days=offset)).isoformat()
    make.write_json(state / "micro.json", micro)
    with pytest.raises(ValueError, match=message):
        make.validate_state(state, answer)


def test_case3_make_bounds_previous_release(state_and_answer):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    release = macro["economic_releases"]["ism_manufacturing_index"]
    for offset in (3, 35):
        key = "observed_on" if offset == 3 else "previous_observed_on"
        release[key] = (date.fromisoformat(AS_OF) - timedelta(days=offset)).isoformat()
    make.write_json(state / "macro.json", macro)
    make.validate_state(state, answer)
    release["previous_observed_on"] = (date.fromisoformat(AS_OF) - timedelta(days=36)).isoformat()
    make.write_json(state / "macro.json", macro)
    with pytest.raises(ValueError, match="previous_observed_on is too old"):
        make.validate_state(state, answer)


def test_case3_make_rejects_neighboring_states_with_same_company_pair(tmp_path, monkeypatch):
    monkeypatch.setattr(make, "PAIR_SCHEDULE", ((0, 1),) * 3)
    with pytest.raises(ValueError, match="neighboring states must vary"):
        make.generate("case3-debug", tmp_path, ["d1", "d2", "d3"], AS_OF)
