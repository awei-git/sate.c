"""Offline checks for the case 3 generator and the checked-in batches."""
import asyncio
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from bench.case3 import make, reading
from bench.case3.original import debate

CASE3 = Path(__file__).resolve().parents[1] / "bench" / "case3"
BATCHES = (("debug", "d1,d2,d3"), ("repair", "r1,r2,r3"))


def batch_bytes(batch):
    return {path.relative_to(batch): path.read_bytes() for path in batch.rglob("*.json")}


def make_batch(out, seed, names):
    done = subprocess.run([sys.executable, str(CASE3 / "make.py"),
                           "--seed", seed, "--out", str(out), "--names", names],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return batch_bytes(out)


@pytest.mark.parametrize("batch,names", BATCHES)
def test_case3_make_reproduces_checked_in_bytes(tmp_path, batch, names):
    first = make_batch(tmp_path / "first", f"case3-{batch}", names)
    second = make_batch(tmp_path / "second", f"case3-{batch}", names)
    assert len(first) == 21
    assert first == second == batch_bytes(CASE3 / batch)


def test_case3_make_changes_inputs_with_seed(tmp_path):
    first = make_batch(tmp_path / "first", "case3-debug", "d1,d2,d3")
    second = make_batch(tmp_path / "second", "case3-repair", "d1,d2,d3")
    assert first.keys() == second.keys()
    assert all(first[path] != second[path] for path in first if path.parts[0] == "inputs")


@pytest.mark.parametrize("batch,names", BATCHES)
def test_case3_make_every_state_validates_and_formats(batch, names):
    profiles = []
    for name in names.split(","):
        state = CASE3 / batch / "inputs" / name
        profiles.append(make.validate_state(state, CASE3 / batch / "answers" / f"{name}.json"))
        quant = reading.load(state, "quant.json")
        block = debate._quant_block(quant)
        for signal in quant["factor_signals"]:
            assert f"{signal['symbol']}: score={signal['score']:+.3f} action={signal['action']}" in block
    assert len({profile[0] for profile in profiles}) == 3
    assert len({profile[1] for profile in profiles}) == 3
    by_concentration = sorted(profile[2] for profile in profiles)
    assert by_concentration[0] < .35 < by_concentration[1] < .42 < by_concentration[2]


def test_case3_make_loads_into_static_slices():
    state = CASE3 / "debug" / "inputs" / "d1"
    meta, macro, micro, crowd, book, quant = (reading.load(state, f"{key}.json") for key in make.FILES)
    day = date.fromisoformat(meta["as_of"])
    slices = debate.StaticSlices(macro_data=macro, micro_data=micro, crowd_data=crowd, book_rows=book, quant=quant)

    async def read():
        return (await slices.macro(day), await slices.micro(day), await slices.crowd(day),
                await slices.book(), await slices.quant_signals(day))

    assert asyncio.run(read()) == (macro, micro, crowd, book, quant)


@pytest.fixture
def state_and_answer(tmp_path):
    name = "d1"
    state = tmp_path / name
    answer = tmp_path / f"{name}.json"
    shutil.copytree(CASE3 / "debug" / "inputs" / name, state)
    shutil.copyfile(CASE3 / "debug" / "answers" / answer.name, answer)
    return state, answer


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


def test_case3_make_rejects_too_few_planted_pairs(state_and_answer):
    state, answer = state_and_answer
    data = json.loads(answer.read_bytes())
    data["planted"].pop()
    make.write_json(answer, data)
    with pytest.raises(ValueError, match="fewer than two planted pairs"):
        make.validate_state(state, answer)


def test_case3_make_rejects_digits_at_different_scales(state_and_answer):
    state, answer = state_and_answer
    macro = reading.load(state, "macro.json")
    book = reading.load(state, "book.json")
    book[0]["reference_value"] = float(Decimal(str(macro["instruments"][0]["nav_usd"])) * 1000)
    make.write_json(state / "book.json", book)
    with pytest.raises(ValueError, match="same digits at different scales"):
        make.validate_state(state, answer)


def test_case3_make_rejects_pairs_without_opposite_evidence(state_and_answer):
    state, answer = state_and_answer
    data = json.loads(answer.read_bytes())
    data["planted"][0]["between"] = ["macro", "micro"]
    make.write_json(answer, data)
    with pytest.raises(ValueError, match="lack opposite evidence"):
        make.validate_state(state, answer)
