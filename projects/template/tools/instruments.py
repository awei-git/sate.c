"""Replace this with your system's own tools. An instrument is an `observe` tool a criterion is
read by: it is handed the candidate and the task, and says whether the criterion holds."""
import json


def given(ctx, candidate, payload):
    """Instrument, outcome: the artifact holds an answer of at least the length the criteria ask."""
    least = json.loads(ctx.read("criteria", "criteria.json"))["min_words"]
    answer = candidate.get("answer") if isinstance(candidate, dict) else None
    words = len(answer.split()) if isinstance(answer, str) else 0
    return {"passed": words >= least, "words": words, "min_words": least}
