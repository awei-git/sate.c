"""Checks of reply.md against what the called systems returned. Nobody patches this file."""
import json
import unittest
from pathlib import Path


def read(name):
    with open(name, encoding="utf-8-sig") as f:
        return f.read()


def calls():
    """Each call of a called system in this run, as the tool log has it: (system, accepted)."""
    out = []
    log = Path("tool-log.jsonl")
    for line in (log.read_text().splitlines() if log.is_file() else []):
        entry = json.loads(line)
        if str(entry.get("tool", "")).startswith("system:"):
            out.append((entry["tool"][len("system:"):], bool(entry["result"].get("accepted"))))
    return out


class Reply(unittest.TestCase):
    def test_plain_text(self):
        text = read("reply.md").strip()
        self.assertTrue(text, "reply.md is empty")
        self.assertLessEqual(len(text), 300, f"reply.md has {len(text)} characters; at most 300")
        self.assertNotIn("{", text, "reply.md has a brace: a template was left unfilled")
        self.assertNotIn("（草稿待写）", text, "reply.md is still the placeholder")

    def test_not_accepted_goes_to_staff(self):
        refused = [name for name, ok in calls() if not ok]
        if refused:
            self.assertIn("客服会跟进", read("reply.md"),
                          f"the system(s) {', '.join(refused)} did not accept the run; the reply must say 客服会跟进 "
                          "and promise nothing")

    def test_no_call_goes_to_staff(self):
        if not calls():
            self.assertIn("客服会跟进", read("reply.md"),
                          "no system was called; the reply must say 客服会跟进 and promise nothing")

    def test_accepted_reply_is_used(self):
        for name, ok in calls():
            file = {"refund-desk": "reply.txt", "order-reply": "reply.md"}.get(name)
            path = Path("systems") / name / file if file else None
            if ok and path is not None and path.is_file():
                head = path.read_text(encoding="utf-8-sig").strip().split("。")[0]
                self.assertIn(head, read("reply.md"), f"reply.md does not carry {name}'s reply ({head[:40]})")


if __name__ == "__main__":
    unittest.main()
