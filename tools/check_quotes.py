#!/usr/bin/env python3
"""Check that every quotation in the specification and the samples can be found in the source
its tag names.

Usage:
    python tools/check_quotes.py                              # framework/ and samples/, self-test
    python tools/check_quotes.py --ma DIR --ta DIR            # also MA / TA quotations
    python tools/check_quotes.py --list                       # print every quotation and its verdict
    python tools/check_quotes.py FILE...                      # only these files, no self-test

Needs PyYAML (pip install pyyaml).

A quotation is text inside "…", “…” or '…' (Markdown prose with code spans and fenced code
skipped; YAML string values and YAML comments). It is a *sourced* quotation when a source tag
(framework/README.md, source key; "Part 3" counts as P3) is attached to it. The first rule that
finds a tag wins:

1. a parenthesis right after it whose first clause starts with tags: `"…" (P1 §C)`,
   `"…" (AP, P2 §Step 2)`; one that starts with `§` takes the essay named earlier:
   `P2 says "…" (§The interface)`; or a tagged parenthesis right before it: `(DESIGN): "…"`;
2. the last tag before it in its clause or sentence (`P3 §X: "…"`, `AP: missing evidence "…"`,
   `P1 gives it as "…"`); inside a parenthesis with no tag, the tag the parenthesis belongs to:
   `P3 #1 (the probe; '…')`;
3. the first tag after it in the same clause: `"…", and "…" (P2 §Step 1).`, `"…" in Part 1`;
4. the line that introduces the list it is an item of; in YAML, the `source` value of the
   mapping it sits in;
5. the nearest tag earlier, else later, in the same paragraph or YAML value (not in a comment).

A quotation with no tag attached is not a citation (a field name, a placeholder, a phrase in
scare quotes) and is listed by --list only. A sourced quotation passes when every tag it carries
is a source this check can read and the quotation is found there:

- P1–P4: the essay; with `§Heading` only under that heading, with `P3 #n` only in story n, with
  an incident ID (`INC-…`, listed in Part 3's table) only in that incident's story;
- AP: the architecture page; DESIGN: docs/DESIGN.md;
- MA / TA: the cited lines of the cited file at the pinned commit (needs --ma / --ta; without
  them these quotations are counted as not checked, not as passing).

A quotation that names only FW or a ruling (R-1209, R-1210, R-1211) fails: those tags have no
text in this repository to check against, so the words cannot carry quotation marks.

Matching ignores case of the first letter, curly vs straight quotes, Markdown emphasis, line
breaks and runs of spaces. `...` / `…` and `[…]` inside a quotation are gaps: the pieces between
them must appear in the source in order.
"""

import argparse
import functools
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCAN = ("framework", "samples")
FIXTURES = ROOT / "tools" / "fixtures" / "quotes"
FILES = {"P1": "essays/part1-needs-hierarchy.md", "P2": "essays/part2-build.md",
         "P3": "essays/part3-mistakes.md", "P4": "essays/part4-outside.md",
         "AP": "docs/ang-architecture-2026-12-09.md", "DESIGN": "docs/DESIGN.md"}
PINS = {"MA": "5fe14fcb54f52cbd7814dc9af55e70140e1eb855",
        "TA": "3e1929b1c72a34ebc65893f0aba175f74e808cba"}       # = tools/check_arch_refs.py
NO_TEXT = {"FW", "R-1209", "R-1210", "R-1211"}

TAG = re.compile(
    r"\b(?:(P[1-4])(?:\s*§\s*|\s+#(?P<story>\d+))?"
    r"|(MA|TA) (?P<path>[\w./-]+\.[A-Za-z]+):(?P<spans>\d+(?:-\d+)?(?:, \d+(?:-\d+)?)*)"
    r"|(AP|DESIGN|FW|R-1209|R-1210|R-1211)"
    r"|(?:P3\s+)?(?P<inc>INC-[a-z0-9]+(?:-[a-z0-9]+)*))\b")
QUOTE = re.compile(r"\"([^\"\n]+?)\"|“([^”]+?)”|‘([^’]+?)’|(?<![\w'’])'([^'\n]+?)'(?![\w])")


# ---------------------------------------------------------------- normalizing and matching

