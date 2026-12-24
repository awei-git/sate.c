"""Columns A and B of case 3: the original program, unchanged, on one state.

    python3 bench/case3/run_original.py <state dir> --out <dir> --who A/d1-1
    python3 bench/case3/run_original.py <state dir> --out <dir> --who B/d1-1 --wrap

`original/debate.py` is imported as it is. It is given one model client that plays every role
(the original allows that) and the state's five files as its fixed data slices; what it hands to
its sink is cut down to the record of the contract. The client calls the model through
`call_model.call`, so each call is counted in the ledger.

With `--wrap` (column B) the record is put through rules 1 to 4 (`check.py`); when one of them is
not kept, the whole program is run again, three attempts at most. The record written is the first
that keeps the four rules, else the last one made.

`<dir>/record.json` is written when a run made a record; `<dir>/run.json` always:
`model_calls`, `usd`, `seconds`, `attempts`, `exit` (`record`, `no record: <why>`).
"""
import argparse
import asyncio
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "original")]

import call_model  # noqa: E402
import debate  # noqa: E402

KEYS = ("status", "failures", "round1", "round2", "synthesis")
ATTEMPTS = 3


class Client:
    """What the original asks of a model client: a name, a model, `generate`, `get_stats`."""
    name = "claude-cli"
    model = call_model.MODEL

    def __init__(self, who: str):
        self.who, self.calls, self.usd, self.stopped = who, 0, 0.0, None

    async def generate(self, prompt: str, system=None, temperature=None) -> str:
        # The command line takes no temperature: the original's 0.4, 0.3 and 0.2 are not passed on,
        # here or in any other column.
        self.calls += 1
        try:
            text, usd = await asyncio.get_running_loop().run_in_executor(
                None, lambda: call_model.call(prompt, system, who=f"{self.who}/call{self.calls}"))
        except call_model.ModelFailed as failed:
            self.usd += failed.usd
            raise
        except call_model.CapReached as stop:      # the original would take it for one failed call and go on
            self.stopped = stop
            raise
        self.usd += usd
        return text

    def get_stats(self) -> dict:
        return {"total_requests": self.calls}


def read_state(state_dir: Path) -> tuple:
    load = lambda name: json.loads((state_dir / name).read_text())  # noqa: E731
    meta = load("meta.json")
    slices = debate.StaticSlices(macro_data=load("macro.json"), micro_data=load("micro.json"),
                                 crowd_data=load("crowd.json"), book_rows=load("book.json"), quant=load("quant.json"))
    return meta, slices


def once(state_dir: Path, client: Client):
    """One run of the original. The record, or None with the reason."""
    meta, slices = read_state(state_dir)
    handed = {}

    def sink(as_of, payload, known_at):
        handed.update(payload)

    try:
        asyncio.run(debate.run_debate(slices, {client.name: client}, as_of=date.fromisoformat(meta["as_of"]),
                                      sink=sink))
    except Exception as failed:  # noqa: BLE001 - whatever stops the original is a run without a record
        if client.stopped is None:
            return None, f"{type(failed).__name__}: {str(failed)[:200]}"
    if client.stopped is not None:
        raise client.stopped
    if not handed:
        return None, "the original handed nothing to its sink"
    return {"state": meta["state"], **{key: handed.get(key) for key in KEYS}}, None


def run(state_dir: Path, who: str, wrap: bool) -> tuple:
    """(record or None, what run.json says)."""
    client, started, record, why, attempts = Client(who), time.time(), None, None, 0
    for attempts in range(1, (ATTEMPTS if wrap else 1) + 1):
        client.who = f"{who}/try{attempts}"
        made, why = once(state_dir, client)
        record = made if made is not None else record
        if not wrap:
            break
        import check  # noqa: PLC0415 - column A runs without it
        if made is not None and not any(check.rules(state_dir, made).values()):
            record = made
            break
    account = {"model_calls": client.calls, "usd": round(client.usd, 6), "seconds": round(time.time() - started, 1),
               "attempts": attempts, "exit": "record" if record is not None else f"no record: {why}"}
    return record, account


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the original program on one state (column A, or B with --wrap).")
    parser.add_argument("state", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--who", default="A", help="written to the ledger beside each call")
    parser.add_argument("--wrap", action="store_true", help="column B: rules 1 to 4, then run again, three attempts")
    args = parser.parse_args()
    if not (os.environ.get("CASE3_LEDGER") or os.environ.get("CASE3_REPLIES")):
        parser.error("set CASE3_LEDGER (a live run) or CASE3_REPLIES (recorded replies)")
    args.out.mkdir(parents=True, exist_ok=True)
    try:
        record, account = run(args.state, args.who, args.wrap)
    except call_model.CapReached as stop:
        (args.out / "run.json").write_text(json.dumps({"exit": f"stopped: {stop}"}, indent=2) + "\n")
        return 2
    if record is not None:
        (args.out / "record.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    (args.out / "run.json").write_text(json.dumps(account, indent=2) + "\n")
    return 0 if record is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())
