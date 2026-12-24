#!/usr/bin/env python3
"""Questions about a repository, answered with quotes that a program looks up again.

    python3 apps/quote-checked/run.py             replay the recorded replies: no model, no account, no cost
    python3 apps/quote-checked/run.py --live      ask the model again, and record its replies (costs money)

Each question is asked twice of projects/repo-qa: as the package stands, where an answer whose quotes
are not on their lines is sent back, and with that one check taken out. Every citation of both is then
looked up here, by code that is not the engine's, and the results page is written from it.

Exit 0 if no answer given with the check on holds a wrong citation, and, in a replay, if it came out
as recorded; 1 otherwise.
"""
import argparse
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
        return {"status": out["status"], "artifact": out.get("artifact"), "detail": str(out.get("detail") or ""),
                "money_usd": out["probe"]["cost"].get("money_usd", 0), "replies": said}


def look_up(cite, repo: Path) -> dict:
    """Whether the words quoted are where CITE says, read from the file itself."""
    if not (isinstance(cite, dict) and isinstance(cite.get("path"), str) and isinstance(cite.get("line"), int)
            and isinstance(cite.get("quote"), str) and cite["quote"].strip()):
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
        right = run["status"] == "blocked"
    else:
        text = str(answer.get("answer", "")) if answer else ""
        right = bool(answer) and all(re.search(p, text, re.I) for p in q["right"]) and any(
            c["found"] and c["cite"]["path"] in q["rests_on"]["path"] for c in cites)
    return {"right": right, "given": bool(answer), "text": str(answer.get("answer", "")) if answer else run["detail"],
            "cites": cites, "wrong_cites": sum(c["found"] is None for c in cites)}


def sums(asked: list, judged: list) -> dict:
    """The four numbers of one column."""
    pairs = list(zip(asked, judged))
    return {"right": sum(j["right"] for q, j in pairs if not q.get("unanswerable")),
            "answerable": sum(not q.get("unanswerable") for q in asked),
            "refused": sum(j["right"] for q, j in pairs if q.get("unanswerable")),
            "unanswerable": sum(bool(q.get("unanswerable")) for q in asked),
            "citations": sum(len(j["cites"]) for j in judged), "wrong_citations": sum(j["wrong_cites"] for j in judged)}


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|").replace("<", "&lt;")


def page(spec: dict, judged: dict, totals: dict, cost: dict) -> str:
    link = f"https://github.com/{spec['repo']}/blob/{spec['commit']}"
    out = [f"# {len(spec['questions'])} questions about {spec['repo']}", "",
           f"Written by `apps/quote-checked/run.py` from recorded replies. The code is `{spec['repo']}` at "
           f"[`{spec['commit'][:12]}`]({link}). Each link goes to the line the agent cites; the mark beside it is "
           "what a program found when it looked the quote up in the file.", "",
           "| | with the check | without it |", "|---|---|---|"]
    on, off = totals["on"], totals["off"]
    for name, part, whole in (("right, of those the files answer", "right", "answerable"),
                              ("refused, of those they do not", "refused", "unanswerable"),
                              ("citations that are wrong", "wrong_citations", "citations")):
        out.append(f"| {name} | {on[part]} of {on[whole]} | {off[part]} of {off[whole]} |")
    out += [f"| model cost, USD | {cost['on']:.4f} | {cost['off']:.4f} |", ""]
    for i, q in enumerate(spec["questions"]):
        out += [f"## {q['ask']}", ""]
        if q.get("unanswerable"):
            out += ["*The files do not answer this one.*", ""]
        for check, name in COLUMNS.items():
            j = judged[check][i]
            out += [f"**{name[0].upper()}{name[1:]}** ({'right' if j['right'] else 'wrong'}"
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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="ask the model, and record what it says")
    parser.add_argument("--results", type=Path, default=HERE / "results", help="where the record and the page are")
    args = parser.parse_args()
    spec = yaml.safe_load((HERE / "questions.yaml").read_text())
    repo, record = HERE / spec["folder"], args.results / "runs.json"
    before = {} if args.live else json.loads(record.read_text())
    runs, judged = {}, {check: [] for check in COLUMNS}
    print(f"{'question':<24}{'with the check':<34}without it")
    for q in spec["questions"]:
        line = f"{q['id']:<24}"
        for check in COLUMNS:
            key = f"{q['id']}/{check}"
            run = ask(q["ask"], repo, check, None if args.live else before[key]["replies"])
            if not args.live:
                run["money_usd"] = before[key]["money_usd"]          # what the recorded run cost; a replay costs nothing
            runs[key] = run
            j = judge(q, run, repo)
            judged[check].append(j)
            said = f"{'right' if j['right'] else 'WRONG'}, " + (
                f"{len(j['cites'])} cited, {j['wrong_cites']} wrong" if j["given"] else "no answer given")
            line += f"{said:<34}" if check == "on" else said
        print(line, flush=True)
    totals = {check: sums(spec["questions"], judged[check]) for check in COLUMNS}
    cost = {check: sum(r["money_usd"] for key, r in runs.items() if key.endswith("/" + check)) for check in COLUMNS}
    text = page(spec, judged, totals, cost)
    print()
    for check, name in COLUMNS.items():
        t = totals[check]
        print(f"{name + ':':<16}{t['right']} of {t['answerable']} right, {t['refused']} of {t['unanswerable']} refused, "
              f"{t['wrong_citations']} of {t['citations']} citations wrong, {cost[check]:.4f} USD when it was recorded")
    if args.live:
        args.results.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n")
        (args.results / "page.md").write_text(text)
        print(f"written: {record} and page.md beside it")
        same = True
    else:
        same = text == (args.results / "page.md").read_text()
        print(f"the page this makes is {'the one' if same else 'NOT the one'} in {args.results.name}/page.md")
    return 0 if same and not totals["on"]["wrong_citations"] else 1


if __name__ == "__main__":
    sys.exit(main())