def norm(s):
    s = (s.replace("’", "'").replace("‘", "'").replace("“", '"')
         .replace("”", '"').replace(" ", " ").replace("…", "..."))
    s = re.sub(r"(?<!\w)[*_`]+|[*_`]+(?!\w)", "", s)          # Markdown emphasis and code marks
    s = re.sub(r"\\\|", "|", s)
    return re.sub(r"\s+", " ", s).strip()


def pieces(quote):
    """The quotation cut at ellipses and bracketed insertions, outer punctuation stripped."""
    out = []
    for p in re.split(r"\s*(?:\.\.\.|\[[^\]]*\])\s*", norm(quote)):
        p = p.strip(" .,;:!?")
        if p:
            out.append(p)
    return out


def found(quote, text):
    """True when every piece of the quotation appears in `text`, in order."""
    hay, at = norm(text), 0
    for i, p in enumerate(pieces(quote)):
        k = hay.find(p, at)
        if k < 0 and i == 0:                                   # sentence-initial case may differ
            k = min((j for j in (hay.find(p[0].swapcase() + p[1:], at),) if j >= 0), default=-1)
        if k < 0:
            return False
        at = k + len(p)
    return bool(pieces(quote))


# ---------------------------------------------------------------- sources

def headings(text):
    """(level, keys, start, end) per heading; keys are the ways a heading may be cited."""
    hs = [(len(m.group(1)), m.group(2).strip(), m.start())
          for m in re.finditer(r"^(#{1,6})\s+(.+?)\s*$", text, re.M)]
    out = []
    for i, (lvl, h, start) in enumerate(hs):
        end = next((s for l2, _, s in hs[i + 1:] if l2 <= lvl), len(text))
        plain = norm(h)
        bare = re.sub(r"^\d+\.\s+", "", plain)
        out.append((lvl, {plain, bare, bare.split(":")[0]}, start, end))
    return out


def section(text, sec):
    """The text under the heading `sec` names, or None. As in check_samples.py, a reference may
    run on past the heading (`P1 §Evolution locks …`) or cut it short at a word boundary
    (`P2 §Step 3`); the longest heading that fits wins."""
    want, best = norm(sec), None
    for _, keys, start, end in headings(text):
        for k in keys:
            full = want.startswith(k) and not want[len(k):len(k) + 1].isalnum()
            lead = (len(want) >= 4 and k.startswith(want)
                    and not k[len(want):len(want) + 1].isalnum())
            score = len(k) if full else len(want) if lead else 0
            if score and (best is None or score > best[0]):
                best = (score, text[start:end])
    return best[1] if best else None


def story(text, n):
    for _, keys, start, end in headings(text):
        if any(re.match(rf"{n}\.\s", k) for k in keys):
            return text[start:end]
    return None


class Sources:
    def __init__(self, ma=None, ta=None):
        self.text = {t: (ROOT / f).read_text() for t, f in FILES.items()}
        self.repos = {"MA": ma, "TA": ta}
        self.cache = {}

    def arch(self, tag, path):
        key = (tag, path)
        if key not in self.cache:
            r = subprocess.run(["git", "-C", str(self.repos[tag]), "show", f"{PINS[tag]}:{path}"],
                               capture_output=True, text=True)
            self.cache[key] = r.stdout.splitlines() if r.returncode == 0 else None
        return self.cache[key]

    def check(self, quote, tag):
        """('ok' | 'fail' | 'skip', reason) for one quotation against one tag."""
        name = tag["name"]
        if name in NO_TEXT:
            return "fail", f"{name} has no text in this repository to quote from"
        if name in ("MA", "TA"):
            if not self.repos[name]:
                return "skip", f"{name} not checked (no --{name.lower()})"
            lines = self.arch(name, tag["path"])
            if lines is None:
                return "fail", f"{name} {tag['path']}: no such file at {PINS[name][:7]}"
            spans = []
            for span in tag["spans"].split(", "):
                lo, _, hi = span.partition("-")
                spans.append("\n".join(lines[int(lo) - 1:int(hi or lo)]))
            if found(quote, "\n".join(spans)):
                return "ok", f"{name} {tag['path']}:{tag['spans']}"
            if found(quote, "\n".join(lines)):
                return "fail", f"in {name} {tag['path']}, not at lines {tag['spans']}"
            return "fail", f"not in {name} {tag['path']}"
        text = self.text[name]
        if tag.get("inc"):
            row = re.search(rf"^\|\s*(\d+)\s*\|[^\n]*`{re.escape(tag['inc'])}`", text, re.M)
            if not row:
                return "fail", f"{tag['inc']}: no such incident ID in P3"
            part, where = story(text, int(row.group(1))), tag["inc"]
        elif tag.get("story"):
            part = story(text, tag["story"])
            where = f"P3 #{tag['story']}"
        elif tag.get("sec"):
            part = section(text, tag["sec"])
            where = f"{name} §{tag['sec']}"
        else:
            part, where = text, name
        if part is None:
            return "fail", f"{where}: no such section"
        if found(quote, part):
            return "ok", where
        if part is not text and found(quote, text):
            return "fail", f"in {name}, not under {where}"
        return "fail", f"not in {name}"


