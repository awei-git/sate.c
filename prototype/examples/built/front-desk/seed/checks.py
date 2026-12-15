"""Checks of answer.md and the replies carried from the called systems. Nobody patches this file."""
import json
import re
import unittest
from pathlib import Path

CARRIED = {"refund-desk": "reply.txt", "order-reply": "reply.md"}    # written by the tool that calls it


def read(name):
    with open(name, encoding="utf-8-sig") as f:
        return f.read()


def calls():
    """Each call of a called system in this run, as the tool log has it: (system, delivered, files)."""
    out = []
    log = Path("tool-log.jsonl")
    for line in (log.read_text().splitlines() if log.is_file() else []):
        entry = json.loads(line)
        if str(entry.get("tool", "")).startswith("system:"):
            r = entry["result"]
            out.append((entry["tool"][len("system:"):], r.get("status") == "delivered", r.get("files") or {}))
    return out


class Answer(unittest.TestCase):
    def test_plain_text(self):
        text = read("answer.md").strip()
        self.assertTrue(text, "answer.md is empty")
        self.assertLessEqual(len(text), 300, f"answer.md has {len(text)} characters; at most 300")
        self.assertNotIn("{", text, "answer.md has a brace: a template was left unfilled")
        self.assertNotIn("（草稿待写）", text, "answer.md is still the placeholder")

    def test_not_accepted_goes_to_staff(self):
        refused = [name for name, ok, _ in calls() if not ok]
        if refused:
            self.assertIn("客服会跟进", read("answer.md"),
                          f"the system(s) {', '.join(refused)} did not accept the run; answer.md must say 客服会跟进 "
                          "and promise nothing")

    def test_no_call_goes_to_staff(self):
        if not calls():
            self.assertIn("客服会跟进", read("answer.md"),
                          "no system was called; answer.md must say 客服会跟进 and promise nothing")

    def test_the_carried_reply_is_the_one_returned_by_the_last_call(self):
        last = {name: (ok, files) for name, ok, files in calls()}
        for name, file in CARRIED.items():
            ok, files = last.get(name, (False, {}))
            want = files.get(file, "") if ok else ""
            self.assertEqual(read(file), want, f"{file} is not what the last call of {name} returned"
                             + ("" if ok else " (its status is not delivered: nothing is carried)"))

    def test_answer_does_not_copy_the_reply(self):
        for file in CARRIED.values():
            head = read(file).strip().split("。")[0]
            if head:
                self.assertNotIn(head, read("answer.md"), f"answer.md repeats {file}; it refers to it instead")

    def test_answer_does_not_restate_the_facts_of_the_call(self):
        # call.md is written by code (call_facts); answer.md names none of what it holds
        answer = read("answer.md")
        facts = read("call.md")
        for label in ("工单：", "交给的系统："):
            for line in facts.splitlines():
                value = line[len(label):].strip() if line.startswith(label) else ""
                if value and value not in ("无", "（消息里没有）"):
                    self.assertNotIn(value, answer, f"answer.md repeats {value} from call.md; call.md says it")
        found = re.findall(r"(?<![A-Za-z0-9])T-\d+|delivered|partial|no_output", answer)
        self.assertFalse(found, f"answer.md names {', '.join(found)}: the ticket number and the status are in call.md")


if __name__ == "__main__":
    unittest.main()
