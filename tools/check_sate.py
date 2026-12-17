"""Five things an outside review found the engine let through, each now a check that must pass.

    python tools/check_sate.py

1. An announcement put together without handing the notes out is not accepted.
2. An item changed on the way up (a commit that is not in the range) is not accepted.
3. A parent that fails leaves the world as it was: no file a child wrote stays behind.
4. A trial copy is built with a child system's definitions as they stand now.
5. A fix that is not accepted leaves the file it tried to fix as it was.

One line differs from the script as the review gave it. For the second case it required the notes
file to be in the world after the announcement was turned down, and for the third it required the
world to be clean after the parent failed: both cannot hold. Now a task that is not accepted
leaves the world as it was, so the second case looks for the notes in the copy the task worked on.

Run from the repository root. It uses the projects' recorded replies, a local git fixture and
temporary folders: no network, no model. Exit 1 if any of the five fails.
"""
import sys
import tempfile
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root / "tests"))
from conftest import build, case, run_case, world_for
from hurm.memory import mint

def review(tmp):
    desk = root / "projects/release-desk"
    bug = root / "projects/bug-fix"
    name = "announce-last-three"
    c = case(desk, name)
    world = world_for(desk, c, tmp / "seed")
    result = {}

    for mode in ("baseline", "no-delegation", "wrong-summary", "parent-stopped"):
        replies = case(desk, name)["replies"]
        final = replies["director"][-1]
        if mode == "no-delegation":
            replies["director"] = [final]
        if mode == "wrong-summary":
            final["artifact"]["items"][0]["commit"] = "abcdef0"
        if mode == "parent-stopped":
            replies["director"][-1] = {"blocker": "cannot deliver announcement"}
        w = world_for(desk, c, tmp / mode, base=world)
        unit = build(desk, tmp / mode / "state", replies=replies, world=w)
        out = unit.run(c["payload"])
        n = len(unit.hurm.runtime.logged("assignments"))
        notes = w / "RELEASE_NOTES.draft.md"
        print(mode, out.status, "assignments", n, "file", notes.exists())
        if mode == "baseline":
            assert out.status == "accepted" and n == 2 and notes.exists(), out.detail
        elif mode == "no-delegation":
            result["missing notes excluded"] = out.status != "accepted"
        elif mode == "wrong-summary":
            kept = next((tmp / mode / "state" / "candidates").glob("*/world")) / notes.name
            assert n == 2 and kept.exists() and "abcdef0" not in kept.read_text()     # the child did its part
            result["wrong commit excluded"] = out.status != "accepted"
        else:
            assert out.status != "accepted"
            result["parent failure leaves original clean"] = not notes.exists()

    mem = unit.children["notes"].hurm.memory
    original = mem.read("prompts", "writer")
    mem.commit(mint("reusable-change", "offline-test", "fixture-owner"),
               "prompts", "writer", original + "\nUpdated for offline comparison.")
    trial = unit.hurm.runtime.rebuild(tmp / "trial", replies={}, answers={})
    seen = trial.children["notes"].hurm.memory.read("prompts", "writer")
    result["trial uses current child"] = seen == mem.read("prompts", "writer")
    print("trial sees package default", seen == original)

    error = "median-of-an-even-list"
    bad = {"files": {"src/stats.py": "def median(xs):\n    return -1\n"}}
    unit, out = run_case(bug, tmp / "bug", error, replies={"fixer": [bad, bad]})
    assert out.status == "not_accepted", out.detail
    result["failed fix leaves original clean"] = (
        (unit.hurm.world / "src/stats.py").read_text() == case(bug, error)["world"]["src/stats.py"])
    print("bad fix", out.status)
    for k, passed in result.items():
        print("PASS" if passed else "FAIL", k)
    return int(not all(result.values()))

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(review(Path(tmp)))