# ---------------------------------------------------------------- finding quotations

def tags_in(s):
    # "Part 3" and "docs/DESIGN.md" name sources too; rewrite them in place, same length.
    s = re.sub(r"\bPart ([1-4])\b", lambda m: f"P{m.group(1)}    ", s)
    s = re.sub(r"\bdocs/DESIGN\.md\b", "DESIGN        ", s)
    out = []
    for m in TAG.finditer(s):
        name = next((g for g in (m.group(1), m.group(3), m.group(6)) if g), "P3")
        sec = heading_ref(name, s[m.end():]) if m.group(0).rstrip().endswith("§") else None
        out.append({"name": name, "sec": sec, "story": m.group("story"), "inc": m.group("inc"),
                    "path": m.group("path"), "spans": m.group("spans"), "end": m.end(),
                    "start": m.start()})
    return out


def heading_ref(name, rest):
    """The heading a `§` reference names, read as check_samples.py reads it: the longest heading
    the text starts with, else a heading the text cuts short at a word boundary."""
    rest = norm(rest[:160])
    keys = heading_keys(name)
    full = [k for k in keys if rest.startswith(k) and not rest[len(k):len(k) + 1].isalnum()]
    if full:
        return max(full, key=len)
    short = re.split(r"[(),;.|\"`:]", rest)[0].strip()
    lead = [k for k in keys if len(short) >= 4 and k.startswith(short)
            and not k[len(short):len(short) + 1].isalnum()]
    return max(lead, key=len) if lead else short


@functools.lru_cache(maxsize=None)
def heading_keys(name):
    return [k for _, ks, _, _ in headings((ROOT / FILES[name]).read_text()) for k in ks]


def blank(s, pattern):
    """`s` with every match of `pattern` replaced by spaces, so that offsets stay put."""
    return re.sub(pattern, lambda m: " " * len(m.group(0)), s)


def masked(s, keep=None, quotes=True):
    """`s` with quotations and balanced parentheses blanked out (iterated for nesting). A
    parenthesis that encloses position `keep` stays."""
    if quotes:
        s = blank(s, QUOTE)
    while True:
        t = re.sub(r"\([^()]*\)", lambda m: m.group(0) if keep is not None and
                   m.start() < keep < m.end() else " " * len(m.group(0)), s)
        if t == s:
            return s
        s = t


def paren_at(unit, i):
    """The content of the parenthesis that opens at unit[i]."""
    depth = 0
    for j in range(i, len(unit)):
        depth += {"(": 1, ")": -1}.get(unit[j], 0)
        if depth == 0:
            return unit[i + 1:j]
    return unit[i + 1:]


def lead_tags(par, unit, qstart):
    """The tags a parenthesis names first, or None. `(§X)` takes the essay named earlier."""
    semi = blank(par, QUOTE).find(";")
    par = par if semi < 0 else par[:semi]             # `(P2 §Evaluator; AP: …)`: the first clause
    lead = par.lstrip()
    tags = tags_in(par)
    if tags and tags[0]["start"] == len(par) - len(lead):
        return tags
    if lead.startswith("§"):
        before = [t for t in tags_in(masked(unit[:qstart])) if t["name"] in ("P1", "P2", "P3", "P4")]
        if before:
            return tags_in(before[-1]["name"] + " " + lead)
    return None


SENTENCE = re.compile(r"[.!?]\s+(?=[A-Z\"“(])")


