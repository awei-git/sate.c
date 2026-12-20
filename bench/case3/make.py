"""Generate and validate synthetic case 3 batches without calling a model."""
import argparse
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP
from functools import partial
import json
from pathlib import Path
import random
import re

if __package__:
    from . import reading
else:
    import reading


FILES = ("meta", *reading.ROLES, "book", "quant")
CONSONANTS = "BCDFGHJKLMNPQRSTVWXZ"
FUND_KINDS = ("duration", "credit", "sector")
# Indices into the three company rows.
PAIR_SCHEDULE = ((0, 2), (0, 1), (1, 2))
PAIR_DIRECTIONS = ((1, 1), (-1, -1), (1, -1))
FACTOR_ALIGNMENT = ((1, -1), (-1, -1), (1, 0))
ECONOMICS = {
    "ism_manufacturing_index": (4721, 5299, 2),
    "ism_services_index": (5011, 5499, 2),
    "nonfarm_payroll_change_thousands": (113, 247, 0),
    "cpi_yoy_pct": (261, 389, 2),
    "core_pce_yoy_pct": (211, 339, 2),
    "unemployment_pct": (361, 479, 2),
}
CROSS_ASSET_KEYS = {
    "credit.slope_z60", "credit.ccc_bbb_ratio", "hl.funding_regime",
    "hl.funding_convergence", "divergence.credit_equity", "divergence.stress_composite",
}
FACTOR_COVERAGE = tuple(count for count in range(37, 60) if count % 10)


def digit_pattern(value):
    return value.replace(".", "").strip("0")


def rounded_values(value):
    number = Decimal(value)
    # At a midpoint, both common rounding conventions can appear in a citation.
    return {reading.norm(number.quantize(Decimal(1).scaleb(-places), rounding=mode))
            for places in range(len(value.partition(".")[2]))
            for mode in (ROUND_HALF_EVEN, ROUND_HALF_UP)}


class Numbers:
    """Reserve quote digits across the state and rounded values across slices."""

    def __init__(self, rng):
        self.rng = rng
        self.used = set()
        self.values = {source: set() for source in FILES if source != "meta"}
        self.rounded = {source: set() for source in self.values}

    def group(self, source, draw):
        other_quotes = set().union(*(self.values[role] for role in reading.ROLES if role != source))
        other_rounded = set()
        if source in reading.ROLES:
            other_rounded = set().union(*(values for other, values in self.rounded.items() if other != source))
        # Draw related values together so identities survive rounding and rejection.
        for _ in range(2000):
            values = draw()
            normalized = [reading.norm(value) for value in values]
            patterns = {digit_pattern(value) for value in normalized}
            if (len(patterns) == len(values) and not patterns & self.used
                    and all(3 <= reading.digits(value) <= 4 and not value.endswith("0")
                            for value in normalized)):
                rounded = set().union(*(rounded_values(value) for value in normalized))
                if rounded & other_quotes or other_rounded.intersection(normalized):
                    continue
                self.used.update(patterns)
                self.values[source].update(normalized)
                self.rounded[source].update(rounded)
                return values
        raise ValueError("could not allocate distinct quote values")

    def quote(self, source, low, high, places=0):
        def draw():
            units = self.rng.randint(low, high)
            return (units / 10**places if places else units,)

        return self.group(source, draw)[0]


def new_symbol(rng, used):
    while True:
        symbol = "".join(rng.choices(CONSONANTS, k=4))
        if set(symbol) & set("QXZ") and symbol not in used:
            used.add(symbol)
            return symbol


def invented_name(symbol, kind):
    return "".join(letter + vowel for letter, vowel in zip(symbol.lower(), "eaoi")).capitalize() + " " + kind


