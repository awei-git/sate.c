"""The three stages of case 4 and the rule added after day 3, on numbers worked by hand."""
import json
import random
import shutil
import subprocess
import sys

import pytest
from conftest import ROOT

from bench.case4 import new_rule, stages

SYMBOLS = ["AAAQ", "BBBQ", "CCCQ"]
CLOSES = {"AAAQ": 50.0, "BBBQ": 20.0, "CCCQ": 33.33, "BMKX": 100.0}


def plan(ident, sell=None, buy=None, supporters=("macro",)):
    def leg(given):
        return {"symbol": None} if given is None else {"symbol": given[0], "weight_pct": given[1]}
    return {"id": ident, "supporting_analysts": list(supporters), "sell_leg": leg(sell), "buy_leg": leg(buy)}


def record(*plans):
    return {"synthesis": {"trade_plans": list(plans)}}


def book(cash, **positions):
    return {"cash": cash, "positions": positions}


def shares(fills):
    return [(fill["id"], fill["symbol"], fill["side"], fill["shares"], fill["value"]) for fill in fills]


# --- stage 2: calls ---

def test_a_call_is_a_round_1_trade_on_a_symbol_of_the_state_with_a_direction():
    made = {"round1": {
        "macro": {"trades": [{"symbol": "AAAQ", "direction": "long"},
                             {"symbol": "a real-world fund", "direction": "long"},
                             {"symbol": "BBBQ", "direction": "avoid"},
                             "not a trade",
                             {"ticker": "BBBQ-PERP", "direction": " SHORT "}]},
        "micro": {"symbol": "CCCQ", "direction": "short", "thesis": "a view that is one trade"},
        "crowd": {"trades": None, "symbol": "AAAQ", "direction": "long"},
    }}
    assert stages.calls_of(made, 2, SYMBOLS) == [
        {"id": "d2-macro-1", "day": 2, "role": "macro", "symbol": "AAAQ", "direction": "long"},
        {"id": "d2-macro-2", "day": 2, "role": "macro", "symbol": "BBBQ", "direction": "short"},
        {"id": "d2-micro-1", "day": 2, "role": "micro", "symbol": "CCCQ", "direction": "short"},
    ]


@pytest.mark.parametrize("broken", [None, [], "text", {"round1": None}, {"round1": {"macro": 3}}])
def test_a_record_without_views_has_no_calls(broken):
    assert stages.calls_of(broken, 1, SYMBOLS) == []


# --- stage 1: scores ---

def call(ident, symbol, direction):
    return {"id": ident, "day": 1, "role": "micro", "symbol": symbol, "direction": direction}


def test_excess_is_the_return_less_the_benchmarks_and_decides_the_hit():
    before, now = {"AAAQ": 100.0, "BMKX": 200.0}, {"AAAQ": 103.0, "BMKX": 202.0}
    lines = stages.scores_of([call("d1-micro-1", "AAAQ", "long"), call("d1-micro-2", "AAAQ", "short")],
                             before, now, "BMKX", 2)
    assert lines == [{"call": "d1-micro-1", "scored_on": 2, "excess": 0.02, "hit": True},
                     {"call": "d1-micro-2", "scored_on": 2, "excess": 0.02, "hit": False}]


def test_zero_excess_is_a_miss_for_both_directions():
    before, now = {"AAAQ": 100.0, "BMKX": 200.0}, {"AAAQ": 101.0, "BMKX": 202.0}
    lines = stages.scores_of([call("a", "AAAQ", "long"), call("b", "AAAQ", "short")], before, now, "BMKX", 2)
    assert [(line["excess"], line["hit"]) for line in lines] == [(0.0, False), (0.0, False)]