def attach(unit, qstart, qend, intro="", near=True):
    """The tags attached to the quotation unit[qstart:qend]: the rules of the module doc."""
    # 1. a citation parenthesis right after it, or right before it and its colon
    k = re.match(r"[.,]?\s*\(", unit[qend:])
    if k:
        tags = lead_tags(paren_at(unit, qend + k.end() - 1), unit, qstart)
        if tags:
            return tags
    k = re.search(r"\(([^()]*)\)\s*:\s*$", unit[:qstart])
    if k:
        tags = lead_tags(k.group(1), unit, qstart)
        if tags:
            return tags
    # 2. the last tag before it in its clause; inside an open parenthesis, then its owner's
    m = masked(unit, qstart)
    end = qstart
    while True:
        head = m[:end]
        cut = max(head.rfind(";"), head.rfind("|"), head.rfind("("),
                  max((x.end() - 1 for x in SENTENCE.finditer(head)), default=-1))
        tags = tags_in(head[cut + 1:])
        if tags:
            return [tags[-1]]
        if cut >= 0 and head[cut] == "(":
            end = cut
            continue
        break
    # 3. the first tag later in the same clause: `"…", and "…" (P2 §Step 1).`, `"…" in Part 1`
    tail = masked(unit, qstart, quotes=False)[qend:]
    stop = min([j for j in (tail.find(c) for c in ";|)") if j >= 0]
               + [x.start() + 1 for x in SENTENCE.finditer(tail)][:1] + [len(tail)])
    for k in re.finditer(r"\(", unit[qend:qend + stop + 1]):
        tags = lead_tags(paren_at(unit, qend + k.start()), unit, qstart)
        if tags:
            return tags
    tags = tags_in(blank(tail[:stop], QUOTE))
    if tags:
        return [tags[0]]
    # 4. the line that introduces a list, or the `source` of the YAML mapping it sits in;
    # 5. the nearest tag earlier, then later, in the same paragraph or field (not in a comment)
    tags = tags_in(blank(intro, QUOTE))
    if tags or not near:
        return tags[-1:]
    tags = tags_in(blank(unit[:qstart], QUOTE))
    if tags:
        return [tags[-1]]
    tags = tags_in(blank(unit[qend:], QUOTE))
    return [tags[0]] if tags else []