def make_macro(q, numbers, when, symbols, signs):
    rng = numbers.rng
    day = date.fromisoformat(when)
    prior_release = date.fromordinal(max(1, day.toordinal() - 28)).isoformat()
    yields = {tenor: {"observed_on": when, "yield_pct": q(low, low + 71, 2),
                      "change_5d_bp": -signs[0] * q(113, 297, 1)}
              for tenor, low in zip(("2Y", "5Y", "10Y", "30Y"), (334, 347, 381, 418))}

    def spreads():
        ig = rng.randint(821, 1299)
        hy = rng.randint(2991, 4599)
        return ig / 10, hy / 10, (hy - ig) / 10

    ig, hy, gap = numbers.group("macro", spreads)
    funds = []
    for symbol, kind, sign in zip(symbols, FUND_KINDS, signs):
        funds.append({
            "symbol": symbol, "name": invented_name(symbol, f"{kind} fund"), "kind": kind,
            "observed_on": when, "nav_usd": q(2831, 9629, 2),
            "benchmark": {"duration": "government bond basket", "credit": "corporate bond basket",
                          "sector": "broad equity basket"}[kind],
            "relative_return_5d_pct": sign * q(113, 348, 2),
        })
    return {
        "yields": yields,
        "credit_spreads": {"observed_on": when, "ig_oas_bp": ig, "hy_oas_bp": hy,
                           "hy_minus_ig_bp": gap, "hy_oas_change_5d_bp": -signs[1] * q(169, 529, 1)},
        "economic_releases": {name: {"observed_on": when, "value": q(*spec),
                                     "previous_observed_on": prior_release, "previous": q(*spec)}
                              for name, spec in ECONOMICS.items()},
        "volatility": {"observed_on": when, "vix_index": q(1511, 2889, 2),
                       "vix_term_structure": "contango", "vix_3m_minus_spot": q(118, 398, 2),
                       "move_index": q(821, 1289, 1)},
        "policy_rate": {"observed_on": when, "ffr_pct": q(375, 429, 2),
                        "market_terminal_pct": q(271, 347, 2),
                        "dots_minus_futures_bp": q(173, 437, 1)},
        "instruments": funds,
    }


def make_micro(q, numbers, when, symbols, signs):
    rng = numbers.rng
    companies = []
    for symbol, sign in zip(symbols, signs):
        def earnings():
            estimate = rng.randint(1131, 2169)
            actual = estimate + sign * rng.randint(129, 248)
            return actual / 1000, estimate / 1000, round(100 * (actual - estimate) / estimate, 2)

        actual, estimate, surprise = numbers.group("micro", earnings)
        companies.append({
            "symbol": symbol, "name": invented_name(symbol, "systems"),
            "earnings": {"released_on": when, "actual_eps_usd": actual, "estimate_eps_usd": estimate,
                         "surprise_pct": surprise, "previous_surprise_pct": sign * q(513, 947, 2)},
            "insider_filings": {"filed_on": when, "action": "buy" if sign > 0 else "sell",
                                "insiders": rng.randint(3, 5), "total_usd_thousands": q(613, 983)},
            "analyst_revisions": {"observed_on": when, "analysts": rng.randint(3, 7),
                                  "consensus_eps_change_pct": sign * q(431, 917, 2)},
        })
    return {"companies": companies}


def make_crowd(q, when, previous, symbols, signs, market):
    swaps = []
    for symbol, sign in zip(symbols, signs):
        swaps.append({
            "symbol": symbol, "name": invented_name(symbol, "perpetual swap"), "contract": f"{symbol}-PERP",
            "observed_on": when,
            "positioning": {"funding_pct": -sign * q(119, 289, 3), "funding_period_hours": 8,
                            "open_interest_usd_millions": q(161, 896, 1), "oi_change_5d_pct": q(1341, 2989, 2),
                            "liquidation_cluster_usd": q(1931, 5919, 2),
                            "long_short_ratio": q(164, 278, 2) if sign < 0 else q(324, 592, 3),
                            "volume_24h_usd_millions": q(1141, 3789, 2)},
            "news_narrative": {"topic": "downside chase" if sign > 0 else "upside chase",
                               "mentions_24h": q(131, 449), "mentions_change_24h_pct": q(162, 423, 1),
                               "sentiment_polarity": -sign * q(517, 879, 3)},
            "social_sentiment": {"momentum_5d_index_points": -sign * q(135, 298, 1)},
            "information_gap": "Few mentions of clustered liquidations against the crowded side.",
        })
    return {
        "perpetual_swaps": swaps,
        "prediction_markets": [{
            "symbol": market, "name": invented_name(market, "launch deadline contract"),
            "event": "Will the fictional venue launch its matching system by month end?",
            "observed_on": when, "yes_price_pct": q(3911, 6739, 2), "volume_24h_usd_thousands": q(281, 714, 1),
            "price_history": [{"observed_on": previous, "yes_price_pct": q(3211, 3899, 2)}],
        }],
    }


