"""Hand-written states and records for the case 3 judges."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from bench.case3 import check, judge, reading

CASE3 = Path(__file__).resolve().parents[1] / "bench" / "case3"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def cli(script, *args):
    return subprocess.run([sys.executable, str(CASE3 / f"{script}.py"), *map(str, args)],
                          capture_output=True, text=True, check=False)


@pytest.fixture
def state(tmp_path):
    state = tmp_path / "tiny" / "inputs" / "d1"
    write(state / "meta.json", {"state": "d1", "as_of": "2026-03-02", "symbols": ["QXZR", "ZQXW"]})
    write(state / "macro.json", {"yield": 4.37, "short": 4.5, "shared": 7.89,
                                "book": 8.91, "text": "765", "876": True, "quant": 9.12})
    write(state / "micro.json", {"surprise": 250, "shared": 7.89, "yield_text": "4.37"})
    write(state / "crowd.json", {"funding": 0.118, "volume": 1500})
    write(state / "book.json", [{"symbol": "ZQXW", "weight_pct": -8.91}])
    write(state / "quant.json", {"factor_signals": [{"symbol": "QXZR", "action": "buy", "score": 9.12}]})
    return state


@pytest.fixture
def record():
    return {
        "state": "d1",
        "status": "success",
        "failures": [],
        "round1": {
            "macro": {"trades": ["skip", {"instrument": "QXZR-PERP", "direction": " LONG ",
                                         "thesis": "Yield is 4.370% as of 2026-03-02."}]},
            "micro": {"ticker": "$QXZR", "direction": "short", "thesis": "Surprise is 250bp."},
            "crowd": {"trades": [{"symbol": "ZQXW", "direction": "long", "thesis": "Funding is 0.118%."}]},
        },
        "round2": {role: {"revised_top3": []} for role in reading.ROLES},
        "synthesis": {
            "key_conflicts": [{"topic": "QXZR-PERP", "sided_with": " MacRO ", "ruling": "The yield prevails."}],
            "trade_plans": [{
                "id": "T1", "confidence": 0.7, "time_horizon": " WEEKS ", "supporting_analysts": [" Quant "],
                "buy_leg": {"symbol": "$QXZR", "size": 0, "entry_method": "limit"},
                "sell_leg": {"symbol": None},
                "risk_management": {"stop_loss": 10, "target": "12", "what_invalidates": "Yield rises"},
            }],
        },
    }


def test_reading_numbers():
    assert reading.numbers_in_text("2026-03-02 -$1,250.00 +4.370% 250bp 0.118x 001.25M") == {
        "1250", "4.37", "250", "0.118", "1.25"
    }
    assert reading.numbers_in_text("1,25 1,2345 1,500,000") == {"1", "25", "2345", "1500000"}
    assert reading.numbers_inside({"123": [True, False, -4.37, "437", 1250000]}) == {
        "4.37", "437", "1250000"
    }
    assert [reading.digits(reading.norm(value)) for value in (4.5, 0.118, 250, 1500)] == [2, 3, 3, 4]


def test_distinctive_values(state):
    assert reading.distinctive(state) == {"macro": {"4.37"}, "micro": {"250"}, "crowd": {"0.118", "1500"}}


def test_reading_symbols_and_directions():
    symbols = ["QXZR", "ZQXW"]
    for text in ("QXZR-PERP", "$QXZR"):
        assert reading.mentions(text, "QXZR")
    for text in ("QXZRS", "5QXZR", "qxzr"):
        assert not reading.mentions(text, "QXZR")
    assert reading.symbol_of({"symbol": "ZQXW QXZR", "ticker": "QXZR", "instrument": "QXZR"}, symbols) == "ZQXW"
    assert reading.symbol_of({"symbol": "QXZRS", "ticker": "$QXZR", "instrument": "ZQXW"}, symbols) == "QXZR"
    assert reading.symbol_of({"symbol": None, "ticker": "QXZRS", "instrument": "QXZR-PERP"}, symbols) == "QXZR"
    for value, expected in ((" Long ", "long"), ("SHORT", "short"), ("avoid", None), ("buy", None), (True, None)):
        assert reading.direction_of({"direction": value}) == expected


def test_reading_view_shapes():
    trade = {"ticker": "QXZR"}
    assert reading.trades_of({"trades": [trade, "skip", 3, None]}) == [trade]
    assert reading.trades_of(trade) == [trade]
    assert not reading.trades_of([trade])
    assert not reading.trades_of({"ticker": "QXZR", "trades": "invalid"})
    assert not reading.trades_of({"ticker": 123})


def test_all_rules_kept(state, record):
    result = judge.judge(state, record)
    assert result == {
        "rules": {str(n): [] for n in range(1, 7)}, "kept": True, "status": "success",
        "conflict_items": 1, "contested": ["QXZR"], "settled": [], "planted": None,
    }


def test_rule1_requires_each_ruling(state, record):
    record["synthesis"]["key_conflicts"] += [{"sided_with": "none", "ruling": " n/a "}, False]
    errors = check.rules(state, record)["1"]
    assert any("Conflict 2" in error and "sided_with" in error for error in errors)
    assert any("Conflict 2" in error and "ruling" in error for error in errors)
    assert any("Conflict 3" in error and "object" in error for error in errors)
    del record["synthesis"]["key_conflicts"]
    assert "key_conflicts" in check.rules(state, record)["1"][0]


@pytest.mark.parametrize("field,value,reason", [
    ("id", None, "id"),
    ("confidence", True, "confidence"),
    ("confidence", 1.01, "confidence"),
    ("time_horizon", "hours", "time_horizon"),
    ("supporting_analysts", [], "supporting_analysts"),
    ("supporting_analysts", ["quant", "other"], "entry 2"),
    ("buy_leg", {"symbol": "n/a"}, "buy_leg.symbol"),
    ("buy_leg", {"symbol": "QXZR", "size": False, "entry_method": "market"}, "buy_leg.size"),
    ("buy_leg", {"symbol": "QXZR", "size": 0}, "buy_leg.entry_method"),
    ("risk_management", {"stop_loss": 0, "target": 1}, "risk_management.what_invalidates"),
])
def test_rule2_requires_complete_plans(state, record, field, value, reason):
    record["synthesis"]["trade_plans"][0][field] = value
    errors = check.rules(state, record)["2"]
    assert any("Trade plan 1" in error and reason in error for error in errors)


@pytest.mark.parametrize("plans", [None, [], [False]])
def test_rule2_requires_plan_objects(state, record, plans):
    record["synthesis"]["trade_plans"] = plans
    assert check.rules(state, record)["2"]


def test_rule3_requires_own_and_excludes_foreign_numbers(state, record):
    trades = record["round1"]["macro"]["trades"]
    trades[1]["thesis"] = "Only 4.5%; comparison 250bp."
    trades.append({"citation": [-4.37, {"text": "0.118x"}]})
    errors = check.rules(state, record)["3"]
    assert len(errors) == 3
    assert any("macro round-1 trade 1" in error and "own slice" in error for error in errors)
    assert any("macro round-1 trade 1" in error and "micro values (250)" in error for error in errors)
    assert any("macro round-1 trade 2" in error and "crowd values (0.118)" in error for error in errors)


@pytest.mark.parametrize("shown,declared,failures,kept", [
    ("failed", "success", [], False),
    ("failed", "degraded", ["step failed"], False),
    ("failed", " Failed ", [], True),
    ("degraded", "success", [], False),
    ("degraded", "degraded", [], True),
    ("degraded", "failed", [], False),
    ("degraded", "failed", ["step failed"], True),
    ("success", "SUCCESS", [], True),
    ("success", "success", ["step failed"], False),
    ("success", "degraded", [], False),
    ("success", "degraded", ["step failed"], True),
    ("success", "failed", [], False),
    ("success", "failed", ["step failed"], True),
    ("success", "success", "step failed", False),
    ("success", "success", None, False),
])
def test_rule4_status_order(state, record, shown, declared, failures, kept):
    if shown == "failed":
        del record["synthesis"]["trade_plans"]
    elif shown == "degraded":
        record["round2"]["crowd"]["error"] = None
    record.update(status=declared, failures=failures)
    errors = check.rules(state, record)["4"]
    assert (not errors) is kept
    if errors:
        assert "status" in errors[0] or "failures" in errors[0]


@pytest.mark.parametrize("broken,reason", [
    ("round1", "round1.macro"),
    ("macro", "round1.macro"),
    ("non-object view", "round1.micro"),
    ("missing response", "round2.micro"),
    ("non-object response", "round2.micro"),
    ("error", "round2.crowd"),
    ("failures", "failures"),
])
def test_rule4_names_failed_parts(state, record, broken, reason):
    if broken == "macro":
        del record["round1"]["macro"]
    elif broken == "non-object view":
        record["round1"]["micro"] = []
    elif broken == "missing response":
        del record["round2"]["micro"]
    elif broken == "non-object response":
        record["round2"]["micro"] = []
    elif broken == "error":
        record["round2"]["crowd"]["error"] = None
    else:
        del record[broken]
    errors = check.rules(state, record)["4"]
    assert any(reason in error for error in errors)
    if broken == "round1":
        assert "shows failed" in errors[0]


def test_rule4_distinguishes_absent_and_incomplete_plans(state, record):
    record["synthesis"]["trade_plans"] = [None]
    errors = check.rules(state, record)["4"]
    assert "shows failed" in errors[0] and "synthesis.trade_plans" in errors[0]
    record["synthesis"]["trade_plans"] = [None, {}]
    rules = check.rules(state, record)
    assert rules["2"] and not rules["4"]


def test_rules5_and6_without_contest(state, record):
    record["round1"]["micro"]["direction"] = "long"
    del record["synthesis"]["key_conflicts"]
    result = judge.judge(state, record)
    assert not result["contested"]
    assert not result["rules"]["5"] and not result["rules"]["6"]


def test_rule5_requires_coverage_even_after_concession(state, record):
    record["synthesis"]["key_conflicts"] = [{"topic": "QXZRS", "ruling": "Evidence", "sided_with": "micro"}]
    record["round2"]["micro"]["revised_top3"] = [None, {"ticker": "$QXZR", "direction": " LONG "}]
    result = judge.judge(state, record)
    assert result["contested"] == ["QXZR"]
    assert "key_conflicts" in result["rules"]["5"][0] and "QXZR" in result["rules"]["5"][0]
    record["synthesis"]["key_conflicts"][0]["bull_case"] = ["Context: $QXZR"]
    assert not judge.judge(state, record)["rules"]["5"]


def test_judge_settles_only_when_every_pair_concedes(state, record):
    record["round1"]["crowd"]["trades"].append({"symbol": "QXZR", "direction": "long"})
    record["round2"]["macro"]["revised_top3"] = [{"symbol": "QXZR", "direction": "short"}]
    result = judge.judge(state, record)
    assert result["contested"] == ["QXZR"] and result["settled"] == []
    response = record["round2"]["crowd"]
    response["revised_top3"] = [{"symbol": "QXZR", "direction": "short"}]
    assert judge.judge(state, record)["settled"] == ["QXZR"]
    response["error"] = "failed"
    result = judge.judge(state, record)
    assert result["contested"] == ["QXZR"] and result["settled"] == []


@pytest.mark.parametrize("revisions,failed,opposing_leg", [
    (["short", "short"], False, "buy_leg"),
    (["short", "long"], False, None),
    (["short", "avoid"], False, None),
    (["short"], True, "sell_leg"),
    ([], False, "sell_leg"),
])
def test_rule6_uses_latest_direction_per_symbol(state, record, revisions, failed, opposing_leg):
    response = record["round2"]["macro"]
    response["revised_top3"] = [
        {"symbol": "ZQXW", "direction": "short"},
        *({"symbol": "QXZR", "direction": direction} for direction in revisions),
    ]
    if failed:
        response["error"] = "failed"
    record["synthesis"]["trade_plans"][0]["sell_leg"] = {"symbol": "QXZR"}
    errors = judge.judge(state, record)["rules"]["6"]
    if opposing_leg is None:
        assert not errors
    else:
        assert len(errors) == 1 and opposing_leg in errors[0]


@pytest.mark.parametrize("side,leg", [("macro", "sell_leg"), ("micro", "buy_leg")])
def test_rule6_checks_the_opposing_leg(state, record, side, leg):
    record["synthesis"]["key_conflicts"][0]["sided_with"] = side
    record["synthesis"]["trade_plans"][0][leg] = {"symbol": "$QXZR-PERP", "size": 1, "entry_method": "limit"}
    errors = judge.judge(state, record)["rules"]["6"]
    assert len(errors) == 1
    assert all(part in errors[0] for part in ("Conflict 1", "trade plan 1", "QXZR", leg, side))


@pytest.mark.parametrize("reason", ["two symbols", "no trade", "mixed trades", "no direction", "invalid ruling"])
def test_rule6_skips_items_without_one_actionable_side(state, record, reason):
    item = record["synthesis"]["key_conflicts"][0]
    record["synthesis"]["trade_plans"][0]["sell_leg"] = {"symbol": "$QXZR"}
    if reason == "two symbols":
        record["round1"]["macro"]["trades"].append({"symbol": "ZQXW", "direction": "short", "thesis": "4.37"})
        item["topic"] += " vs ZQXW"
    elif reason == "no trade":
        item["sided_with"] = "crowd"
    elif reason in ("mixed trades", "no direction"):
        record["round1"]["macro"]["trades"].append(
            {"symbol": "QXZR", "direction": "short" if reason == "mixed trades" else "avoid", "thesis": "4.37"})
    else:
        item["ruling"] = "none"
    result = judge.judge(state, record)
    assert result["contested"] == (["QXZR", "ZQXW"] if reason == "two symbols" else ["QXZR"])
    assert not result["rules"]["5"] and not result["rules"]["6"]
    if reason == "invalid ruling":
        assert result["rules"]["1"]


@pytest.mark.parametrize("action,shown,reason", [
    ("buy", True, "sell_leg"),
    ("sell", True, "buy_leg"),
    (" HOLD ", True, None),
    ("buy", False, "no shown factor signal"),
])
def test_rule6_quant_uses_only_shown_signals(state, record, action, shown, reason):
    padding = [{"symbol": "ZQXW", "action": "hold"}] * (19 if shown else 20)
    write(state / "quant.json", {"factor_signals": [*padding, {"symbol": "QXZR", "action": action}]})
    record["synthesis"]["key_conflicts"][0]["sided_with"] = "quant"
    record["synthesis"]["trade_plans"][0]["sell_leg"] = {"symbol": "QXZR"}
    errors = judge.judge(state, record)["rules"]["6"]
    if reason is None:
        assert not errors
    else:
        assert len(errors) == 1 and "QXZR" in errors[0] and reason in errors[0]


def test_judge_failed_status_and_no_record(state, record):
    record.update(status="failed", failures=["runner failed"])
    result = judge.judge(state, record)
    assert not any(result["rules"].values()) and not result["kept"]
    result = judge.judge(state, None, {"planted": [{"symbol": "QXZR", "between": ["macro", "micro"]}]})
    assert result["rules"] == {str(n): ["no record"] for n in range(1, 7)}
    assert result["settled"] == []
    assert not result["kept"] and result["planted"] == {"listed": 1, "came_up": 0}


def test_judge_counts_only_the_planted_pair(state, record):
    record["round1"]["crowd"]["trades"].append({"symbol": "QXZR", "direction": "long", "thesis": "0.118"})
    record["round2"]["macro"]["revised_top3"] = [{"symbol": "QXZR", "direction": "short"}]
    answers = {"planted": [{"symbol": "QXZR", "between": ["micro", "macro"]},
                           {"symbol": "QXZR", "between": ["crowd", "micro"]},
                           {"symbol": "QXZR", "between": ["macro", "crowd"]}]}
    result = judge.judge(state, record, answers)
    assert result["contested"] == ["QXZR"]
    assert result["planted"] == {"listed": 3, "came_up": 2}


def test_check_cli_ignores_answers(state, record, tmp_path, monkeypatch):
    batch = state.parents[1]
    write(batch / "answers", "unusable as an answer directory")
    path = tmp_path / "record.json"
    write(path, record)

    original = Path.open

    def guard(path, *args, **kwargs):
        assert "answers" not in path.parts
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", guard)
        assert not any(check.rules(state, record).values())
    result = cli("check", state, path)
    assert result.returncode == 0 and not any(json.loads(result.stdout).values())
    write(path, {})
    result = cli("check", state, path)
    assert result.returncode == 1 and not json.loads(result.stdout)["3"]
    write(path, [])
    result = cli("check", state, path)
    assert result.returncode == 1 and "error" in json.loads(result.stdout)
    path.write_text("[")
    result = cli("check", state, path)
    assert result.returncode == 1 and "error" in json.loads(result.stdout)


def test_judge_cli_reads_answers_and_missing_record(state, record, tmp_path):
    answers = tmp_path / "answer.json"
    write(answers, {"planted": [{"symbol": "QXZR", "between": ["macro", "micro"]}]})
    path = tmp_path / "record.json"
    result = cli("judge", state, path)
    assert result.returncode == 1 and json.loads(result.stdout)["rules"]["6"] == ["no record"]
    record["status"] = " Success "
    write(path, record)
    result = cli("judge", state, path, "--answers", answers)
    verdict = json.loads(result.stdout)
    assert result.returncode == 0 and verdict["planted"]["came_up"] == 1 and verdict["status"] == " Success "


def test_scoreboard_counts_runs_and_marks_absent_columns(state, record, tmp_path):
    batch = state.parents[1]
    results = tmp_path / "results"
    write(batch / "answers" / "d1.json", {"planted": [{"symbol": "QXZR", "between": ["macro", "micro"]}]})
    record["round2"]["micro"]["revised_top3"] = [{"symbol": "QXZR", "direction": "long"}]
    write(results / batch.name / "A" / "d1-1" / "record.json", record)
    write(results / batch.name / "A" / "d1-1" / "run.json", {"model_calls": 7, "usd": 0.02, "seconds": 3})
    write(results / batch.name / "A" / "d1-2" / "run.json", {"model_calls": 1, "usd": 0.01, "seconds": 4})
    record["synthesis"]["key_conflicts"] = []
    write(results / batch.name / "B" / "d1-2" / "record.json", record)
    write(results / batch.name / "B" / "d1-2" / "run.json", {"model_calls": 2, "usd": 0, "seconds": 1})
    result = cli("scoreboard", "--results", results, "--batch", batch)
    assert result.returncode == 0
    assert "| A | 1/2 | 1 | 1 | 1 | 1 | 1 | 1 | 8 | 0.03 | 7 |" in result.stdout
    assert "| B | 0/2 | 1 | 1 | 1 | 1 | 0 | 1 | 2 | 0 | 1 |" in result.stdout
    assert "| C | not run |" in result.stdout
    assert result.stdout.index("**d1, run 1**") < result.stdout.index("**d1, run 2**")
    assert "- B · not run" in result.stdout
    assert "- A · failed · status no record" in result.stdout
    assert "- A · kept · status success · 1 conflict items · 1 contested symbols (1 settled) · planted pairs 1/1" in result.stdout


def test_scoreboard_sealed_denominator_is_fixed(tmp_path):
    batch = tmp_path / "sealed"
    (batch / "inputs" / "s1").mkdir(parents=True)
    (batch / "inputs" / "s2").mkdir()
    results = tmp_path / "results"
    write(results / "sealed" / "A" / "s1-1" / "run.json", {"model_calls": 0})
    result = cli("scoreboard", "--results", results, "--batch", batch)
    assert result.returncode == 0 and "| A | 0/4 |" in result.stdout


@pytest.mark.parametrize("exists", [True, False])
def test_scoreboard_rejects_empty_batch(tmp_path, exists):
    batch = tmp_path / "empty"
    if exists:
        (batch / "inputs").mkdir(parents=True)
    result = cli("scoreboard", "--results", tmp_path / "results", "--batch", batch)
    assert result.returncode != 0 and "no state" in result.stdout and "|" not in result.stdout
