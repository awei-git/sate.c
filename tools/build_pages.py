"""Build the HTML page of each essay from its markdown.

    python tools/build_pages.py            # writes docs/part*.html
    python tools/build_pages.py --check    # exit 1 when a page on disk is not what the markdown builds

The markdown in docs/ is the text of an essay; its page is that text in the layout of the
published posts. The layout (the <head> with its styles, the top bar, the footer) is taken from
docs/index.html, which is kept by hand, so the five pages share one stylesheet.

Needs pandoc on the path; nothing else. tools/check_docs.py, which needs nothing, is what CI runs:
it fails when a page and its markdown do not say the same thing.
"""
import html
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
PUBLISHED = re.compile(r"^\*\*Published\*\* on Substack, (\d{4})-(\d{2})-(\d{2}):", re.M)
TABLE_SCRIPT = """<script>
  // Label every table cell with its column header so the stacked
  // narrow-screen layout keeps each value's meaning.
  document.querySelectorAll('article table').forEach(function (table) {
    var heads = Array.prototype.map.call(
      table.querySelectorAll('thead th'),
      function (th) { return th.textContent.trim(); }
    );
    table.querySelectorAll('tbody tr').forEach(function (tr) {
      Array.prototype.forEach.call(tr.children, function (td, i) {
        if (heads[i]) td.setAttribute('data-label', heads[i]);
      });
    });
  });
</script>
"""


def pandoc(markdown: str) -> str:
    done = subprocess.run(["pandoc", "-f", "gfm", "-t", "html", "--wrap=none", "--columns=100000"],
                          input=markdown, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"pandoc failed: {done.stderr.strip()}")
    return done.stdout


def inline(markdown: str) -> str:
    """One line of markdown as HTML, without the paragraph around it."""
    return re.sub(r"^<p>(.*)</p>\s*$", r"\1", pandoc(markdown), flags=re.S)


def head_of(text: str) -> tuple:
    """(title, subtitle, the rest) of an essay's markdown: a '# ' line, then one line all in italics."""
    found = re.match(r"# (.+)\n\n\*(.+)\*\n\n", text)
    if not found:
        sys.exit("an essay opens with '# Title', a blank line, and its subtitle in italics")
    return found.group(1), found.group(2), text[found.end():]


def figure(match: re.Match) -> str:
    """An image or a block of code, with the line in italics under it as its caption."""
    shown, caption = match.group(1), match.group(2)
    return f"<figure>{shown}" + (f"<figcaption>{caption}</figcaption>" if caption else "") + "</figure>"


def table(match: re.Match) -> str:
    """A table in the wrapper that lets it scroll on a phone; one with long cells is given more width."""
    body = match.group(0)
    columns = len(re.findall(r"<th\b", body))
    cells = [len(re.sub(r"<[^>]+>", "", cell)) for cell in re.findall(r"<td[^>]*>(.*?)</td>", body, flags=re.S)]
    mean = sum(cells) / max(len(cells), 1)
    wide = (columns >= 4 and mean >= 15) or (columns >= 3 and mean >= 40)
    opening = '<table class="wide">' if wide else "<table>"
    return '<div class="tw tw-real">' + opening + body[len("<table>"):] + "</div>"


def article(markdown: str) -> str:
    """The essay's body as the pages mark it up: figures with captions, tables in a scrolling wrapper."""
    body = pandoc(markdown)
    body = re.sub(r"<colgroup>.*?</colgroup>\n?", "", body, flags=re.S)
    body = re.sub(r'<tr class="(?:header|odd|even)">', "<tr>", body)
    body = re.sub(r'<pre class="(\w+)"><code>', lambda m: "<pre><code>" if m.group(1) == "text"
                  else f'<pre><code class="language-{m.group(1)}">', body)
    caption = r"\n<p><em>((?:(?!</p>).)*)</em></p>"
    body = re.sub(r"<p>(<img [^>]*/>)</p>(?:" + caption + ")?", figure, body, flags=re.S)
    body = re.sub(r"(<pre>(?:(?!</pre>).)*</pre>)" + caption, figure, body, flags=re.S)
    body = re.sub(r"<table>.*?</table>", table, body, flags=re.S)
    body = re.sub(r'href="(part\d[\w-]*)\.md(#[^"]*)?"', lambda m: f'href="{m.group(1)}.html{m.group(2) or ""}"', body)
    return body


def shell() -> tuple:
    """(head, top bar, footer) of docs/index.html, which every page repeats."""
    index = (DOCS / "index.html").read_text(encoding="utf-8")
    parts = [re.search(pattern, index, flags=re.S) for pattern in
             (r"<!doctype html>.*?</head>\n", r'<header class="topbar">.*?</header>\n', r'<footer class="endnote">.*?</footer>\n')]
    if not all(parts):
        sys.exit("docs/index.html: the head, the top bar or the footer was not found")
    return tuple(part.group(0) for part in parts)


def build(essays: list) -> dict:
    """{page path: page text} for every essay, each with links to its neighbours."""
    head, topbar, footer = shell()
    publication = re.search(r"<title>.*? - (.*?)</title>", head).group(1)
    read = []
    for path in essays:
        title, subtitle, rest = head_of(path.read_text(encoding="utf-8"))
        published = PUBLISHED.search(rest)
        day = date(*map(int, published.groups())) if published else None
        read.append({"path": path, "title": title, "subtitle": subtitle, "rest": rest,
                     "date": f"{day:%b} {day.day}, {day.year}" if day else "Draft",
                     "short": title.split(": ", 1)[-1]})
    pages = {}
    for at, essay in enumerate(read):
        before = read[at - 1] if at else None
        after = read[at + 1] if at + 1 < len(read) else None
        left = (f'<a href="{before["path"].stem}.html">&larr; Part {at}: {html.escape(before["short"], quote=False)}</a>'
                if before else "")
        right = (f'<a href="{after["path"].stem}.html">Part {at + 2}: {html.escape(after["short"], quote=False)} &rarr;</a>'
                 if after else "")
        page = (
            re.sub(r"<title>.*?</title>", lambda m: f"<title>{html.escape(essay['title'], quote=False)} - {publication}</title>", head)
            + "<body>\n" + topbar + "\n<article>\n"
            + f'<h1 class="post-title">{inline(essay["title"])}</h1>\n'
            + f'<p class="subtitle"><em>{inline(essay["subtitle"])}</em></p>\n'
            + '<div class="byline">\n  <span class="avatar">M</span>\n'
            + f'  <span><span class="name">Mira</span><br /><span class="date">{essay["date"]}</span></span>\n</div>\n'
            + article(essay["rest"])
            + "</article>\n\n"
            + f'<nav class="pager" aria-label="Series">\n  <span class="prev">{left}</span>\n'
            + '  <span class="mid"><a href="index.html">All four parts</a></span>\n'
            + f'  <span class="next">{right}</span>\n</nav>\n'
            + footer + TABLE_SCRIPT + "</body>\n</html>\n"
        )
        pages[essay["path"].with_suffix(".html")] = page
    return pages


def main() -> int:
    pages = build(sorted(DOCS.glob("part*.md")))
    if "--check" in sys.argv[1:]:
        stale = [path.name for path, text in pages.items()
                 if not path.exists() or path.read_text(encoding="utf-8") != text]
        for name in stale:
            print(f"  docs/{name} is not what its markdown builds; run python tools/build_pages.py")
        print(f"pages: {len(pages)} essays, {len(stale)} stale")
        return 1 if stale else 0
    for path, text in pages.items():
        path.write_text(text, encoding="utf-8")
        print(f"docs/{path.name}  {len(text)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