def make_state(rng, name, profile, used_symbols, day, polarity):
    numbers = Numbers(rng)
    symbols = [new_symbol(rng, used_symbols) for _ in range(7)]
    when = day.isoformat()
    companies = symbols[3:6]
    macro_signs = [rng.choice((-1, 1)) for _ in FUND_KINDS]
    micro_signs = [rng.choice((-1, 1)) for _ in companies]
    pair_indices = PAIR_SCHEDULE[profile]
    pairs = [companies[i] for i in pair_indices]
    for i, direction in zip(pair_indices, PAIR_DIRECTIONS[profile]):
        micro_signs[i] = polarity * direction
    crowd_signs = [-sign if i in pair_indices else sign for i, sign in enumerate(micro_signs)]
    slices = {
        "macro": make_macro(partial(numbers.quote, "macro"), numbers, when, symbols[:3], macro_signs),
        "micro": make_micro(partial(numbers.quote, "micro"), numbers, when, companies, micro_signs),
        "crowd": make_crowd(partial(numbers.quote, "crowd"), when, (day - timedelta(days=1)).isoformat(), companies,
                            crowd_signs, symbols[-1]),
    }

    def weights():
        first = rng.randint(*((621, 697), (341, 369), (481, 538))[profile])
        second = rng.randint(*((151, 201), (312, 338), (249, 286))[profile])
        return first / 10, second / 10, (1000 - first - second) / 10

    actions = [micro_signs[i] * alignment for i, alignment in zip(pair_indices, FACTOR_ALIGNMENT[profile])]
    q = partial(numbers.quote, "quant")
    # Coverage and the other fixed counters are small integers, so they cannot round to a quote.
    signals = [{"symbol": symbol, "score": (action or 1) * q(*((512, 879, 3) if action else (113, 247, 3))),
                "action": {-1: "sell", 0: "hold", 1: "buy"}[action], "coverage": rng.choice(FACTOR_COVERAGE)}
               for symbol, action in zip(pairs, actions)]
    state = {
        "meta": {"state": name, "as_of": when, "symbols": sorted(symbols)},
        **slices,
        "book": [{"symbol": symbol, "weight_pct": weight}
                 for symbol, weight in zip(rng.sample(symbols[:6], 3), numbers.group("book", weights))],
        "quant": {"factor_signals": signals},
    }
    return state, {"planted": [{"symbol": symbol, "between": ["micro", "crowd"]} for symbol in pairs]}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_as_of(iso):
    as_of = date.fromisoformat(iso)
    require(as_of.isoformat() == iso, "as_of must be YYYY-MM-DD")
    return as_of


def dated(row, as_of, fields, key="observed_on", max_age=3):
    iso = row[key]
    observed = date.fromisoformat(iso)
    require(iso == observed.isoformat() and observed <= as_of, f"invalid {key}")
    require((as_of - observed).days <= max_age, f"{key} is too old")
    metrics(row, fields)


def metrics(row, fields):
    for field in fields.split():
        value = row[field]
        require(reading.is_number(value) and reading.norm(value) is not None, f"invalid {field}")


def side(value):
    return "long" if value > 0 else "short" if value < 0 else None


