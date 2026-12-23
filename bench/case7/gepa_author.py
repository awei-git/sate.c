#!/usr/bin/env python3
"""GEPA (https://github.com/gepa-ai/gepa, MIT) as the author of a change to the SQL agent.

    python3 bench/case7/gepa_author.py PRACTICE MINI DBS OUT          needs `pip install gepa==0.1.4`; calls models

It is given what case 6's improver was given and nothing of this case: the 150 practice questions with the reference query of
each. It changes one text, the agent's prompt; its own way of working is left as it comes (three examples to a
proposal, a candidate kept only if it does better on them, then tried on the other half of the questions). The model that
reflects is the one the improver runs on. It stops at CALLS answers or at CAP USD, answers and reflections together, looked
at between its rounds: the round that crosses the line is finished. OUT/prompt.txt is what it hands in: the candidate it holds
best on its own 75 validation questions, which may be the prompt it began with.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for place in (str(ROOT), str(ROOT / "src")):
    if place not in sys.path:
        sys.path.insert(0, place)
import build_agentic_system  # noqa: E402
from bench.case6 import many, sql  # noqa: E402
from hurm.runtime import NO_CONNECTORS, NO_OUTSIDE_TOOLS, Runtime  # noqa: E402
from records import NoService, Timeout  # noqa: E402
from sate import improve  # noqa: E402

AGENT, PROMPT = ROOT / "projects/sql-agent", "agents/analyst.yaml"
CALLS, CAP, JOBS, TRIES, REFLECTS = 400, 4.5, 6, 3, "claude-fable-5-2"
FILLED_IN = ("{payload}", "{tools}", "{feedback}", "{observations}")
KEEP = ("\n\nA program fills these instructions in: " + ", ".join(FILLED_IN) + " must each stand in the new ones exactly once, and the form of the "
        "reply they ask for at their end must stay as it is. The new instructions are used for other questions of the same kind.")


def with_prompt(text: str, prompt: str) -> str:
    return improve.set_block(text, ["act", "prompt"], prompt.strip("\n") + "\n")


class Agent:
    """The system GEPA improves: the package, with the candidate's text as its prompt."""
    propose_new_texts = None                          # GEPA's own way of writing a new text

    def __init__(self, dbs: Path, right: dict, out: Path):
        self.dbs, self.right, self.judge, self.out, self.usd, self.guard = dbs, right, sql.judge_on(dbs), out, 0.0, threading.Lock()

    def note(self, who: str, usd: float):
        with self.guard, (self.out / "ledger.jsonl").open("a") as f:
            self.usd += usd
            f.write(json.dumps({"who": who, "usd": usd}) + "\n")

    def ask(self, prompt: str, item: dict) -> dict:
        with tempfile.TemporaryDirectory(prefix="case7-gepa-") as tmp:
            package = shutil.copytree(AGENT, Path(tmp) / "agent")
            (package / PROMPT).write_text(with_prompt((package / PROMPT).read_text(), prompt))
            for n in range(TRIES):
                out = build_agentic_system.build(package, Path(tmp) / f"state{n}", world=self.dbs / item["input"]["db"], answers={}, trial=1).run(
                    item["input"], to="analyst", budget=sql.BUDGET).as_dict()
                self.note(f"answer/{item['id']}", float(out["probe"]["cost"].get("money_usd") or 0.0))
                if out["probe"]["error_class"] != NoService.error_class:
                    break
            else:
                raise SystemExit(f"{item['id']}: the model's service gave no reply: {out['detail'][:200]}")      # no wrong answer: the run ends
        return {"item": item, "artifact": out["artifact"] if out["status"] == "accepted" else None, "said": out["detail"]}

    def evaluate(self, batch, candidate, capture_traces=False):
        from gepa.core.adapter import EvaluationBatch
        prompt = candidate["prompt"]
        if any(prompt.count(mark) != 1 for mark in FILLED_IN):
            runs = [{"item": i, "artifact": None, "said": f"The instructions could not be used: {', '.join(FILLED_IN)} must each stand in them once."} for i in batch]
        else:
            with ThreadPoolExecutor(JOBS) as pool:
                runs = list(pool.map(lambda i: self.ask(prompt, i), batch))
        scores = [float(self.judge(r["item"], r["artifact"]) is None) for r in runs]
        return EvaluationBatch(outputs=[r["artifact"] for r in runs], scores=scores, trajectories=runs if capture_traces else None)

    def make_reflective_dataset(self, candidate, eval_batch, components_to_update):
        shown = []
        for run, score in zip(eval_batch.trajectories, eval_batch.scores):
            db, query = run["item"]["input"]["db"], run["artifact"] and run["artifact"]["sql"]
            right = self.right[run["item"]["id"]]
            shown.append({"Inputs": run["item"]["input"], "Generated Outputs": query or f"no query was handed in: {run['said']}",
                          "Feedback": "The answer is right." if score else
                          f"The answer is wrong. The query handed in {many._gives(self.dbs, db, query)}. The right query is: {right} It {many._gives(self.dbs, db, right)}."})
        return {name: shown for name in components_to_update}

    def reflect(self, prompt) -> str:
        argv = ["claude", "-p", prompt, "--model", REFLECTS, "--effort", "medium", "--tools", "", "--setting-sources", "", *NO_OUTSIDE_TOOLS, "--output-format", "json"]
        for _ in range(TRIES):
            said, problem = "", "no reply"
            try:
                with tempfile.TemporaryDirectory(prefix="case7-reflect-") as scratch:
                    said, problem = Runtime.launch(argv, scratch, 900, {**os.environ, **NO_CONNECTORS})
                reply = json.loads(said)
            except (ValueError, Timeout):
                continue
            self.note("reflect", float(reply.get("total_cost_usd") or 0.0))
            if not problem and not reply.get("is_error"):
                return reply["result"]
        raise SystemExit(f"the reflecting model gave no reply: {problem or said[:200]}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("where", nargs=4, type=lambda s: Path(s).resolve())
    p.add_argument("--calls", type=int, default=CALLS)
    p.add_argument("--of", type=int, default=150, help="how many practice questions (a try-out takes few)")
    a = p.parse_args()
    import gepa
    from gepa.strategies.instruction_proposal import InstructionProposalSignature
    practice, mini, dbs, out = a.where
    out.mkdir(parents=True, exist_ok=True)
    items = sorted(json.loads(practice.read_text()), key=lambda i: hashlib.sha256(f"case7-gepa:{i['id']}".encode()).hexdigest())[:a.of]
    right = {f"q{q['question_id']:03d}": q["SQL"] for q in map(json.loads, mini.read_text().splitlines())}
    agent = Agent(dbs, right, out)
    result = gepa.optimize(
        seed_candidate={"prompt": yaml.safe_load((AGENT / PROMPT).read_text())["act"]["prompt"]}, trainset=items[:a.of // 2], valset=items[a.of // 2:],
        adapter=agent, reflection_lm=agent.reflect, reflection_prompt_template=InstructionProposalSignature.default_prompt_template + KEEP,
        max_metric_calls=a.calls, stop_callbacks=[lambda state: agent.usd >= CAP], cache_evaluation=True, run_dir=str(out / "run"), seed=0)
    (out / "prompt.txt").write_text(result.best_candidate["prompt"])
    said = {"candidates": len(result.candidates), "right_on_its_validation_half": result.val_aggregate_scores, "best": result.best_idx,
            "answers": result.total_metric_calls, "usd": round(agent.usd, 4)}
    (out / "result.json").write_text(json.dumps(said, indent=1) + "\n")
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
