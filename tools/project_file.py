#!/usr/bin/env python3
"""The project-file template: make a blank project file from it, check a file against it.

    python tools/project_file.py new NAME [-o FILE]     a blank project file with every key
    python tools/project_file.py check FILE [FILE ...]  same keys, same order, right types
    python tools/project_file.py diff FILE FILE         where two files differ in structure

framework/project.template.json is the one template. Every project file has exactly its keys,
in its order, at every level; two project files differ in content, never in structure.

How the template is read:
  a fixed value (1, "project", "json/1")  the file must hold the same value
  "<string>" "<int>" "<number>" "<bool>"  a value of that type; "|null" allows null
  "<any>"                                 any JSON value
  "<enum:a|b|c>"                          one of the listed strings; "<enum?:...>" also allows null
  [item]                                  a list; every element has the shape of `item`
  {"*": value}                            a map with any keys; every value has the shape of `value`
  {...}                                   an object with exactly these keys, in this order
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "framework" / "project.template.json"


def template() -> dict:
    return json.loads(TEMPLATE.read_text())


def is_leaf(t) -> bool:
    return isinstance(t, str) and t.startswith("<") and t.endswith(">")


def is_map(t) -> bool:
    return isinstance(t, dict) and list(t) == ["*"]


def _leaf_ok(t: str, v) -> bool:
    body = t[1:-1]
    if body.startswith("enum?:"):
        return v is None or v in body[6:].split("|")
    if body.startswith("enum:"):
        return v in body[5:].split("|")
    for kind in body.split("|"):
        if kind == "any":
            return True
        if kind == "null" and v is None:
            return True
        if kind == "string" and isinstance(v, str):
            return True
        if kind == "bool" and isinstance(v, bool):
            return True
        if kind == "int" and isinstance(v, int) and not isinstance(v, bool):
            return True
        if kind == "number" and isinstance(v, (int, float)) and not isinstance(v, bool):
            return True
    return False


def conforms(t, v, path="") -> list:
    """Problems that keep `v` from having the template's structure at `path`."""
    here = path or "(top)"
    if is_leaf(t):
        return [] if _leaf_ok(t, v) else [f"{here}: {json.dumps(v)[:60]} is not {t}"]
    if isinstance(t, list):
        if not isinstance(v, list):
            return [f"{here}: expected a list"]
        return [p for i, item in enumerate(v) for p in conforms(t[0], item, f"{path}[{i}]")]
    if is_map(t):
        if not isinstance(v, dict):
            return [f"{here}: expected an object"]
        return [p for k, item in v.items() for p in conforms(t["*"], item, f"{path}.{k}")]
    if isinstance(t, dict):
        if not isinstance(v, dict):
            return [f"{here}: expected an object"]
        if list(v) != list(t):
            missing = [k for k in t if k not in v]
            extra = [k for k in v if k not in t]
            what = "; ".join(x for x in (
                f"missing {missing}" if missing else "", f"not in the template {extra}" if extra else "",
                "keys out of order" if not missing and not extra else "") if x)
            return [f"{here}: {what}"]
        return [p for k in t for p in conforms(t[k], v[k], f"{path}.{k}" if path else k)]
    return [] if v == t else [f"{here}: must be {json.dumps(t)}"]


def blank(t, name=None):
    """A project file with every key and no content."""
    if is_leaf(t):
        return None
    if isinstance(t, list):
        return []
    if is_map(t):
        return {}
    if isinstance(t, dict):
        return {k: (name if k == "name" and name else blank(v)) for k, v in t.items()}
    return t


def item(path: str, **values):
    """One element for the list or map at `path` in the template, every key present.
    Keys not given are null (lists and maps empty); a key the template lacks is an error."""
    t = template()
    for part in path.split("."):
        t = t[part]
        while isinstance(t, list) or is_map(t):
            t = t[0] if isinstance(t, list) else t["*"]
    return fill(t, values, path)


def fill(t, values, path=""):
    unknown = [k for k in values if k not in t]
    if unknown:
        raise KeyError(f"{path}: the template has no key {unknown}")
    out = {}
    for k, sub in t.items():
        if k in values:
            v = values[k]
            out[k] = fill(sub, v, f"{path}.{k}") if (
                isinstance(sub, dict) and not is_map(sub) and isinstance(v, dict)) else v
        else:
            out[k] = blank(sub)
    return out


def shape(v, depth=0):
    """The structure of a value with the content removed, for `diff`."""
    if isinstance(v, dict):
        return {k: shape(x) for k, x in v.items()}
    if isinstance(v, list):
        return [shape(v[0])] if v else []
    return type(v).__name__


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new"); n.add_argument("name"); n.add_argument("-o", "--out", type=Path)
    c = sub.add_parser("check"); c.add_argument("files", nargs="+", type=Path)
    d = sub.add_parser("diff"); d.add_argument("a", type=Path); d.add_argument("b", type=Path)
    a = ap.parse_args()
    t = template()
    if a.cmd == "new":
        text = json.dumps(blank(t, a.name), indent=2) + "\n"
        if a.out:
            a.out.write_text(text)
        else:
            sys.stdout.write(text)
        return 0
    if a.cmd == "check":
        bad = 0
        for f in a.files:
            problems = conforms(t, json.loads(f.read_text()))
            print(f"{'ok  ' if not problems else 'FAIL'} {f}")
            for p in problems[:40]:
                print(f"     {p}")
            bad += bool(problems)
        return 1 if bad else 0
    pa, pb = (conforms(t, json.loads(f.read_text())) for f in (a.a, a.b))
    if pa or pb:
        print("one of the files does not conform to the template; run check first")
        return 1
    print("same structure: both files have the template's keys at every level")
    return 0


if __name__ == "__main__":
    sys.exit(main())