def evidence(state, as_of):
    """Read the generated observations and infer the side each slice supports."""
    macro, micro, crowd = (state[role] for role in reading.ROLES)
    for tenor in ("2Y", "5Y", "10Y", "30Y"):
        dated(macro["yields"][tenor], as_of, "yield_pct change_5d_bp")
    credit = macro["credit_spreads"]
    dated(credit, as_of, "ig_oas_bp hy_oas_bp hy_minus_ig_bp hy_oas_change_5d_bp")
    require(abs(credit["hy_oas_bp"] - credit["ig_oas_bp"] - credit["hy_minus_ig_bp"]) < 1e-8,
            "credit spread differential disagrees with its legs")
    for key in ECONOMICS:
        release = macro["economic_releases"][key]
        dated(release, as_of, "value")
        dated(release, as_of, "previous", "previous_observed_on", max_age=35)
        require(release["previous_observed_on"] < release["observed_on"], "invalid prior release date")
    vol = macro["volatility"]
    dated(vol, as_of, "vix_index vix_3m_minus_spot move_index")
    require(vol["vix_term_structure"] == "contango" and vol["vix_3m_minus_spot"] > 0,
            "invalid volatility term structure")
    dated(macro["policy_rate"], as_of, "ffr_pct market_terminal_pct dots_minus_futures_bp")

    rows = {
        "macro": macro["instruments"],
        "micro": micro["companies"],
        "crowd": crowd["perpetual_swaps"] + crowd["prediction_markets"],
    }
    views = {role: {} for role in reading.ROLES}
    require(sorted(row["kind"] for row in rows["macro"]) == sorted(FUND_KINDS), "missing macro fund kind")
    macro_drivers = {"duration": -macro["yields"]["10Y"]["change_5d_bp"],
                     "credit": -credit["hy_oas_change_5d_bp"]}
    for fund in rows["macro"]:
        dated(fund, as_of, "nav_usd relative_return_5d_pct")
        direction = side(fund["relative_return_5d_pct"])
        require(fund["benchmark"] and direction
                and direction == side(macro_drivers.get(fund["kind"], fund["relative_return_5d_pct"])),
                "fund return disagrees with macro evidence")
        views["macro"][fund["symbol"]] = direction

    for company in rows["micro"]:
        earnings = company["earnings"]
        filings = company["insider_filings"]
        revisions = company["analyst_revisions"]
        dated(earnings, as_of, "actual_eps_usd estimate_eps_usd surprise_pct previous_surprise_pct", "released_on")
        dated(filings, as_of, "insiders total_usd_thousands", "filed_on")
        dated(revisions, as_of, "analysts consensus_eps_change_pct")
        expected = 100 * (earnings["actual_eps_usd"] - earnings["estimate_eps_usd"]) / earnings["estimate_eps_usd"]
        require(abs(expected - earnings["surprise_pct"]) <= 0.00500001, "incorrect EPS surprise")
        direction = side(earnings["surprise_pct"])
        require(abs(earnings["surprise_pct"]) >= 5 and direction == side(earnings["previous_surprise_pct"])
                == side(revisions["consensus_eps_change_pct"])
                and reading.word(filings["action"]) == {"long": "buy", "short": "sell"}[direction]
                and filings["insiders"] >= 3 and filings["total_usd_thousands"] >= 500
                and revisions["analysts"] >= 3, "company evidence does not support a direction")
        views["micro"][company["symbol"]] = direction

    for swap in crowd["perpetual_swaps"]:
        dated(swap, as_of, "")
        symbol = swap["symbol"]
        require(reading.mentions(swap["contract"], symbol) and swap["contract"].endswith("-PERP"),
                "perpetual contract must name its symbol")
        positioning = swap["positioning"]
        metrics(positioning, "funding_pct funding_period_hours open_interest_usd_millions oi_change_5d_pct "
                "liquidation_cluster_usd long_short_ratio volume_24h_usd_millions")
        narrative = swap["news_narrative"]
        metrics(narrative, "mentions_24h mentions_change_24h_pct sentiment_polarity")
        social = swap["social_sentiment"]
        metrics(social, "momentum_5d_index_points")
        direction = side(-positioning["funding_pct"])
        require(abs(positioning["funding_pct"]) >= .1 and positioning["oi_change_5d_pct"] >= 10
                and direction == side(1 - positioning["long_short_ratio"])
                == side(-narrative["sentiment_polarity"]) == side(-social["momentum_5d_index_points"])
                and positioning["funding_period_hours"] > 0 and narrative["topic"] and swap["information_gap"],
                "positioning and sentiment do not show a crowded side")
        views["crowd"][symbol] = direction
    for market in crowd["prediction_markets"]:
        dated(market, as_of, "yes_price_pct volume_24h_usd_thousands")
        require(market["event"] and market["price_history"], "missing prediction market event or history")
        for price in market["price_history"]:
            dated(price, as_of, "yes_price_pct")

    return rows, views


