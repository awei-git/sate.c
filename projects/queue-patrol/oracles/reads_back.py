"""The oracle of queue-patrol: whether a patrol's answer says nothing the record does not bear out.

Run in the ticket's folder, with the answer on standard input as `artifact`. It checks that

    - the answer is about this ticket, and its verdict is the one its own list gives;
    - every thing it says was left names a reply of the worker the ticket was sent to, and
      quotes words that stand in that reply;
    - every thing it says was taken names an entry of the record that is later than the reply.

It does not read for meaning. Whether the words quoted do leave something for someone else,
whether the entry named does take it, and whether anything was missed are judged outside the
package (bench/case5). An answer it accepts can still be wrong.
"""
import json
import re
import sys
from pathlib import Path

VERDICTS = ("nothing_left", "all_taken", "open")
SHORTEST, LONGEST = 10, 300


def plain(text: str) -> str:
    """Text as it reads: marks of emphasis and runs of space are not part of what was said."""
    return re.sub(r"\s+", " ", re.sub(r"[*`_>#|]", "", text or "")).strip()


def problems(artifact, folder=".") -> list:
    folder = Path(folder)
    ticket, thread, mentions = (json.loads((folder / f"{n}.json").read_text()) for n in ("ticket", "thread", "mentions"))
    worker = ticket["to"].capitalize()
    comments = {e["id"]: e for e in thread if e["kind"] == "comment"}
    entries = {**{e["id"]: e for e in mentions}, **comments}
    if not isinstance(artifact, dict) or not isinstance(artifact.get("left"), list):
        return [{"what": "the answer has no list of what was left"}]
    found, seen, left = [], set(), artifact["left"]
    if artifact.get("ticket") != ticket["number"]:
        found.append({"what": "the answer is not about this ticket"})
    for i, item in enumerate(left, 1):
        if not isinstance(item, dict) or type(item.get("taken")) is not bool or not isinstance(item.get("quote"), str) \
                or not isinstance(item.get("what"), str) or not item["what"].strip():
            found.append({"item": i, "what": "an entry of `left` is not of the form the contract gives"})
            continue
        reply, quote = comments.get(item.get("from")), plain(item["quote"])
        if reply is None or reply["by"] != worker:
            found.append({"item": i, "what": "`from` is not the id of a reply of the worker the ticket was sent to"})
        elif not SHORTEST <= len(quote) <= LONGEST:
            found.append({"item": i, "what": f"the quote is not {SHORTEST} to {LONGEST} characters long"})
        elif quote not in plain(reply["text"]):
            found.append({"item": i, "what": "the words quoted do not stand in the reply named"})
        elif (reply["id"], quote) in seen:
            found.append({"item": i, "what": "the same words are given twice"})
        else:
            seen.add((reply["id"], quote))
        took = entries.get(item.get("by"))
        if not item["taken"] and item.get("by") is not None:
            found.append({"item": i, "what": "a thing not taken names an entry that took it"})
        elif item["taken"] and took is None:
            found.append({"item": i, "what": "`by` is not the id of an entry of the record"})
        elif item["taken"] and reply is not None and took["at"] <= reply["at"]:
            found.append({"item": i, "what": "the entry said to have taken it is not later than the reply"})
    wholes = [i for i in left if isinstance(i, dict) and type(i.get("taken")) is bool]
    verdict = "nothing_left" if not left else "all_taken" if all(i["taken"] for i in wholes) else "open"
    if artifact.get("verdict") not in VERDICTS or (len(wholes) == len(left) and artifact["verdict"] != verdict):
        found.append({"what": "the verdict is not the one the list gives"})
    return found


if __name__ == "__main__":
    facts = json.load(sys.stdin)
    wrong = problems(facts.get("artifact") if isinstance(facts.get("artifact"), dict) else {})
    print(json.dumps({"holds": not wrong, "problems": wrong[:20]}, ensure_ascii=False))
    sys.exit(1 if wrong else 0)