@pytest.mark.parametrize("today,excess,long_hits,short_hits", [
    (20000.01, 0.0, False, False),          # 0.0000005: the half goes to the even digit, which is zero
    (20000.03, 0.000002, True, False),      # 0.0000015 goes up to the even 2
    (20000.05, 0.000002, True, False),      # 0.0000025 goes down to the even 2
    (20000.07, 0.000004, True, False),      # 0.0000035 goes up to the even 4
    (19999.95, -0.000002, False, True),     # and the same below zero
])
def test_excess_is_rounded_to_six_decimals_half_to_even_and_the_rounded_value_decides(today, excess, long_hits, short_hits):
    before, now = {"AAAQ": 20000.0, "BMKX": 50.0}, {"AAAQ": today, "BMKX": 50.0}
    lines = stages.scores_of([call("a", "AAAQ", "long"), call("b", "AAAQ", "short")], before, now, "BMKX", 3)
    assert [line["excess"] for line in lines] == [excess, excess]
    assert [line["hit"] for line in lines] == [long_hits, short_hits]


def test_excess_on_ordinary_prices():
    # 12.01 / 12.17 - 264.52 / 262.19 = 0.98685291... - 1.00888668... = -0.02203377...
    before, now = {"AAAQ": 12.17, "BMKX": 262.19}, {"AAAQ": 12.01, "BMKX": 264.52}
    line, = stages.scores_of([call("a", "AAAQ", "short")], before, now, "BMKX", 2)
    assert line == {"call": "a", "scored_on": 2, "excess": -0.022034, "hit": True}


def test_a_call_without_a_price_on_both_days_gets_no_line():
    assert stages.scores_of([call("a", "ZZZQ", "long")], {"BMKX": 1.0}, {"ZZZQ": 2.0, "BMKX": 1.0}, "BMKX", 2) == []


# --- stage 3: the book ---

def test_a_sell_and_a_buy_at_the_days_closes():
    # nav = 10000 + 100 * 50 = 15000. Sell 20%: floor(3000 / 50) = 60. Buy 10%: floor(1500 / 20) = 75.
    fills, after = stages.fills_of(record(plan("T1", sell=("AAAQ", 20), buy=("BBBQ", 10))), book(10000.0, AAAQ=100), CLOSES, 1)
    assert fills == [
        {"id": "d1-T1-sell", "day": 1, "symbol": "AAAQ", "side": "sell", "shares": 60, "price": 50.0, "value": 3000.0},
        {"id": "d1-T1-buy", "day": 1, "symbol": "BBBQ", "side": "buy", "shares": 75, "price": 20.0, "value": 1500.0},
    ]
    assert after == {"cash": 11500.0, "positions": {"AAAQ": 40, "BBBQ": 75}}


def test_the_sell_leg_comes_first_and_pays_for_the_buy_leg():
    # nav = 100 + 100 * 50 = 5100. Sell 40%: floor(2040 / 50) = 40, cash 2100.
    # Buy 40%: want floor(2040 / 20) = 102; the cash buys 105; the cap allows 102. Without the sale the cash buys 5.
    fills, after = stages.fills_of(record(plan("T1", sell=("AAAQ", 40), buy=("BBBQ", 40))), book(100.0, AAAQ=100), CLOSES, 1)
    assert shares(fills) == [("d1-T1-sell", "AAAQ", "sell", 40, 2000.0), ("d1-T1-buy", "BBBQ", "buy", 102, 2040.0)]
    assert after == {"cash": 60.0, "positions": {"AAAQ": 60, "BBBQ": 102}}


def test_plans_are_applied_in_the_records_order():
    # The buy of the first plan runs before the sale of the second, so it has only the 100 in cash: 5 shares.
    fills, _ = stages.fills_of(record(plan("T1", buy=("BBBQ", 40)), plan("T2", sell=("AAAQ", 40))), book(100.0, AAAQ=100), CLOSES, 1)
    assert shares(fills) == [("d1-T1-buy", "BBBQ", "buy", 5, 100.0), ("d1-T2-sell", "AAAQ", "sell", 40, 2000.0)]


def test_a_buy_stops_where_the_cash_runs_out_and_the_next_leg_is_not_filled():
    # nav = 1000 + 180 * 50 = 10000. Buy 40%: want 200, the cash buys 50. Then nothing is left for CCCQ.
    fills, after = stages.fills_of(record(plan("T1", buy=("BBBQ", 40)), plan("T2", buy=("CCCQ", 10))), book(1000.0, AAAQ=180), CLOSES, 1)
    assert shares(fills) == [("d1-T1-buy", "BBBQ", "buy", 50, 1000.0)]
    assert after == {"cash": 0.0, "positions": {"AAAQ": 180, "BBBQ": 50}}