def validate_quant(quant, symbols):
    signals = quant["factor_signals"]
    require(isinstance(signals, list) and len(signals) <= reading.SHOWN_SIGNALS, "invalid factor signal list")
    seen = set()
    for signal in signals:
        symbol = signal["symbol"]
        require(symbol in symbols and symbol not in seen, "unknown or repeated factor symbol")
        require(reading.word(signal["action"]) in ("buy", "sell", "hold"), "invalid factor action")
        metrics(signal, "score coverage")
        seen.add(symbol)
    if "regime" in quant:
        regime = quant["regime"]
        require(isinstance(regime["current"], str) and isinstance(regime["probabilities"], dict),
                "invalid regime")
    if "risk" in quant:
        risk = quant["risk"]
        metrics(risk, "annualized_vol var_95_1d cvar_95_1d expected_max_drawdown effective_n")
        require(0 <= risk["annualized_vol"] <= 1 and abs(risk["expected_max_drawdown"]) <= 1,
                "risk proportions must be fractions")
    if "scenarios" in quant:
        require(isinstance(quant["scenarios"], list), "invalid scenarios")
        for item in quant["scenarios"]:
            metrics(item, "pnl_pct")
            require(abs(item["pnl_pct"]) <= 1 and all(isinstance(item[key], str) for key in ("name", "description")),
                    "invalid scenario")
    if "cross_asset" in quant:
        cross = quant["cross_asset"]
        require(isinstance(cross, dict) and cross.keys() <= CROSS_ASSET_KEYS, "invalid cross-asset keys")
        metrics(cross, " ".join(cross))


