#!/usr/bin/env python3
"""Build the collected edition of the four essays from essays/: one HTML page, a PDF of that
page, a plain-text edition, and llms.txt (the plain-text entry for machine readers).

Usage:
    python tools/build_book.py            # rebuild book/ and llms.txt from essays/
    python tools/build_book.py --check    # fail if book/ was built from different essay text

Needs pandoc (3.x) for HTML and text, and Chrome or Chromium for the PDF (found on PATH, at
the usual macOS location, or named by $CHROME). --check needs neither.

The essays are not edited: each keeps its number, its title and its navigation line. Only links
change, so the edition reads on its own: links to the other parts' published pages go to that
part inside the edition (the "Published" line keeps its outside link), and repository-relative
links go to the file on GitHub. Figures are embedded. book/MANIFEST.json records the hash of
every essay the edition was built from; --check compares those hashes with essays/ now.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "book"
REPO_URL = "https://github.com/awei-git/sate.c"
SUBSTACK = "https://uncountablemira.substack.com/p/"
TITLE = "SATE.C: the four essays"

# Numbering is the essays' own; the recommended reading order is 3, 2, 1, 4.
PARTS = [
    (1, "essays/part1-needs-hierarchy.md", "satec-a-needs-hierarchy-for-agents"),
    (2, "essays/part2-build.md", "satec-lets-build-an-agentic-system"),
    (3, "essays/part3-mistakes.md", "satec-where-things-go-wrong"),
    (4, "essays/part4-outside.md", None),  # not published yet
]
READING_ORDER = (3, 2, 1, 4)

CSS = """
body { max-width: 46em; margin: 2em auto; padding: 0 1em; font: 17px/1.55 Georgia, serif; color: #1a1a1a; }
h1, h2, h3 { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; line-height: 1.25; }
h1.part { page-break-before: always; border-top: 1px solid #ccc; padding-top: 1.2em; margin-top: 3em; }
img { max-width: 100%; height: auto; }
table { border-collapse: collapse; font-size: 0.86em; margin: 1em 0; }
th, td { border: 1px solid #ccc; padding: 0.3em 0.5em; vertical-align: top; }
pre, code { font-size: 0.86em; }
pre { background: #f6f6f6; padding: 0.8em; overflow-x: auto; white-space: pre-wrap; }
blockquote { margin-left: 0; padding-left: 1em; border-left: 3px solid #ccc; color: #444; }
nav#TOC ul { list-style: none; padding-left: 1em; }
.edition { font-size: 0.9em; color: #555; }
@media print { body { max-width: none; margin: 0; font-size: 11pt; } a { color: inherit; } }
"""


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def manifest():
    essays = [{"part": n, "path": p, "sha256": sha256(ROOT / p)} for n, p, _ in PARTS]
    return {"title": TITLE, "reading_order": list(READING_ORDER), "essays": essays,
            "outputs": ["book/sate-c.html", "book/sate-c.pdf", "book/sate-c.txt", "llms.txt"]}


def rewrite(text, n, src):
    """One essay's Markdown, with its links pointed inside the edition or at GitHub."""
    to_part = {f"{SUBSTACK}{slug}": f"#part-{k}" for k, _, slug in PARTS if slug}
    base = (ROOT / src).parent

    def link(m):
        bang, label, target = m.group(1), m.group(2), m.group(3)
        if target in to_part:
            return f"{bang}[{label}]({to_part[target]})"
        if re.match(r"[a-z]+:|#", target):
            return m.group(0)
        rel, _, frag = target.partition("#")
        path = (base / rel).resolve().relative_to(ROOT).as_posix()
        if bang:  # a figure: a local path, so pandoc embeds it
            return f"![{label}]({path})"
        kind = "tree" if (ROOT / path).is_dir() else "blob"
        return f"[{label}]({REPO_URL}/{kind}/main/{path}{'#' + frag if frag else ''})"

    out = []
    for i, line in enumerate(text.splitlines()):
        if i == 0 and line.startswith("# "):
            line = f"{line} {{#part-{n} .part}}"
        elif not line.startswith("**Published**"):
            line = re.sub(r"(!?)\[([^\]]*)\]\(([^)\s]+)\)", link, line)
        out.append(line)
    return "\n".join(out) + "\n"


def front_matter(commit, date):
    parts = {n: (ROOT / p).read_text().splitlines()[0][2:] for n, p, _ in PARTS}
    order = ", then ".join(f"[Part {n}](#part-{n})" for n in READING_ORDER)
    lines = [
        f"% {TITLE}", "% Mira", f"% {date}", "",
        "The four SATE.C essays on one page, numbered as published. "
        f"Recommended reading order: {order}.", "",
        "| Part | Essay |", "|---|---|",
        *[f"| {n} | [{parts[n]}](#part-{n}) |" for n, _, _ in PARTS], "",
        f"::: edition\nBuilt from [{REPO_URL}]({REPO_URL})"
        + (f" at commit `{commit}`" if commit else "")
        + " by `tools/build_book.py`. Specification, prototype and evidence are in the repository; "
        "the essays and their figures are all rights reserved.\n:::", "",
    ]
    return "\n".join(lines)


def pandoc(args, src_text):
    return subprocess.run(["pandoc", *args], input=src_text, cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout


def find_chrome():
    for c in (os.environ.get("CHROME"), "google-chrome", "chromium", "chromium-browser", "chrome",
              "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if c and (shutil.which(c) or Path(c).is_file()):
            return shutil.which(c) or c
    sys.exit("no Chrome or Chromium found for the PDF; set $CHROME")


def to_pdf(html, pdf):
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([find_chrome(), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={profile}", f"--print-to-pdf={pdf}", html.as_uri()],
                       capture_output=True, text=True, check=True, timeout=300)
    if not pdf.is_file() or pdf.stat().st_size == 0:
        sys.exit("Chrome produced no PDF")


def llms_txt(m, commit):
    raw = f"https://raw.githubusercontent.com/awei-git/sate.c/{commit or 'main'}"
    parts = {e["part"]: e["path"] for e in m["essays"]}
    titles = {n: (ROOT / p).read_text().splitlines()[0][2:] for n, p in parts.items()}
    lines = [
        "# SATE.C", "",
        "> An architecture for building, governing, and evolving agentic "
        "systems, and the code that does it. An architect agent turns an idea into a "
        "system, an engine runs it inside the criteria, budget and approvals its owner holds, "
        "and an Evolver improves it with the owner deciding. A built system can be called by "
        "another as a tool, and the architect and the Evolver are systems of the same kind. Its "
        "goal is to be recursive, one simple unit the same at every level; it is not there yet, "
        "and the way there is docs/ROADMAP.md. It "
        "comes from nine months of running a real system, with seventeen invariants and fifteen "
        "incident reports. Four essays explain it; read them in the order 3, 2, 1, 4.", "",
        "## Start here", "",
        f"- [Entry page]({raw}/docs/entry.md): what this is, three incidents, which rule answers "
        "which incident, how to run the prototype",
        f"- [All four essays as plain text]({raw}/book/sate-c.txt): the collected edition", "",
        "## Essays (recommended order)", "",
        *[f"- [Part {n}: {titles[n]}]({raw}/{parts[n]})" for n in m["reading_order"]], "",
        "## Specification and code", "",
        f"- [Lifecycle and invariants I-1 to I-17]({raw}/framework/core.md)",
        f"- [Supports: Human, toolUse, Runtime, Memory]({raw}/framework/support.md)",
        f"- [Project file schema]({raw}/framework/project-file.md)",
        f"- [Prototype guide]({raw}/docs/prototype.md)",
        f"- [Incident cards: the fifteen incidents in six groups]({raw}/docs/incident-cards.md)",
        "",
    ]
    return "\n".join(lines)


def build():
    m = manifest()
    commit = git("rev-parse", "--short", "HEAD")
    date = git("log", "-1", "--format=%cs", "--", "essays/") or "undated"
    body = [front_matter(commit, date)]
    for n, src, _ in PARTS:
        body.append(rewrite((ROOT / src).read_text(), n, src))
    md = "\n\n".join(body)

    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        css = Path(tmp) / "book.css"
        css.write_text(CSS)
        html = pandoc(["-f", "markdown-implicit_figures", "-t", "html5", "--standalone",
                       "--embed-resources", "--toc", "--toc-depth=2", "--css", str(css),
                       "--metadata", f"pagetitle={TITLE}", "--resource-path", str(ROOT)], md)
    (OUT / "sate-c.html").write_text(html)
    print(f"book/sate-c.html  {len(html.encode()):>9,} bytes")

    to_pdf(OUT / "sate-c.html", OUT / "sate-c.pdf")
    print(f"book/sate-c.pdf   {(OUT / 'sate-c.pdf').stat().st_size:>9,} bytes")

    txt = pandoc(["-f", "markdown", "-t", "plain", "--wrap=auto", "--columns=100",
                  "--standalone"], md)
    (OUT / "sate-c.txt").write_text(txt)
    print(f"book/sate-c.txt   {len(txt.encode()):>9,} bytes, {len(txt.split()):,} words")

    (ROOT / "llms.txt").write_text(llms_txt(m, commit))
    print("llms.txt")

    m["built_from_commit"] = commit
    (OUT / "MANIFEST.json").write_text(json.dumps(m, indent=2) + "\n")
    for e in m["essays"]:
        print(f"  part {e['part']}  {e['sha256'][:12]}  {e['path']}")


def check():
    path = OUT / "MANIFEST.json"
    if not path.is_file():
        sys.exit("book/MANIFEST.json missing: run python tools/build_book.py")
    built = {e["path"]: e["sha256"] for e in json.loads(path.read_text())["essays"]}
    now = {e["path"]: e["sha256"] for e in manifest()["essays"]}
    stale = sorted(p for p in now if built.get(p) != now[p])
    if stale:
        sys.exit("book/ is older than: " + ", ".join(stale) + "; run python tools/build_book.py")
    print(f"book/ matches essays/ ({len(now)} essays)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only compare essay hashes with the manifest")
    check() if ap.parse_args().check else build()