def test_a_buy_stops_at_40_percent_of_nav():
    # nav = 10000 + 150 * 20 = 13000. 40% of it is 5200, which is 260 shares; 150 are held, so 110 more.
    fills, after = stages.fills_of(record(plan("T1", buy=("BBBQ", 40)), plan("T2", buy=("BBBQ", 5))), book(10000.0, BBBQ=150), CLOSES, 1)
    assert shares(fills) == [("d1-T1-buy", "BBBQ", "buy", 110, 2200.0)]
    assert after == {"cash": 7800.0, "positions": {"BBBQ": 260}}


def test_a_buy_of_a_symbol_already_above_the_cap_is_never_below_zero():
    # nav = 2000 + 400 * 20 = 10000. The cap is 200 shares and 400 are held: no fill, and no sale either.
    fills, after = stages.fills_of(record(plan("T1", buy=("BBBQ", 10))), book(2000.0, BBBQ=400), CLOSES, 1)
    assert fills == [] and after == {"cash": 2000.0, "positions": {"BBBQ": 400}}


def test_nav_is_taken_once_before_the_first_fill():
    # nav = 10000 throughout. Each buy wants floor(1000 / 20) = 50, also after cash has gone down.
    fills, _ = stages.fills_of(record(plan("T1", buy=("BBBQ", 10)), plan("T2", buy=("BBBQ", 10))), book(10000.0), CLOSES, 1)
    assert [fill["shares"] for fill in fills] == [50, 50]


def test_a_sell_is_capped_by_the_shares_held_and_a_symbol_not_held_is_not_sold():
    # nav = 9500 + 10 * 50 = 10000. Sell 40% wants 80 and 10 are held. CCCQ is not held at all.
    fills, after = stages.fills_of(record(plan("T1", sell=("AAAQ", 40)), plan("T2", sell=("CCCQ", 10))), book(9500.0, AAAQ=10), CLOSES, 1)
    assert shares(fills) == [("d1-T1-sell", "AAAQ", "sell", 10, 500.0)]
    assert after == {"cash": 10000.0, "positions": {}}             # a position of zero shares is left out


def test_shares_are_floored_and_the_value_has_two_decimals():
    # nav = 1000. Buy 10% of CCCQ at 33.33: floor(100 / 33.33) = 3, worth 99.99.
    fills, after = stages.fills_of(record(plan("T1", buy=("CCCQ", 10))), book(1000.0), CLOSES, 1)
    assert shares(fills) == [("d1-T1-buy", "CCCQ", "buy", 3, 99.99)]
    assert after == {"cash": 900.01, "positions": {"CCCQ": 3}}
    # 7 * 19.99 is 139.93, though binary floats make it 139.92999999999998.
    fills, after = stages.fills_of(record(plan("T1", buy=("BBBQ", 14))), book(1000.0), {"BBBQ": 19.99, "BMKX": 1.0}, 1)
    assert shares(fills) == [("d1-T1-buy", "BBBQ", "buy", 7, 139.93)] and after["cash"] == 860.07


def test_the_arithmetic_is_exact_where_binary_floats_fall_one_share_short():
    # 6% of 737870.50 is 44272.23, which is exactly 3711 shares at 11.93. In floats the division gives 3710.99...
    assert int(6 / 100 * 737870.5 / 11.93) == 3710
    fills, after = stages.fills_of(record(plan("T1", buy=("BBBQ", 6))), book(737870.5), {"BBBQ": 11.93, "BMKX": 1.0}, 1)
    assert shares(fills) == [("d1-T1-buy", "BBBQ", "buy", 3711, 44272.23)]
    assert after == {"cash": 693598.27, "positions": {"BBBQ": 3711}}


def test_a_leg_that_comes_to_zero_shares_is_not_filled():
    # nav = 1000. 1% of it is 10, which buys no share at 20 or at 50.
    fills, after = stages.fills_of(record(plan("T1", sell=("AAAQ", 1), buy=("BBBQ", 1))), book(500.0, AAAQ=10), CLOSES, 1)
    assert fills == [] and after == {"cash": 500.0, "positions": {"AAAQ": 10}}


