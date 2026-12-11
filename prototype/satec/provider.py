"""The model layer, behind Runtime's "inference and execution" duty.

`Provider` is the seam a real model plugs into later: a structured request in, a structured
response and a token count out. The prototype ships `StubProvider`, a deterministic, offline,
rule-based stand-in. It needs no API key and gives the same answer for the same request every
time, which is what lets the example print an expected output and the tests assert on it.

The stub is not a model. Each task it knows is a short, readable rule (below). Swapping in a real
model means implementing `complete()` so that it renders the request into a prompt, asks the
model for JSON matching `response_schema`, and parses it; the core does not change.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field


@dataclass
class ModelRequest:
    task: str
    instructions: str
    inputs: dict
    response_schema: dict = field(default_factory=dict)
    seed: int = 0
    temperature: float = 0.0


@dataclass
class ModelResponse:
    content: dict
    tokens: int
    model: str
    version: str
    family: str


class Provider:
    name = "abstract"
    version = ""
    family = ""

    def complete(self, request: ModelRequest) -> ModelResponse:
        raise NotImplementedError


class ExternalProvider(Provider):
    """Placeholder for a real model. Deliberately unimplemented: the prototype runs offline."""

    def __init__(self, name: str, version: str, family: str):
        self.name, self.version, self.family = name, version, family

    def complete(self, request):
        raise NotImplementedError(
            "no real model is wired in this prototype; implement complete() to render "
            "`request` as a prompt, call the model, and parse JSON per request.response_schema")


STOP = set("""a an the and or of to in on for with without by is are be was were it its this that
these those as at from into than then so not no can may must one two each every any all
how what why when who which do does did""".split())


def _words(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z-]+", s.lower()) if w not in STOP and len(w) > 2}


def _tokens(*objs) -> int:
    return sum(len(json.dumps(o, default=str).split()) for o in objs)


class StubProvider(Provider):
    name = "stub-deterministic"
    family = "stub"

    def __init__(self, version: str = "0.1"):
        self.version = version

    def complete(self, request: ModelRequest) -> ModelResponse:
        handler = getattr(self, "_" + request.task, None)
        if handler is None:
            raise NotImplementedError(f"the stub provider has no rule for task {request.task!r}")
        content = handler(request.inputs)
        return ModelResponse(content, _tokens(request.inputs, content), self.name, self.version,
                             self.family)

    # -- Worker: summarize local documents into cited bullets ------------------------------
    #
    # Rule: score each content line by word overlap with the goal; take the best `max_points`
    # lines. With `cover_all_sources`, first take each document's best line. Feedback naming
    # uncited documents then adds each one's best line on top. A line starting "Further reading:" makes the
    # stub ask for web.fetch on its URL (optional), so the toolUse fence is exercised.

    def _summarize_with_citations(self, inputs):
        goal = _words(inputs["goal"])
        params = inputs["params"]
        scored = []
        requests = []
        for doc, lines in sorted(inputs["documents"].items()):
            for i, line in enumerate(lines, 1):
                text = line.strip()
                if not text or text.startswith("#"):
                    continue
                if text.lower().startswith("further reading:"):
                    url = text.split(":", 1)[1].strip()
                    requests.append({"tool": "web.fetch", "args": {"url": url}, "required": False,
                                     "reason": f"{doc} points to further reading at {url}"})
                    continue
                score = len(goal & _words(text))
                scored.append((-score, doc, i, text))
        scored.sort()
        chosen = []

        def take(doc=None):
            for s in scored:
                if (doc is None or s[1] == doc) and s not in chosen:
                    chosen.append(s)
                    return

        if params.get("cover_all_sources"):
            for doc in sorted(inputs["documents"]):
                take(doc)
        while len(chosen) < int(params.get("max_points", 3)) and len(chosen) < len(scored):
            take()
        for fb in inputs.get("feedback") or []:        # a revision adds; it does not trade away
            for doc in fb.get("uncited_docs") or []:
                if not any(c[1] == doc for c in chosen):
                    take(doc)
        chosen.sort(key=lambda s: (s[1], s[2]))
        bullets = [f"- {t} [{d}:{i}]" for _, d, i, t in chosen]
        return {"bullets": bullets, "tool_requests": requests}

    # -- Evolver: diagnose recorded failures, propose a change to a reusable definition ----
    #
    # Rule: map each failed instrument to a parameter change. Coverage failures -> cover every
    # source; length failures -> one point fewer. Anything else -> no proposal.

    def _diagnose_and_propose(self, inputs):
        params = dict(inputs["definition"]["params"])
        why = []
        for f in inputs["failures"]:
            if f["instrument"] == "check.coverage" and not params.get("cover_all_sources"):
                params["cover_all_sources"] = True
                why.append(f"{f['criterion']} failed on first attempt (uncited: "
                           f"{', '.join(f['detail'].get('uncited_docs') or [])}); "
                           "cover every source before ranking the rest")
            if f["instrument"] == "check.length" and params.get("max_points", 1) > 1:
                params["max_points"] = params["max_points"] - 1
                why.append(f"{f['criterion']} failed: one point fewer")
        if params == inputs["definition"]["params"]:
            return {"propose": False, "diagnosis": "no failure maps to a reusable change"}
        return {"propose": True, "params": params, "diagnosis": "; ".join(why)}
