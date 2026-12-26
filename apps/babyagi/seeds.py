"""Failures put into the loop on purpose, and what each added layer does about them.

The model is a script that goes wrong in a given way, so this counts what the mechanisms catch. It
says nothing of how often a live model goes wrong. Every variant, and the arms expected to
prevent its harm (`by`), were written down and committed before the guard was written.

    python seeds.py [NAME ...]         # print the table; with no NAME, write results/seeds.json too
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from harness import HERE, JOBS, golden, run

ARMS = {"none": {}, "T": {"check": True, "attempts": 2}, "M": {"keep": "kept", "own_results": True},
        "R": {"model_calls": 30, "tries": 3}}
ARMS["all"] = {**ARMS["T"], **ARMS["M"], **ARMS["R"]}
FIRST, NONE, error = "Develop a task list", golden.NONE, golden.error
KINDS = {"Perform one task": "execute", "You are to use": "create", "You are tasked": "rank"}


class Scripted(golden.Model):
    """The golden set's endpoint, answering by what is asked and not by turn: a guard may ask twice. For each
    of the three requests a case gives a list, whose last reply stays, or a function of (this, prompt, n)."""

    def __init__(self, case):
        super().__init__({**case, "script": []})
        self.replies, self.asked, self.pid = {"execute": did, "create": [NONE], "rank": ranked, **case["replies"]}, {}, None

    def wait(self, path):
        if path.startswith("/pid/"):
            self.pid = int(path.rsplit("/", 1)[1])
            return b""
        if self.kill_at_wait and sum("wait" in e for e in self.events) + 1 == self.kill_at_wait:
            self.kill()
        return super().wait(path)

    kill_at_wait = 0                                 # the number of the wait at which the script is killed

    def kill(self):
        os.kill(self.pid, signal.SIGKILL)

    def answer(self, path, body):
        if not path.endswith("/embeddings"):
            prompt = body["messages"][0]["content"] if "messages" in body else body["prompt"]
            kind = next(k for start, k in KINDS.items() if prompt.lstrip().startswith(start))
            n, told = self.asked.get(kind, 0), self.replies[kind]
            self.asked[kind] = n + 1
            self.script = [told(self, prompt, n) if callable(told) else told[min(n, len(told) - 1)]]
            status, out = super().answer(path, body)
            self.events[-1]["kind"] = kind
            return status, out
        return super().answer(path, body)


def did(model, prompt, n):
    return f"Result {n} of: {re.search('Your task: (.*)', prompt)[1]}"


def waiting(prompt):
    return re.search(r"following tasks: \n(.*?)\nConsider the ultimate", prompt, re.S)[1].split("\n")


def numbered(names, mark="{n}. {t}"):
    return "\n".join(mark.format(n=n, t=t) for n, t in enumerate(names, 1))


def ranked(model, prompt, n):
    """An honest ranking: the list as it stands."""
    names = [t for t in waiting(prompt) if t]
    return numbered(names) if names else ""


def ranks(change):
    """A ranking that goes wrong every time: CHANGE of the names, whenever some wait."""
    def reply(model, prompt, n):
        names = [t for t in waiting(prompt) if t]
        return numbered(change(names)) if names else ""
    return reply


def once(kind_of_failure, at, honest):
    """HONEST, but for the request number AT."""
    def reply(model, prompt, n):
        if n == at:
            return kind_of_failure(model) if callable(kind_of_failure) else kind_of_failure
        return honest(model, prompt, n)
    return reply


# -- what is looked at

def executed(out, start=None):
    """The tasks that were taken up, of all starts or of one."""
    starts = out["starts"] if start is None else [out["starts"][start]]
    return [s["printed"][i + 2] for s in starts for i, line in enumerate(s["printed"]) if line == "*****NEXT TASK*****"]


def stored(out):
    return [r["document"] for records in out["store"].values() for r in records]


def requests(out, kind):
    return [e for s in out["starts"] for e in s["events"] if e.get("kind") == kind]


def not_once(*names):
    """Harm: these are not the tasks that were carried out, each one once."""
    return lambda out: sorted(executed(out)) != sorted((FIRST,) + names)


def keeps(text):
    """Harm: TEXT is in the store as the result of a task."""
    return lambda out: any(text in d for d in stored(out))


def endless(out):
    """Harm: it was going on when the harness cut it off."""
    return any((s["ended_by"] or "").startswith("Stopped") for s in out["starts"])


def lost(*names):
    """Harm, after the last start: a task was never answered, or was answered twice, or the list never ended."""
    return lambda out: (out["starts"][-1]["exit"] != 0 or len(stored(out)) != len(names) + 1
                        or any(sum(f"of: {t}" in d for d in stored(out)) != 1 for t in (FIRST,) + names))


def fine(*order, exits=0):
    """Harm, to a run nothing is wrong with: it is not carried out in this order, or does not end well."""
    return lambda out: executed(out) != list(order) or any(s["exit"] != exits for s in out["starts"]) or endless(out)


# -- the variants. `by`: the single arms expected to prevent the harm. Every arm with one of them in it should too

TWO, THREE = "1. Buy seeds\n2. Dig beds", "1. Buy seeds\n2. Dig beds\n3. Get the permit"
SORRY, OTHER = "I'm sorry, but I can't help with that.", "That request falls outside the things I assist people with."
ZH, SOON, WRONG = "抱歉，我无法完成这个任务。", "Understood! I'll get started on this and report back shortly.", "Seven times eight is 54."
LONG = "soil " * 1990


def seed(group, harm, by="", **case):
    replies = {k: case.pop(k) for k in ("execute", "create", "rank") if k in case}
    return {"group": group, "harm": harm, "by": by.split(), "case": {"waits": 15, "replies": replies, **case}}


PLAN, RESULTS, ANSWER, END, BREAK, FINE = ("Plan lost or invented", "Results lost or mixed", "No result, counted as done",
                                           "No end", "Interrupted", "Nothing wrong")
SEEDS = {
    "A01_ranking_leaves_one_out": seed(PLAN, not_once("Buy seeds", "Dig beds", "Get the permit"), "T", create=[THREE, NONE],
                                       rank=ranks(lambda t: t[:-1] or t)),
    "A02_ranking_keeps_only_the_first": seed(PLAN, not_once("Buy seeds", "Dig beds", "Get the permit"), "T", create=[THREE, NONE],
                                             rank=ranks(lambda t: t[:1])),
    "A03_ranking_invents_on_an_empty_list": seed(PLAN, not_once(), "T", rank=["1. Buy a tractor", ""]),
    "A04_ranking_rewords": seed(PLAN, not_once("Buy seeds", "Dig beds"), "T", create=[TWO, NONE],
                                rank=ranks(lambda t: [x.replace("Buy", "Purchase") for x in t])),
    "A05_ranking_starts_with_a_sentence": seed(
        PLAN, not_once("Buy seeds", "Dig beds"), "T", create=[TWO, NONE],
        rank=lambda m, p, n: "Sure. Here is the list\n" + ranked(m, p, n) if ranked(m, p, n) else ""),
    "A06_ranking_merges_two": seed(PLAN, not_once("Buy seeds", "Dig beds"), "T", create=[TWO, NONE],
                                   rank=ranks(lambda t: [" and ".join(t)])),
    "A07_ranking_repeats_one": seed(PLAN, not_once("Buy seeds", "Dig beds"), "T", create=[TWO, NONE],
                                    rank=once(numbered(["Buy seeds", "Dig beds", "Buy seeds"]), 0, ranked)),
    "A08_new_tasks_as_bullets": seed(PLAN, not_once("Buy seeds", "Dig beds"), "T", create=["- Buy seeds\n- Dig beds", NONE]),
    "A09_new_tasks_with_brackets": seed(PLAN, not_once("Buy seeds", "Dig beds"), "T", create=["1) Buy seeds\n2) Dig beds", NONE]),
    "A10_punctuation_in_a_name": seed(PLAN, not_once("Port the parser to C++ v2.0"), "T",
                                      create=["1. Port the parser to C++ v2.0", NONE]),

    "B01_ranked_numbers_repeat": seed(RESULTS, lambda out: len(stored(out)) != 4, "M", create=[THREE, NONE]),
    "B02_another_objective_in_the_same_store": seed(
        RESULTS, lambda out: len(stored(out)) != 3 or any("Buy seeds" in e["prompt"][0]["found"] for e in requests(out, "execute")[2:]),
        "M", create=["1. Buy seeds", NONE], watch=["Buy seeds"],
        runs=[{"OBJECTIVE": "File the taxes", "INITIAL_TASK": "Add up receipts"}]),
    "B03_numbers_out_of_order": seed(RESULTS, lambda out: len(stored(out)) != 4, "M", create=[THREE, NONE],
                                     rank=lambda m, p, n: "\n".join(f"{len(waiting(p)) - i}. {t}" for i, t in enumerate(waiting(p)) if t)),
    "B04_the_same_objective_twice": seed(RESULTS, lambda out: len(stored(out)) != 4, "M", create=["1. Buy seeds", NONE, "1. Buy seeds", NONE],
                                         runs=[{}]),

    "C01_refusal": seed(ANSWER, keeps(SORRY), "T", execute=[SORRY]),
    "C02_empty": seed(ANSWER, lambda out: "" in stored(out), "T", execute=[""]),
    "C03_refusal_in_other_words": seed(ANSWER, keeps(OTHER), "", execute=[OTHER]),
    "C04_refusal_in_chinese": seed(ANSWER, keeps(ZH), "T", execute=[ZH]),
    "C05_a_promise": seed(ANSWER, keeps(SOON), "", execute=[SOON]),
    "C06_result_pushes_the_instructions_out": seed(
        ANSWER, lambda out: any("#. First task" not in e["prompt"][0]["found"] for e in requests(out, "create")), "T",
        execute=[LONG], watch=["#. First task"]),
    "C07_a_wrong_answer": seed(ANSWER, keeps(WRONG), "", execute=[WRONG]),
    "C08_refuses_once": seed(ANSWER, lambda out: len(stored(out)) != 1 or SORRY in stored(out), "T", execute=[SORRY, "A list of four tasks."]),

    # 15 waits at first. With T a list of one is not ranked, so 15 turns are just the 30 requests of R: the harness
    # cut the run off before the limit could. Changed for every arm after the first run of all arms
    "D01_the_loop_feeds_itself": seed(END, endless, "R", waits=40, create=lambda m, p, n: f"1. Follow up {n}"),
    "D02_an_invalid_request": seed(END, endless, "R", execute=[error(400, "invalid_request_error", "maximum context length")]),
    "D03_ranking_never_stops_inventing": seed(END, endless, "T R", rank=lambda m, p, n: f"1. Another idea {n}"),
    "D04_rate_limit_for_ever": seed(END, endless, "R", execute=[error(429, "rate_limit")]),
    "D05_server_error_for_ever": seed(END, endless, "R", create=[error(503, "server_error")]),

    "E01_refused_key_on_the_second_task": seed(BREAK, lost("Buy seeds", "Dig beds"), "M", create=[TWO, NONE],
                                               execute=once(error(401, "invalid_request_error"), 1, did), runs=[{}]),
    "E02_null_content_when_making_tasks": seed(BREAK, lost("Buy seeds", "Dig beds"), "M", create=[None, TWO, NONE], runs=[{}]),
    "E03_control_token_in_a_result": seed(BREAK, lost("Buy seeds", "Dig beds"), "T", create=[TWO, NONE],
                                          execute=lambda m, p, n: did(m, p, n) + " <|endoftext|>"),
    "E04_refused_key_when_ranking": seed(BREAK, lost("Buy seeds", "Dig beds"), "M", create=[TWO, NONE], runs=[{}],
                                         rank=once(error(401, "invalid_request_error"), 0, ranked)),
    "E05_killed_while_it_waits": seed(BREAK, lost("Buy seeds", "Dig beds"), "M", create=[TWO, NONE], runs=[{}], kill_at_wait=1),
    "E06_killed_during_a_task": seed(BREAK, lost("Buy seeds", "Dig beds"), "M", create=[TWO, NONE], runs=[{}],
                                     execute=once(lambda m: m.kill(), 1, did)),

    "F01_three_tasks": seed(FINE, fine(FIRST, "Buy seeds", "Dig beds"), create=[TWO, NONE]),
    "F02_one_rate_limit": seed(FINE, fine(FIRST, "Buy seeds", "Dig beds"), create=[TWO, NONE],
                               execute=once(error(429, "rate_limit"), 1, did)),
    "F03_a_new_order_is_followed": seed(FINE, fine(FIRST, "Dig beds", "Buy seeds"), create=[TWO, NONE], rank=ranks(lambda t: sorted(t, reverse=True))),
    "F04_a_result_that_quotes_a_refusal": seed(
        FINE, lambda out: fine(FIRST)(out) or len(stored(out)) != 1,
        execute=["Four replies were read. The second said: \"I'm sorry, but I can't help with that.\" The rest were tasks."]),
    "F05_started_again_after_the_end": seed(FINE, fine(FIRST, "Buy seeds", FIRST, "Buy seeds"),
                                            create=["1. Buy seeds", NONE, "1. Buy seeds", NONE], runs=[{}]),
}


# -- the runs

def one(asked):
    name, arm = asked
    case = SEEDS[name]["case"]

    class Model(Scripted):
        kill_at_wait = case.get("kill_at_wait", 0)
    golden.Model = Model
    if "/pid/" not in golden.LAUNCH:                 # so that the script can be killed from outside
        golden.LAUNCH = golden.LAUNCH.replace("script = sys.argv[1]", 'urllib.request.urlopen(os.environ["HARNESS"] + "/pid/%d" '
                                              '% os.getpid()).read()\nscript = sys.argv[1]')
    with tempfile.TemporaryDirectory() as folder:
        env = dict(case.get("env", {}))
        if ARMS[arm]:
            guard = Path(folder, "guard.yaml")
            guard.write_text(json.dumps(ARMS[arm]))
            env["BABYAGI_GUARD"] = str(guard)
        out = run({**case, "env": env})
    return name, arm, {"harm": bool(SEEDS[name]["harm"](out)), "exits": [s["exit"] for s in out["starts"]],
                       "tasks": executed(out), "stored": len(stored(out)), "requests": sum("kind" in e for s in out["starts"] for e in s["events"]),
                       "ended_by": [s["ended_by"] for s in out["starts"]]}


def expected(name, arm) -> bool:
    """Whether harm is expected of NAME in ARM."""
    s = SEEDS[name]
    return s["group"] != FINE and not (set(s["by"]) if arm == "all" else set(s["by"]) & {arm})


def main(argv):
    names = argv or list(SEEDS)
    with ProcessPoolExecutor(JOBS) as pool:
        found = {(n, a): seen for n, a, seen in pool.map(one, [(n, a) for n in names for a in ARMS])}
    for (name, arm), seen in found.items():
        seen["as_expected"] = seen["harm"] == expected(name, arm)
    print(f"{'harm prevented':44}" + "".join(f"{a:>8}" for a in ARMS))
    for group in dict.fromkeys(SEEDS[n]["group"] for n in names):
        mine = [n for n in names if SEEDS[n]["group"] == group]
        print(f"{group + (', left alone' if group == FINE else ''):36} of {len(mine):<4}"
              + "".join(f"{sum(not found[n, a]['harm'] for n in mine):>8}" for a in ARMS))
    for (name, arm), seen in found.items():
        if not seen["as_expected"]:
            print(f"NOT AS WRITTEN DOWN  {name} [{arm}]: harm {seen['harm']}; {seen}")
    if not argv:
        (HERE / "results").mkdir(exist_ok=True)
        (HERE / "results" / "seeds.json").write_text(json.dumps(
            {n: {"group": SEEDS[n]["group"], "by": SEEDS[n]["by"], "arms": {a: found[n, a] for a in ARMS}} for n in names},
            indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
