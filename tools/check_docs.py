"""Check the documents: the README, the essays in docs/ and their HTML pages.

    python tools/check_docs.py

1. Every link and image in README.md and docs/*.md that points inside the repository points at
   something that exists.
2. Every essay exists twice, as docs/<name>.md and docs/<name>.html, and docs/index.html links to
   each HTML page.
3. The two forms of an essay say the same thing: the same paragraphs in the same order, and the
   same figures. Markup is not compared, only the words.
Exits 1 with every problem listed.
"""
import html.parser
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SRC = re.compile(r"(?:src|srcset|href)=\"([^\"]+)\"")


def targets(text: str) -> list:
    return LINK.findall(text) + SRC.findall(text)


def broken_links(path: Path) -> list:
    problems = []
    for target in targets(path.read_text()):
        if re.match(r"[a-z]+:", target) or target.startswith("#"):
            continue                                   # another site, or a place on the same page
        local = (path.parent / target.split("#")[0].split("?")[0]).resolve()
        if not local.exists():
            problems.append(f"{path.relative_to(ROOT)}: {target} does not exist")
    return problems


def words(text: str) -> str:
    """Text reduced to what a reader reads: one space between words, plain quotes and dashes."""
    text = unicodedata.normalize("NFKC", text)
    for a, b in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'), ("–", "-"), ("—", "-"),
                 ("…", "..."), (" ", " ")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def markdown_blocks(text: str) -> tuple:
    """(paragraphs, images) of a markdown essay, markup removed."""
    images = [Path(t).name for t in re.findall(r"!\[[^\]]*\]\(([^)\s]+)", text)]
    text = re.sub(r"```.*?```", lambda m: "\n\n" + m.group(0).strip("`") + "\n\n", text, flags=re.S)
    blocks = []
    for block in re.split(r"\n\s*\n", text):
        block = re.sub(r"!\[([^\]]*)\]\([^)]*\)", "", block)                    # an image is not text
        block = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", block)                  # a link reads as its words
        block = re.sub(r"<[^>]+>", "", block)
        block = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", block, flags=re.M)
        block = re.sub(r"^\s*\|?[-:| ]+\|?\s*$", "", block, flags=re.M)         # a table's rule line
        block = block.replace("|", " ")
        block = re.sub(r"(\*\*|__|\*|_|`)", "", block)
        block = re.sub(r"^\s*-{3,}\s*$", "", block, flags=re.M)
        if words(block):
            blocks.append(words(block))
    return blocks, images


class Page(html.parser.HTMLParser):
    """The words of an HTML page's article, block by block, and its images."""
    BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre", "tr", "figcaption", "div"}
    SKIP = {"script", "style", "nav", "header", "footer", "button", "form", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.images, self.links, self.buffer, self.skipping = [], [], [], [], 0

    def flush(self):
        text = words("".join(self.buffer))
        if text:
            self.blocks.append(text)
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.SKIP:
            self.skipping += 1
        if tag == "img" and attrs.get("src"):
            self.images.append(Path(attrs["src"].split("?")[0]).name)
        if tag == "a" and attrs.get("href"):
            self.links.append(attrs["href"])
        if tag in self.BLOCK or tag == "br":
            self.flush()

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1
        if tag in self.BLOCK:
            self.flush()

    def handle_data(self, data):
        if not self.skipping:
            self.buffer.append(data)


def page(path: Path) -> Page:
    parsed = Page()
    parsed.feed(path.read_text())
    parsed.flush()
    return parsed


def letters(blocks: list) -> str:
    """Everything said, as one run of letters and digits: how blocks are cut does not matter."""
    return re.sub(r"[^0-9a-z]+", "", " ".join(blocks).lower())


def same_text(name: str, md_blocks: list, html_blocks: list) -> list:
    """Where the two forms differ, shown by the first words that part ways."""
    a, b = letters(md_blocks), letters(html_blocks)
    if a == b:
        return []
    at = next((i for i in range(min(len(a), len(b))) if a[i] != b[i]), min(len(a), len(b)))
    return [f"{name}: the markdown and the HTML part ways after {at} of {len(a)} / {len(b)} letters: "
            f"md '...{a[max(0, at - 40):at]}[{a[at:at + 40]}]', html '...{b[max(0, at - 40):at]}[{b[at:at + 40]}]'"]


def main() -> int:
    problems = []
    essays = sorted(DOCS.glob("part*.md"))
    for path in [ROOT / "README.md", *essays, *sorted(DOCS.glob("*.html"))]:
        problems += broken_links(path)
    if not essays:
        problems.append("docs/: no essay found")
    index = DOCS / "index.html"
    index_links = page(index).links if index.exists() else []
    if not index.exists():
        problems.append("docs/index.html does not exist")
    for md in essays:
        htm = md.with_suffix(".html")
        if not htm.exists():
            problems.append(f"docs/{htm.name} does not exist; every essay is kept as markdown and as HTML")
            continue
        if htm.name not in [Path(link).name for link in index_links]:
            problems.append(f"docs/index.html does not link to {htm.name}")
        blocks, images = markdown_blocks(md.read_text())
        parsed = page(htm)
        problems += same_text(md.stem, blocks, parsed.blocks)
        if sorted(images) != sorted(parsed.images):
            problems.append(f"{md.stem}: figures differ: markdown {sorted(images)}, HTML {sorted(parsed.images)}")
    for p in problems:
        print(f"  {p}")
    print(f"docs: {len(essays)} essays, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
