#!/usr/bin/env python3
"""Contract check for the eval tree. Exit 0 when it is consistent, 1 with one line per problem.

    python3 evals/contract/check_contract.py [<evals dir>] [--registry <registry.yaml>]

Layout under <evals dir>: schema/verdict.schema.json, harnesses/<slug>/, and the registry
(default contract/registry.example.yaml).

1. The registry and harnesses/ agree: every entry has a directory with a README at its
   entrypoint, every directory is registered, slugs are unique, status/data_class are known.
2. Every harnesses/<slug>/samples/*.verdict.json validates against schema/verdict.schema.json and
   names its own harness.
3. Every harness has a samples/ slot: at least one verdict, or a PENDING.md saying it has none yet.
4. A partial verdict's coverage matches its criteria: not_evaluated lists exactly the criteria whose
   verdict is not_evaluated, evaluated lists the rest (the schema alone cannot compare the two lists).
5. A verdict whose overall is pass does not contradict the loop rule (loop_rule.py): no criterion in its
   must_fix or no_regression set has a verdict other than pass.
"""
import argparse
import json
import sys
from pathlib import Path

import jsonschema
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop_rule  # noqa: E402

STATUSES = {"running", "intermittent", "uncalibrated", "code_only", "not_ignited"}
DATA_CLASSES = {"public", "private", "mixed"}
REGISTRY = Path("contract") / "registry.example.yaml"
SCHEMA = Path("schema") / "verdict.schema.json"


def problems(root, registry=None):
    root = Path(root)
    out = []
    registry = Path(registry) if registry else root / REGISTRY
    harnesses = yaml.safe_load(registry.read_text(encoding="utf-8"))["harnesses"]
    schema = json.loads((root / SCHEMA).read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)

    slugs = [h.get("slug") for h in harnesses]
    for slug in {s for s in slugs if slugs.count(s) > 1}:
        out.append("registry: duplicate slug %s" % slug)
    for h in harnesses:
        slug = h.get("slug")
        for key in ("name", "slug", "artifact", "entrypoint", "data_class", "status"):
            if not h.get(key):
                out.append("registry: %s missing %s" % (slug or h, key))
        if h.get("status") not in STATUSES:
            out.append("registry: %s unknown status %r" % (slug, h.get("status")))
        if h.get("data_class") not in DATA_CLASSES:
            out.append("registry: %s unknown data_class %r" % (slug, h.get("data_class")))
        if h.get("entrypoint") != "harnesses/%s" % slug:
            out.append("registry: %s entrypoint %r is not harnesses/%s" % (slug, h.get("entrypoint"), slug))
        if not (root / "harnesses" / str(slug) / "README.md").is_file():
            out.append("registry: %s has no harnesses/%s/README.md" % (slug, slug))

    for d in sorted(p for p in (root / "harnesses").iterdir() if p.is_dir()):
        if d.name not in slugs:
            out.append("harnesses/%s: not in registry.yaml" % d.name)
            continue
        samples = d / "samples"
        verdicts = sorted(samples.glob("*.verdict.json")) if samples.is_dir() else []
        if not verdicts and not (samples / "PENDING.md").is_file():
            out.append("harnesses/%s: no samples/*.verdict.json and no samples/PENDING.md" % d.name)
        for path in verdicts:
            rel = path.relative_to(root)
            try:
                verdict = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                out.append("%s: not JSON (%s)" % (rel, exc))
                continue
            for err in sorted(validator.iter_errors(verdict), key=lambda e: list(e.absolute_path)):
                out.append("%s: %s at /%s" % (rel, err.message, "/".join(map(str, err.absolute_path))))
            if isinstance(verdict, dict) and verdict.get("harness") != d.name:
                out.append("%s: harness is %r, expected %r" % (rel, verdict.get("harness"), d.name))
            out.extend("%s: %s" % (rel, p) for p in coverage_problems(verdict))
            out.extend("%s: %s" % (rel, p) for p in loop_problems(verdict))
    return out


def coverage_problems(verdict):
    if not isinstance(verdict, dict) or not isinstance(verdict.get("coverage"), dict):
        return []
    rows = [c for c in verdict.get("criteria", []) if isinstance(c, dict)]
    skipped = sorted(c.get("criterion") for c in rows if c.get("verdict") == "not_evaluated")
    judged = sorted(c.get("criterion") for c in rows if c.get("verdict") != "not_evaluated")
    out = []
    if sorted(verdict["coverage"].get("not_evaluated", [])) != skipped:
        out.append("coverage.not_evaluated %s != not_evaluated criteria %s"
                   % (sorted(verdict["coverage"].get("not_evaluated", [])), skipped))
    if sorted(verdict["coverage"].get("evaluated", [])) != judged:
        out.append("coverage.evaluated %s != evaluated criteria %s"
                   % (sorted(verdict["coverage"].get("evaluated", [])), judged))
    return out


def loop_problems(verdict):
    if not isinstance(verdict, dict) or verdict.get("overall") != "pass":
        return []
    try:
        state = loop_rule.round_state(verdict)
    except ValueError:
        return []  # the schema errors already say what is wrong with the document
    return ["overall is pass but %s criterion %s is %s" % (name, entry["criterion"], entry["verdict"])
            for name in loop_rule.RULE_SETS for entry in state[name]["blocking"]]


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("root", nargs="?", default=Path(__file__).resolve().parents[1])
    parser.add_argument("--registry")
    args = parser.parse_args(argv[1:])
    found = problems(args.root, args.registry)
    for line in found:
        print(line)
    print("contract: %s" % ("FAIL, %d problem(s)" % len(found) if found else "ok"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