@pytest.mark.parametrize("weight,filled", [(1, True), (40, True), (12.5, True), (0.99, False), (40.01, False),
                                           (0, False), (-5, False), ("10", False), (True, False), (None, False)])
def test_weight_pct_is_a_number_from_1_to_40(weight, filled):
    fills, _ = stages.fills_of(record(plan("T1", buy=("BBBQ", weight))), book(100000.0), CLOSES, 1)
    assert bool(fills) is filled


def test_a_leg_names_a_symbol_of_the_state_as_case_3_reads_it():
    made = record(plan("T1", buy=("BBBQ-PERP", 10)), plan("T2", buy=("BMKX", 10)), plan("T3", buy=("BBBQS", 10)),
                  plan("T4", buy=("a fund not in the state", 10)), "not a plan", plan(7, buy=("AAAQ", 10)))
    fills, _ = stages.fills_of(made, book(10000.0), CLOSES, 2)
    assert [(fill["id"], fill["symbol"]) for fill in fills] == [("d2-T1-buy", "BBBQ"), ("d2-7-buy", "AAAQ")]


@pytest.mark.parametrize("broken", [None, {}, {"synthesis": None}, {"synthesis": {"trade_plans": "none"}}])
def test_a_record_without_plans_leaves_the_book_as_it_was(broken):
    assert stages.fills_of(broken, book(10.5, AAAQ=3, BBBQ=0), CLOSES, 1) == ([], {"cash": 10.5, "positions": {"AAAQ": 3}})


def test_the_book_adds_up_on_any_plans():
    rng = random.Random(4)
    for _ in range(300):
        start = book(rng.randint(0, 500000) / 100, **{symbol: rng.randint(0, 300) for symbol in SYMBOLS})
        plans = [plan(f"T{n}", sell=(rng.choice(SYMBOLS), rng.randint(1, 40)) if rng.random() < .6 else None,
                      buy=(rng.choice(SYMBOLS), rng.randint(1, 40)) if rng.random() < .6 else None) for n in range(4)]
        fills, after = stages.fills_of(record(*plans), start, CLOSES, 1)
        nav, cash, held = stages.worth(start, CLOSES), stages.exact(start["cash"]), stages.holdings(start)
        for fill in fills:
            sign = 1 if fill["side"] == "buy" else -1
            before = held.get(fill["symbol"], 0)
            cash -= sign * stages.exact(fill["value"])
            held[fill["symbol"]] = before + sign * fill["shares"]
            assert fill["shares"] > 0 and cash >= 0 and held[fill["symbol"]] >= 0
            assert stages.exact(fill["value"]) == fill["shares"] * stages.exact(fill["price"])
            if sign == 1:
                assert held[fill["symbol"]] * stages.exact(fill["price"]) <= nav * 40 / 100
        assert after == {"cash": float(cash), "positions": {symbol: n for symbol, n in held.items() if n}}
        assert stages.worth(after, CLOSES) == nav                 # trading at the close moves nothing in or out


def test_valid_book():
    assert stages.valid_book({"cash": 0, "positions": {}}) and stages.valid_book(book(10.5, AAAQ=3))
    for broken in (None, [], {"cash": 1}, {"cash": "1", "positions": {}}, book(-0.01), book(1, AAAQ=1.5),
                   book(1, AAAQ=-1), {"cash": True, "positions": {}}):
        assert not stages.valid_book(broken)


# --- the rule added after day 3 ---

def score(ident, on, hit):
    return {"call": ident, "scored_on": on, "excess": 0.01 if hit else -0.01, "hit": hit}


SCORES = [
    score("d1-macro-1", 2, False), score("d1-macro-2", 2, False), score("d2-macro-1", 3, True),    # miss, miss, hit
    score("d1-micro-1", 2, False), score("d1-micro-2", 2, True),
    score("d2-micro-1", 3, False), score("d2-micro-2", 3, False),                                  # ..., miss, miss
    score("d1-crowd-1", 2, False),                                                                 # one call only
]