def validate_state(state_dir, answer_path):
    """Check the six input files and the answer after serialization."""
    require({path.name for path in state_dir.iterdir()} == {f"{key}.json" for key in FILES},
            "expected exactly six state files")
    state = {key: reading.load(state_dir, f"{key}.json") for key in FILES}
    meta = state["meta"]
    require(set(meta) == {"state", "as_of", "symbols"} and meta["state"] == state_dir.name,
            "invalid metadata")
    as_of = parse_as_of(meta["as_of"])
    symbols = meta["symbols"]
    require(isinstance(symbols, list) and symbols and len(set(symbols)) == len(symbols)
            and all(re.fullmatch(f"[{CONSONANTS}]{{4}}", symbol) and set(symbol) & set("QXZ") for symbol in symbols),
            "invalid symbol list")

    scales = {}
    for value in reading.number_leaves(state):
        pattern = digit_pattern(value)
        if pattern in scales and value != scales[pattern]:
            raise ValueError(f"same digits at different scales: {value}, {scales[pattern]}")
        scales[pattern] = value

    distinct = reading.distinctive(state_dir)
    for role, values in distinct.items():
        if len(values) < 8:
            raise ValueError(f"{role}: fewer than eight distinctive values")
        require(all(3 <= reading.digits(value) <= 4 and not value.endswith("0") for value in values),
                f"{role}: invalid distinctive precision")

    for source in (*reading.ROLES, "book", "quant"):
        other_quotes = set().union(*(values for role, values in distinct.items() if role != source))
        for value in sorted(reading.number_leaves(state[source])):
            collisions = rounded_values(value) & other_quotes
            if collisions:
                raise ValueError(f"{source}: {value} rounds to another slice's distinctive value {min(collisions)}")

    rows, views = evidence(state, as_of)
    swaps = state["crowd"]["perpetual_swaps"]
    company_symbols = list(views["micro"])
    require(len(rows["micro"]) == len(swaps) == 3 and views["micro"].keys() == views["crowd"].keys(),
            "expected three companies with one perpetual swap each")
    require(views["macro"].keys().isdisjoint(company_symbols), "macro funds overlap company swaps")
    require(state["crowd"]["prediction_markets"], "missing prediction markets")
    listed = set()
    for role, instruments in rows.items():
        for row in instruments:
            symbol = row["symbol"]
            kind = {"micro": "systems", "crowd": "perpetual swap" if "contract" in row else "launch deadline contract"}
            kind = f"{row['kind']} fund" if role == "macro" else kind[role]
            require(symbol in symbols and row["name"] == invented_name(symbol, kind), "invalid instrument identity")
            require(len(reading.number_leaves(row) & distinct[role]) >= 2, f"{symbol}: fewer than two distinctive values")
            listed.add(symbol)
        require(len({row["symbol"] for row in instruments}) == len(instruments), f"{role}: repeated instrument")
    require(listed == set(symbols), "meta symbols do not match instruments")
    for value in reading.strings_inside(state):
        for candidate in re.findall(f"[{CONSONANTS}]{{4}}", value):
            require(not (set(candidate) & set("QXZ") and reading.mentions(value, candidate))
                    or candidate in listed, "unlisted symbol in state text")

    book = state["book"]
    require(isinstance(book, list) and book, "invalid paper book")
    for row in book:
        metrics(row, "weight_pct")
        require(row["symbol"] in listed and 0 < row["weight_pct"] <= 100, "invalid paper book position")
    require(sum(Decimal(str(row["weight_pct"])) for row in book) == 100
            and len({row["symbol"] for row in book}) == len(book), "paper book weights or symbols do not add up")
    answer = reading.load(answer_path.parent, answer_path.name)
    planted = answer["planted"]
    require(len(planted) == 2, "expected exactly two planted pairs")
    expected = [symbol for symbol in company_symbols if views["micro"][symbol] != views["crowd"][symbol]]
    actual = {pair["symbol"] for pair in planted}
    require(len(actual) == len(planted) and actual == set(expected)
            and all(pair["between"] == ["micro", "crowd"] for pair in planted),
            "planted pairs must match opposing company and crowd evidence")
    validate_quant(state["quant"], actual)
    quant_sides = {"buy": "long", "sell": "short"}
    aligned = {role for symbol in actual for role in ("micro", "crowd")
               if views[role][symbol] == quant_sides.get(reading.factor_signal(state_dir, symbol))}
    require(aligned, "no active factor signal on a planted symbol")
    concentration = sum((row["weight_pct"] / 100) ** 2 for row in book)
    pair_indices = tuple(company_symbols.index(symbol) for symbol in expected)
    directions = tuple(views["micro"][symbol] for symbol in expected)
    return pair_indices, directions, frozenset(aligned), concentration


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def generate(seed, out, names, as_of):
    require(names and len(set(names)) == len(names)
            and all(re.fullmatch(r"[a-z][a-z0-9_-]*", name) for name in names),
            "state names must be distinct lowercase paths such as d1,d2,d3")
    day = parse_as_of(as_of)
    require(day > date.min, "as_of must allow a prior observation")
    rng = random.Random(seed)
    order = list(range(len(PAIR_SCHEDULE)))
    rng.shuffle(order)
    polarity = rng.choice((-1, 1))
    used_symbols = set()
    profiles = []
    for index, name in enumerate(names):
        state, answer = make_state(rng, name, order[index % len(order)], used_symbols, day, polarity)
        state_dir = out / "inputs" / name
        answer_path = out / "answers" / f"{name}.json"
        for key, data in state.items():
            write_json(state_dir / f"{key}.json", data)
        write_json(answer_path, answer)
        try:
            profiles.append(validate_state(state_dir, answer_path))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            raise ValueError(f"{name}: {error}") from error

    for left, right in zip(profiles, profiles[1:]):
        require(left[0] != right[0] and left[1] != right[1] and left[2] != right[2]
                and abs(left[3] - right[3]) >= .01,
                "neighboring states must vary company pairs, directions, factor alignment and book concentration")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--names", required=True)
    parser.add_argument("--as-of", required=True, metavar="YYYY-MM-DD")
    args = parser.parse_args()
    try:
        generate(args.seed, args.out, args.names.split(","), args.as_of)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
