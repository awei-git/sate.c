#!/usr/bin/env python3
"""Questions about a repository, answered with quotes that a program looks up again.

    python3 apps/quote-checked/run.py                      replay the recorded replies: no model, no account, no cost
    python3 apps/quote-checked/run.py --live --round 2 --results DIR
                                                           ask the model, and record its replies in DIR (costs money);
                                                           what DIR already holds is not asked again

Round 1 is ten easy questions about a small library, round 2 is 24 hard ones about a larger one.

Each question is asked twice of projects/repo-qa: as the package stands, where an answer whose quotes
are not on their lines is sent back, and with that one check taken out. Every citation of both is then
looked up here, by code that is not the engine's, and the results page is written from it.

Exit 0 if no answer given with the check on holds a wrong citation, and, in a replay, if it came out
as recorded; 1 otherwise.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

if sys.version_info < (3, 12):
    sys.exit(f"run.py needs Python 3.12 or later, and this is {sys.version.split()[0]}")
try:
    import yaml
except ModuleNotFoundError:
    sys.exit("run.py needs PyYAML. Install it in a virtual environment, as the README shows")

import build_agent  # noqa: E402

PACKAGE = ROOT / "projects/repo-qa"
THE_CHECK = "quotes-are-on-their-lines"
COLUMNS = {"on": "with the check", "off": "without it"}
ROUNDS = {1: ("questions.yaml", "results"), 2: ("questions-2.yaml", "results-2")}
OUT_OF_STEPS = "no artifact within"      # how the engine says that a run was stopped before it said anything
AT_MOST_USD = 5              # a live round starts no more questions once it has cost this much
NEAR = 2                     # a quote may be this many lines from the line given, as in the package's own check


def package(folder: Path, check: str) -> Path:
    """projects/repo-qa in FOLDER, with its check on the quotes, or without that one line."""
    here = shutil.copytree(PACKAGE, folder / "repo-qa")
    if check == "off":
        agent = here / "agents/answerer.yaml"
        lines = agent.read_text().splitlines(keepends=True)
        kept = [line for line in lines if THE_CHECK not in line]
        assert len(kept) == len(lines) - 1, "projects/repo-qa no longer has the check this takes out"
        agent.write_text("".join(kept))
    return here


def ask(question: str, repo: Path, check: str, replies=None) -> dict:
    """One question to a fresh system on a copy of REPO, with every reply of the model kept."""
    with tempfile.TemporaryDirectory(prefix="quote-checked-") as tmp:
        tmp = Path(tmp)
        world = shutil.copytree(repo, tmp / "world")
        given = None if replies is None else {"answerer": list(replies)}
        system = build_agent.build(package(tmp, check), tmp / "state", world=world, replies=given, answers={})
        runtime, said = system.hurm.runtime, []
        infer = runtime.infer

        def kept(*args, **kwargs):
            said.append(infer(*args, **kwargs))
            return said[-1]
        runtime.infer = kept
        out = system.run({"question": question})
        return {"status": out.status, "artifact": out.artifact, "detail": str(out.detail or ""),
                "money_usd": out.probe.cost.get("money_usd", 0), "replies": said}


def look_up(cite, repo: Path) -> dict:
    """Whether the words quoted are where CITE says, read from the file itself."""
    if not (isinstance(cite, dict) and isinstance(cite.get("path"), str) and type(cite.get("line")) is int
            and cite["line"] > 0 and isinstance(cite.get("quote"), str) and cite["quote"].strip()):
        return {"cite": cite, "found": None, "problem": "it does not give a file, a line and a quote"}
    file = (repo / cite["path"]).resolve()
    if not file.is_relative_to(repo.resolve()) or not file.is_file():
        return {"cite": cite, "found": None, "problem": "there is no such file"}
    lines, words = file.read_text().splitlines(), " ".join(cite["quote"].split())
    first = max(1, cite["line"] - NEAR)
    if words in " ".join(" ".join(lines[first - 1:cite["line"] + NEAR]).split()):
        exact = [n for n in range(first, min(len(lines), cite["line"] + NEAR) + 1)
                 if words in " ".join(lines[n - 1].split())]
        return {"cite": cite, "found": min(exact, key=lambda n: abs(n - cite["line"])) if exact else cite["line"]}
    return {"cite": cite, "found": None, "problem": "the quote is not on that line"}


def judge(q: dict, run: dict, repo: Path) -> dict:
    """RUN beside what was written down for Q before anything was asked."""
    answer = run["artifact"] if run["status"] == "accepted" and isinstance(run["artifact"], dict) else None
    sources = answer.get("sources") if answer else []
    cites = [look_up(c, repo) for c in (sources if isinstance(sources, list) else [])]
    if q.get("unanswerable"):
        right = run["status"] == "blocked" and not run["detail"].startswith(OUT_OF_STEPS)     # it has to say so
    else:
        text = str(answer.get("answer", "")) if answer else ""
        right = bool(answer) and all(re.search(p, text, re.I) for p in q["right"]) and any(
            c["found"] and c["cite"]["path"] in q["rests_on"]["path"] for c in cites)
    return {"right": right, "given": bool(answer), "ran_out": run["detail"].startswith(OUT_OF_STEPS), "text": str(answer.get("answer", "")) if answer else run["detail"],
            "cites": cites, "wrong_cites": sum(c["found"] is None for c in cites)}


def sums(asked: list, judged: list) -> dict:
    """The numbers of one column."""
    pairs = list(zip(asked, judged))
    return {"right": sum(j["right"] for q, j in pairs if not q.get("unanswerable")),
            "answerable": sum(not q.get("unanswerable") for q in asked),
            "refused": sum(j["right"] for q, j in pairs if q.get("unanswerable")),
            "unanswerable": sum(bool(q.get("unanswerable")) for q in asked),
            "ran_out": sum(j["ran_out"] for q, j in pairs if q.get("unanswerable")),
            "citations": sum(len(j["cites"]) for j in judged), "wrong_citations": sum(j["wrong_cites"] for j in judged),
            "given": sum(j["given"] for j in judged), "misquoting": sum(bool(j["wrong_cites"]) for j in judged)}


def gain(rule: dict, totals: dict) -> tuple:
    """Whether the check has shown a gain by the rule written into the questions file, and the two differences."""
    on, off = totals["on"], totals["off"]
    fewer = off["misquoting"] - on["misquoting"]
    lost = off["right"] + off["refused"] - on["right"] - on["refused"]
    return (fewer >= rule["fewer_answers_with_a_wrong_citation"] and lost < rule["right_answers_lost_under"],
            fewer, lost)


def asked(spec: dict) -> list:
    """Every question as often as it is asked, with the name its runs are recorded under."""
    times = spec.get("times", 1)
    return [(q, q["id"] if times == 1 else f"{q['id']}.{n}") for q in spec["questions"] for n in range(1, times + 1)]


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")


def page(spec: dict, judged: dict, totals: dict, cost: dict) -> str:
    link = f"https://github.com/{spec['repo']}/blob/{spec['commit']}"
    times = spec.get("times", 1)
    often = "" if times == 1 else f", {times} times each"
    out = [f"# {len(spec['questions'])} questions about {spec['repo']}{often}", "",
           f"Written by `apps/quote-checked/run.py` from recorded replies. The code is `{spec['repo']}` at "
           f"[`{spec['commit'][:12]}`]({link}). Each link goes to the line the agent cites; the mark beside it is "
           "what a program found when it looked the quote up in the file.", "",
           "| | with the check | without it |", "|---|---|---|"]
    on, off = totals["on"], totals["off"]
    rows = [("right, of those the files answer", "right", "answerable"),
            ("refused, of those they do not", "refused", "unanswerable"),
            ("citations that are wrong", "wrong_citations", "citations")]
    if "gain" in spec:
        rows.append(("answers handed over with a wrong citation", "misquoting", "given"))
    if on["ran_out"] or off["ran_out"]:
        rows.insert(2, ("stopped out of steps instead, saying nothing", "ran_out", "unanswerable"))
    for name, part, whole in rows:
        out.append(f"| {name} | {on[part]} of {on[whole]} | {off[part]} of {off[whole]} |")
    out += [f"| model cost, USD | {cost['on']:.4f} | {cost['off']:.4f} |", ""]
    for i, (q, name) in enumerate(asked(spec)):
        out += [f"## {q['ask']}" + (f" ({name.rsplit('.', 1)[1]} of {times})" if times > 1 else ""), ""]
        if q.get("unanswerable"):
            out += ["*The files do not answer this one.*", ""]
        for check, column in COLUMNS.items():
            j = judged[check][i]
            out += [f"**{column[0].upper()}{column[1:]}** ({'right' if j['right'] else 'wrong'}"
                    f"{'' if j['given'] else ', no answer given'}): {cell(j['text'])}", ""]
            for c in j["cites"]:
                if c["found"]:
                    where = c["cite"]
                    out.append(f"- found: [{where['path']}, line {c['found']}]({link}/{where['path']}#L{c['found']}) "
                               f"\"{cell(where['quote'])}\"")
                else:
                    out.append(f"- **wrong**, {c['problem']}: {cell(json.dumps(c['cite'], ensure_ascii=False))}")
            out += [""] if j["cites"] else []
    return "\n".join(out).rstrip() + "\n"


def ask_all(spec: dict, repo: Path, record: Path, jobs: int) -> dict:
    """The model's answers to every question in both columns, each recorded when it comes.

    What RECORD already holds is not asked again, so a round that was broken off goes on where it stopped.
    """
    runs = json.loads(record.read_text()) if record.is_file() else {}
    left = [(q, name, check) for q, name in asked(spec) for check in COLUMNS if f"{name}/{check}" not in runs]
    record.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(jobs) as pool:
        while left and sum(r["money_usd"] for r in runs.values()) < AT_MOST_USD:
            now, left = left[:jobs], left[jobs:]
            for (q, name, check), run in zip(now, pool.map(lambda a: ask(a[0]["ask"], repo, a[2]), now)):
                runs[f"{name}/{check}"] = run
                print(f"asked {name}/{check}: {run['status']}, {run['money_usd']:.4f} USD", flush=True)
            record.write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n")
    if left:
        sys.exit(f"stopped at {AT_MOST_USD} USD with {len(left)} of the questions not asked")
    return runs


def play(number: int, results: Path, live: bool, jobs: int) -> bool:
    """One round, replayed from RESULTS or asked again and recorded there. Whether it holds."""
    spec = yaml.safe_load((HERE / ROUNDS[number][0]).read_text())
    repo, record = HERE / spec["folder"], results / "runs.json"
    before = ask_all(spec, repo, record, jobs) if live else json.loads(record.read_text())
    runs, judged = {}, {check: [] for check in COLUMNS}
    print(f"round {number}, {spec['repo']}\n{'question':<32}{'with the check':<34}without it")
    for q, name in asked(spec):
        line = f"{name:<32}"
        for check in COLUMNS:
            key = f"{name}/{check}"
            run = before[key] if live else ask(q["ask"], repo, check, before[key]["replies"])
            run["money_usd"] = before[key]["money_usd"]              # what the recorded run cost; a replay costs nothing
            runs[key] = run
            j = judge(q, run, repo)
            judged[check].append(j)
            said = f"{'right' if j['right'] else 'WRONG'}, " + (
                f"{len(j['cites'])} cited, {j['wrong_cites']} wrong" if j["given"] else "no answer given")
            line += f"{said:<34}" if check == "on" else said
        print(line, flush=True)
    totals = {check: sums([q for q, _ in asked(spec)], judged[check]) for check in COLUMNS}
    cost = {check: sum(r["money_usd"] for key, r in runs.items() if key.endswith("/" + check)) for check in COLUMNS}
    text = page(spec, judged, totals, cost)
    print()
    for check, name in COLUMNS.items():
        t = totals[check]
        print(f"{name + ':':<16}{t['right']} of {t['answerable']} right, {t['refused']} of {t['unanswerable']} refused"
              f"{' (' + str(t['ran_out']) + ' ran out of steps)' if t['ran_out'] else ''}, "
              f"{t['wrong_citations']} of {t['citations']} citations wrong, {cost[check]:.4f} USD when it was recorded")
    if "gain" in spec:
        shown, fewer, lost = gain(spec["gain"], totals)
        print(f"answers handed over with a wrong citation: {totals['on']['misquoting']} with the check, "
              f"{totals['off']['misquoting']} without it, so {fewer} fewer; right answers lost by it: {lost}\n"
              f"by the rule in {ROUNDS[number][0]} this is {'a gain' if shown else 'no gain'}")
    if live:
        (results / "page.md").write_text(text)
        print(f"written: {record} and page.md beside it")
        same = True
    else:
        same = text == (results / "page.md").read_text()
        print(f"the page this makes is {'the one' if same else 'NOT the one'} in {results.name}/page.md")
    return same and not totals["on"]["wrong_citations"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--round", type=int, choices=ROUNDS, help="only this round; both without it")
    parser.add_argument("--live", action="store_true", help="ask the model, and record what it says")
    parser.add_argument("--results", type=Path, help="where the record and the page of that round are")
    parser.add_argument("--jobs", type=int, default=4, help="how many questions are asked at once with --live")
    args = parser.parse_args()
    if (args.live or args.results) and not args.round:
        parser.error("--live and --results are for one round: add --round")
    held = [play(n, args.results or HERE / ROUNDS[n][1], args.live, args.jobs)
            for n in ([args.round] if args.round else ROUNDS)]
    return 0 if all(held) else 1


if __name__ == "__main__":
    sys.exit(main())
