"""The answer desk's own tools: two it reads with, two instruments its criteria are read by."""
import json


def policy(ctx):
    """Observe: every policy section, by id."""
    return json.loads(ctx.read("policy", "policy.json"))


def prompt(ctx, name):
    """Observe: the current text of one prompt."""
    return {"name": name, "text": ctx.read("prompts", name)}


def shape(ctx, candidate, payload):
    """Instrument, outcome: the artifact is a reply and the section it rests on."""
    ok = isinstance(candidate, dict) and all(isinstance(candidate.get(k), str) and candidate[k] for k in ("reply", "section"))
    return {"passed": ok}


def cites(ctx, candidate, payload):
    """Instrument, outcome: the reply names a section that exists, shows its id in the text,
    and stays inside the length the criteria allow."""
    sections, criteria = policy(ctx), json.loads(ctx.read("criteria", "criteria.json"))
    says = candidate if isinstance(candidate, dict) else {}
    reply, section = str(says.get("reply", "")), says.get("section")
    exists, shown, words = section in sections, f"({section})" in reply, len(reply.split())
    return {"passed": exists and (shown or not criteria["must_cite_section"]) and words <= criteria["max_words"],
            "section_exists": exists, "id_shown_in_reply": shown, "looked_for": f"({section})",
            "words": words, "max_words": criteria["max_words"]}