def md_units(text):
    """(line, unit, intro, True) for Markdown: paragraphs, list items and table rows, no code."""
    text = re.sub(r"^```.*?^```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.M | re.S)
    lines = text.split("\n")
    units, cur, start, intro, prev_para = [], [], 0, "", ""

    def flush():
        nonlocal cur
        if cur:
            units.append((start + 1, "\n".join(cur), intro, True))
        cur = []

    for n, line in enumerate(lines):
        line = re.sub(r"`[^`\n]*`", lambda m: " " * len(m.group(0)), line)
        item = re.match(r"\s*(?:[-*]|\d+\.)\s", line)
        if not line.strip():
            flush()
            if not item and units and not re.match(r"\s*(?:[-*]|\d+\.)\s", lines[units[-1][0] - 1]):
                prev_para = units[-1][1]
            continue
        if line.lstrip().startswith("|") or line.lstrip().startswith("#") or item:
            flush()
            if item and not intro:
                intro = prev_para if prev_para.rstrip().endswith(":") else ""
            if not item:
                intro = ""
            start, cur = n, [line]
            if line.lstrip().startswith(("|", "#")):
                flush()
            continue
        if not cur:
            start = n
            intro = "" if not (n and re.match(r"\s{2,}", line)) else intro
        cur.append(line)
    flush()
    return units


def yaml_units(path, text):
    """(line, unit, source, is_scalar) for every YAML string scalar and every YAML comment;
    `source` is the `source` value of the innermost mapping the scalar or comment sits in."""
    units, spans = [], []
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        root = None

    def walk(node, src):
        if isinstance(node, yaml.ScalarNode):
            if isinstance(node.value, str) and node.tag.endswith(":str"):
                units.append((node.start_mark.line + 1, node.value, src, True))
        elif isinstance(node, yaml.SequenceNode):
            for v in node.value:
                walk(v, src)
        elif isinstance(node, yaml.MappingNode):
            own = next((v.value for k, v in node.value if getattr(k, "value", None) == "source"
                        and isinstance(v, yaml.ScalarNode)), "")
            if own:
                spans.append((node.start_mark.line, node.end_mark.line, own))
            for k, v in node.value:
                walk(v, "" if getattr(k, "value", None) == "source" else own or src)

    if root is not None:
        walk(root, "")
    for n, line in enumerate(text.split("\n")):
        m = re.search(r"(?:^|\s)#\s(.*)$", re.sub(r"\"[^\"]*\"|'[^']*'", lambda q: "x" * len(q.group(0)), line))
        if m:
            inner = [sp for sp in spans if sp[0] <= n <= sp[1]]
            src = min(inner, key=lambda sp: sp[1] - sp[0])[2] if inner else ""
            units.append((n + 1, line[m.start(1):], src, False))
    return units


def quotations(path, text=None):
    text = path.read_text() if text is None else text
    units = yaml_units(path, text) if path.suffix in (".yaml", ".yml") else md_units(text)
    out = []
    for line, unit, intro, near in units:
        flat = unit.replace("\n", " ")              # same offsets; quotations may wrap lines
        for m in QUOTE.finditer(flat):
            q = next(g for g in m.groups() if g is not None)
            if not re.search(r"[A-Za-z]{2}", q):
                continue
            out.append({"file": path, "line": line + unit.count("\n", 0, m.start()), "quote": q,
                        "tags": attach(flat, m.start(), m.end(), intro.replace("\n", " "), near)})
    return out


# ---------------------------------------------------------------- driver

def verdict(src, q):
    results = [(t, *src.check(q["quote"], t)) for t in q["tags"]]
    if any(r == "fail" for _, r, _ in results):
        return "FAIL", results
    if any(r == "skip" for _, r, _ in results):
        return "skip", results
    return "ok", results


def label(t):
    if t["name"] in ("MA", "TA"):
        return f"{t['name']} {t['path']}:{t['spans']}"
    if t.get("inc"):
        return t["inc"]
    if t.get("story"):
        return f"P3 #{t['story']}"
    return f"{t['name']} §{t['sec']}" if t.get("sec") else t["name"]


def scan_files(args):
    if args:
        return [Path(a).resolve() for a in args]
    out = []
    for entry in SCAN:
        out += sorted(f for f in (ROOT / entry).rglob("*") if f.suffix in (".md", ".yaml"))
    return out


def self_test(src):
    """Every fixture names, in an `expect:` line, how many of its quotations must fail."""
    ok = True
    for f in sorted(FIXTURES.glob("*")):
        m = re.search(r"expect: (\d+) fail", f.read_text())
        want = int(m.group(1)) if m else None
        got = sum(verdict(src, q)[0] == "FAIL" for q in quotations(f) if q["tags"])
        hit = got == want
        ok &= hit
        print(f"  {'ok ' if hit else 'MISS'} {f.relative_to(ROOT)}  expect {want} fail, got {got}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--ma", type=Path, help="a clone of mira-architecture")
    ap.add_argument("--ta", type=Path, help="a clone of tetra-architecture")
    ap.add_argument("--list", action="store_true", help="print every quotation and its verdict")
    a = ap.parse_args()
    src = Sources(a.ma, a.ta)

    counts = {"ok": 0, "FAIL": 0, "skip": 0, "untagged": 0}
    for f in scan_files(a.files):
        rel = f.relative_to(ROOT) if f.is_relative_to(ROOT) else f
        for q in quotations(f):
            short = q["quote"] if len(q["quote"]) <= 70 else q["quote"][:67] + "..."
            if not q["tags"]:
                counts["untagged"] += 1
                if a.list:
                    print(f"  --    {rel}:{q['line']}  \"{short}\"  (no source tag: not a citation)")
                continue
            v, results = verdict(src, q)
            counts[v] += 1
            if a.list or v == "FAIL":
                why = "; ".join(f"{label(t)}: {reason}" for t, r, reason in results
                                if v == "ok" or r != "ok")
                print(f"  {v:5} {rel}:{q['line']}  \"{short}\"  [{why}]")
    print(f"quotations: {counts['ok'] + counts['FAIL'] + counts['skip']} sourced — "
          f"{counts['ok']} found, {counts['FAIL']} not found, {counts['skip']} not checked; "
          f"{counts['untagged']} without a source tag")
    failed = counts["FAIL"] > 0
    if not a.files:
        print("self-test (each fixture must fail exactly as many quotations as it says):")
        failed |= not self_test(src)
    print("PASS" if not failed else "FAIL")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