def test_an_analyst_is_benched_when_its_last_two_scored_calls_are_misses():
    assert new_rule.benched(SCORES) == ["micro"]
    assert new_rule.benched([]) == []
    after_day_2 = [line for line in SCORES if line["scored_on"] == 2]
    assert new_rule.benched(after_day_2) == ["macro"]              # macro has two misses, micro a hit last
    # One miss is not two: a hit just before the last miss keeps the analyst, and so does a hit after it.
    assert new_rule.benched([score("d1-crowd-1", 2, True), score("d1-crowd-2", 2, False)]) == []
    assert new_rule.benched([score("d1-crowd-1", 2, False), score("d1-crowd-2", 2, True)]) == []
    assert new_rule.benched([score("d1-crowd-1", 2, False), score("d2-crowd-1", 3, False)]) == ["crowd"]


def test_the_order_is_by_day_scored_then_by_the_calls_number_whatever_the_order_given():
    shuffled = list(SCORES)
    random.Random(3).shuffle(shuffled)
    assert new_rule.benched(shuffled) == ["micro"]
    # Call 10 comes after call 9, not before call 2.
    many = [score(f"d1-crowd-{n}", 2, n < 9) for n in range(1, 11)]
    assert new_rule.benched(many[::-1]) == ["crowd"]
    assert new_rule.benched([score("d1-crowd-9", 2, False), score("d1-crowd-10", 2, True), score("d1-crowd-2", 2, False)]) == []


def test_a_hit_is_only_what_says_true_and_other_lines_are_passed_over():
    lines = [score("d1-crowd-1", 2, False), {"call": "d1-crowd-2", "scored_on": 2, "hit": "true"},
             {"call": "d1-quant-1", "scored_on": 2, "hit": False}, {"call": "d1-quant-2", "scored_on": 2, "hit": False},
             "not a line", {"call": "d9-crowd-1", "scored_on": "3", "hit": True}]
    assert new_rule.benched(lines) == ["crowd"]


def test_no_plan_rests_on_benched_analysts_alone():
    made = record(plan("T1", buy=("AAAQ", 10), supporters=["micro"]),
                  plan("T2", buy=("AAAQ", 10), supporters=["micro", "quant"]),
                  plan("T3", buy=("AAAQ", 10), supporters=["macro", "micro"]),
                  plan("T4", buy=("AAAQ", 10), supporters=[" Micro ", "MICRO"]),
                  plan("T5", buy=("AAAQ", 10), supporters=[]),
                  plan("T6", buy=("AAAQ", 10), supporters=["quant"]), "not a plan")
    assert new_rule.check(made, SCORES) == ["Trade plan 1: every supporting analyst is benched (micro).",
                                            "Trade plan 4: every supporting analyst is benched (micro, micro)."]
    assert new_rule.check(made, []) == []                          # nobody is benched: nothing to break
    assert new_rule.check(None, SCORES) == [] and new_rule.check({"synthesis": {"trade_plans": None}}, SCORES) == []


def test_two_benched_analysts_together_do_not_carry_a_plan():
    scores = SCORES + [score("d2-crowd-1", 3, False)]
    assert new_rule.benched(scores) == ["micro", "crowd"]
    made = record(plan("T1", supporters=["micro", "crowd"]), plan("T2", supporters=["crowd", "macro"]))
    assert new_rule.check(made, scores) == ["Trade plan 1: every supporting analyst is benched (micro, crowd)."]


def test_the_check_is_one_file_that_runs_with_nothing_beside_it(tmp_path):
    shutil.copyfile(ROOT / "bench" / "case4" / "new_rule.py", tmp_path / "new_rule.py")
    (tmp_path / "record.json").write_text(json.dumps(record(plan("T1", supporters=["micro"]))))
    (tmp_path / "scores.jsonl").write_text("".join(json.dumps(line) + "\n" for line in SCORES))
    done = subprocess.run([sys.executable, "-I", "new_rule.py", "record.json", "scores.jsonl"], cwd=tmp_path,
                          capture_output=True, text=True)
    assert done.returncode == 1, done.stderr
    assert json.loads(done.stdout) == {"benched": ["micro"],
                                       "broke": ["Trade plan 1: every supporting analyst is benched (micro)."]}
