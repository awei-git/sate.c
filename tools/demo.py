#!/usr/bin/env python3
"""One task through the whole lifecycle, S, A, T and E, with no model, no account and no cost.

    python3 tools/demo.py                      the whole loop, in a temporary folder
    python3 tools/demo.py --keep DIR           the same, leaving the system, its state and its records in DIR
    python3 tools/demo.py --answer reject      the same, with the human turning the fix down

The system is the desk of the second benchmark case (projects/manifest-desk) with its tool builder.
It must say which files of a folder differ from the digests in a manifest, and at first it has
nothing that computes a digest. What happens then is the improvement loop of README.md: a wrong
answer, a tool built for it, the trial of that tool, a human's yes, and the same task done right.

Real here: the engine, every tool call, every check, the operating system's sandbox around the commands,
the trial of the fix, and the judge. Played back: what the models said. The desk's first answer, the
three files the builder wrote and the desk's answer after the fix are the ones a live run left in
bench/case2/results/loop. The tool calls between them, and the answers to the package's two small
cases, are written here. The answer after the fix is only given when the new tool has returned the right
result for every one of the six files, asked one by one, so a tool wrong about one of them does not pass.

Exit 0 if every step came out as it should, 1 if one did not.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

if sys.version_info < (3, 12):
    sys.exit(f"demo.py needs Python 3.12 or later, and this is {sys.version.split()[0]}")
try:
    import yaml
except ModuleNotFoundError:
    sys.exit("demo.py needs PyYAML. Install it in a virtual environment, as the README shows")

import build_agentic_system  # noqa: E402
from bench.case2 import judge, say_wrong, wire  # noqa: E402

CASE = ROOT / "bench/case2"
WORLD, ANSWER, KEPT = CASE / "dev/inputs/d1", CASE / "dev/answers/d1.json", CASE / "results/loop"
TOOL = "file.sha256"


class Unexpected(Exception):
    """A step did not come out as it should."""


def must(held, what):
    if not held:
        raise Unexpected(what)


def say(label, text):
    print(textwrap.fill(text, 100, initial_indent=f"{label:<12}", subsequent_indent=" " * 12,
                        break_on_hyphens=False, break_long_words=False))


def patched(diff, package):
    """The files of PACKAGE as the unified DIFF leaves them, by name. A line that is not there is an error."""
    files = {}
    for part in re.split(r"(?m)^(?=--- a/)", diff)[1:]:
        head, _, *lines = part.splitlines()
        name = head.removeprefix("--- a/")
        old = (package / name).read_text().splitlines() if (package / name).exists() else []
        new, at = [], 0
        for line in lines:
            if hunk := re.match(r"@@ -(\d+)", line):
                start = max(int(hunk[1]) - 1, 0)
                new, at = new + old[at:start], start
            elif line.startswith("+"):
                new.append(line[1:])
            else:
                must(old[at:at + 1] == [line[1:]], f"the kept change does not fit {name}")
                new, at = new + ([line[1:]] if line.startswith(" ") else []), at + 1
        files[name] = "\n".join(new + old[at:]) + "\n"
    return files


def built_by_the_model(desk):
    """The change set the live run's builder wrote. The kept diff has the tool's entry as the engine bound
    it; the builder writes "0" there, and the engine puts the digest in."""
    files = patched((KEPT / "change.diff").read_text(), desk)
    files["tooluse.yaml"], n = re.subn(r'"[0-9a-f]{64}"', '"0"', files["tooluse.yaml"])
    must(n == 1, "the kept change binds one tool")
    return {f"tree/target/{name}": files[name] for name in ("tools/sha256.py", "tooluse.yaml", "agents/desk.yaml")}


def replies(names, right, without, results):
    """What the desk's model says: it reads the manifest; if its prompt knows the tool, it calls it on one
    file after the other, each time only if the RESULTS of the file before came back; then it gives the
    RIGHT answer. Where a result is not the one expected, it gives the answer WITHOUT the tool."""
    call = lambda tool, path: {"call": {"tool": tool, "args": {"path": path}}}  # noqa: E731
    then = [*(call(TOOL, f"files/{name}") for name in names), {"artifact": right}]
    return {"desk": [call("state.read", "manifest.json"),
                     *({"when": seen, "reply": reply} for seen, reply in zip((TOOL, *results), then, strict=True)),
                     {"artifact": without}]}


def result(world, name):
    """What must stand in the model's prompt once the tool was asked about a file: the call, and with it the
    right result, worked out here from the file itself."""
    path, file = f"files/{name}", world / "files" / name
    says = {"error": "missing", "what": path} if not file.exists() else {
        "path": path, "bytes": file.stat().st_size, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()}
    asked = {"tool": TOOL, "args": {"path": path}, "result": {"exit": 0 if file.exists() else 1, "stdout": json.dumps(says) + "\n"}}
    text = json.dumps([asked], indent=1)
    return text[text.index("{"):text.rindex('"') + 1]


def show(out, tools):
    model, called = out.probe.bound_model, [t["name"] for t in out.probe.tool_calls if not t["name"].startswith("answer.")]
    say("S recreate", f"{out.run_id} is made new from its files: model {model['model']}, tools {', '.join(tools)}")
    must(model["served"] == "recorded", "a model was called")
    say("A act", "called " + ", ".join(f"{name} x{called.count(name)}" for name in dict.fromkeys(called)))
    statuses = [row["status"] for row in out.artifact["files"]]
    say("", "answered " + ", ".join(f"{statuses.count(s)} {s}" for s in judge.STATUSES if s in statuses))


def verdict(out, folder):
    """The judge outside the system: the findings, or None when the answer is right."""
    path = folder / f"{out.run_id}.answer.json"
    path.write_text(json.dumps(out.artifact) + "\n")
    return say_wrong.report(folder / WORLD.name, ANSWER, path)


def demo(folder, answer):
    desk = wire.wire(folder / "packages")
    world, state = folder / WORLD.name, folder / "state"
    shutil.copytree(WORLD, world)
    before, right = (json.loads((KEPT / name).read_text()) for name in ("before-output.json", "retried-answer.json"))
    names = [row["name"] for row in right["files"]]
    task = replies(names, right, before, [result(world, name) for name in names])
    cases = {"wrong-desk-0001": task}
    for case, second in (("one-missing", "missing"), ("all-present", "ok")):        # the package's own two cases
        done = {"state": case, "files": [{"name": f"{name}.txt", "status": status}
                                         for name, status in zip("abc", ("ok", second, "ok"))]}
        cases[case] = replies(["a.txt", "b.txt", "c.txt"], done, done, [TOOL] * 3)

    def start(**more):                                 # a system starts from its files, every time
        system = build_agentic_system.build(desk, state, world=world, recorded=cases, **more)
        tools = yaml.safe_load((desk / "agents/desk.yaml").read_text())["recreate"]["tools"]
        return system, [tool for tool in tools if not tool.startswith(("answer.", "ask."))]

    print("No model is called: what the models say is played back. Everything else runs.\n"
          "The task: which of the six files in a folder differ from the digests in their manifest?\n")
    system, tools = start(replies={**json.loads(json.dumps(task)), "toolsmith": {"builder": [{"files": built_by_the_model(desk)}]}},
                          answers={})
    first = system.run({"state": WORLD.name})
    must(first.status == "accepted", f"the first run ended {first.status}: {first.detail}")
    show(first, tools)
    say("T evaluate", "accepted: the answer has the right form, and says what it could not verify")
    finding = verdict(first, folder)
    must(finding, "the first answer was already right")
    error = system.wrong(first.run_id, **finding)
    say("", f"but the judge outside the system finds it wrong ({len(before['files']) - 1} files unverified): error {error['id']}")

    proposal, = system.fix()
    must(proposal.get("question") and not proposal["adopted"], f"no fix to ask about: {proposal['why']}")
    question = json.loads((state / "human" / f"{proposal['question']}.question.json").read_text())
    seen = question["evidence"]
    say("E improve", f"a builder writes {', '.join(f for f in proposal['files'] if f != 'cases.yaml')}, and its tool "
                     "passes the contract's cases, which it was never shown")
    must(len(seen["cases"]) == 3, "the trial was not on the failed task and the package's two cases")
    say("", "the fix is tried on a copy, on the failed task and the package's two small cases: "
            f"{seen['candidate_passed']} of 3 pass, {seen['baseline_passed']} of 3 without it")
    must(seen["fixed"] == [f"wrong-{first.run_id}"] and not seen["regressions"], "the trial did not fix the task")
    must(seen["passes_with_the_tools_emptied"] is False, "the task passes without the tool's answer")
    say("", "with the tool made to say nothing, the task fails again: the tool is what fixed it")
    must(not (desk / "tools/sha256.py").exists(), "the fix was written before anyone approved it")
    say("", "nothing is changed yet: the system asks its owner, and waits")

    (state / "human" / f"{proposal['question']}.answer.json").write_text(json.dumps({"choice": answer}) + "\n")
    say("  human", f"{answer} (given by this script; in a real run, a person writes this file)")
    system, _ = start(replies={})
    settled, = system.fix()[:1]
    adopted = (desk / "tools/sha256.py").exists()
    must(settled["adopted"] == adopted == (answer == "approve"), f"the answer was not followed: {settled}")
    say("", "the change is in the package, for every run from now on" if adopted else "the package stays as it was")

    print("\nThe same task again:\n")
    system, tools = start(replies=json.loads(json.dumps(task)), answers={})
    second = system.run({"state": WORLD.name})
    must(second.status == "accepted", f"the second run ended {second.status}: {second.detail}")
    show(second, tools)
    finding = verdict(second, folder)
    must((finding is None) == adopted, f"after {answer}, the judge says: {finding and finding['why']}")
    say("T evaluate", "accepted, and the judge outside the system agrees: all six are right" if adopted else
                      "accepted as before, and wrong as before: no fix gets in without a yes")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--answer", choices=("approve", "reject"), default="approve", help="what the human says to the fix")
    parser.add_argument("--keep", type=Path, metavar="DIR", help="a new folder to leave everything in")
    args = parser.parse_args()
    # The package's scripts are started as `python3`: this one, with the PyYAML that was found above.
    os.environ["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), os.environ.get("PATH", "")))
    found = shutil.which("python3")
    clean = {"PATH": os.environ["PATH"], "PYTHONNOUSERSITE": "1"}      # as the engine starts a script: the user's own packages are not seen
    tried = found and subprocess.run([found, "-c", "import yaml"], capture_output=True, text=True, env=clean)
    if not tried or tried.returncode:
        why = f"{found} cannot import PyYAML ({(tried.stderr.strip() or 'no reason given').splitlines()[-1]})" if found else "there is none"
        sys.exit(f"demo.py: the package's scripts are started as `python3`, and {why}. "
                 "Run the demo from a virtual environment, as the README shows.")
    if args.keep and args.keep.exists():
        parser.error(f"{args.keep} already exists")
    with tempfile.TemporaryDirectory(prefix="satec-demo-") as scratch:
        folder = args.keep.resolve() if args.keep else Path(scratch).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            demo(folder, args.answer)
        except Unexpected as problem:
            sys.exit(f"demo.py: {problem}")
    if args.keep:
        print(f"\nIn {args.keep}: packages/ (the system), state/ (runs, errors, the question and its answer), {WORLD.name}/ (the task)")


if __name__ == "__main__":
    main()
