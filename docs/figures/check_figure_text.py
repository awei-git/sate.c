"""Check every <text> in the figures against the transcription (docs/ang-architecture-2026-12-09.md).
Allowed extra strings: the build-up step tags, from Ang's 2026-12-09 ruling
(Create -> + Eval -> + HURM -> + Evolution), not from the page; and, in the Part 3/4 overlays only, the
story numbers 1-9 (v11: Ang, 2026-12-10), the gap marks G1-G5, and their tags and legend words, from Parts 3 and 4
("slot defined, not demonstrated" for G3: Ang's 2026-12-09 ruling); and in the Part 2 figures, the plain names
and titles from Ang's 2026-12-09 ruling (toolUse, "A system of agents", step tags "One task" / "Separate and formalize" (Step 3 renamed by Ang, 2026-12-10),
"+ Interface"); and the Memory line "Context · configs · weights · state · versions" (Ang, 2026-12-10).
Not checked: the v18-* figures. They draw single incidents of the published Part 3 (2026-12-12), not
the architecture, so their labels have no source on the architecture page."""
import html
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = (HERE.parent / "ang-architecture-2026-12-09.md").read_text()
norm = lambda s: re.sub(r"\s+", " ", s)
srcn = norm(src)
STEP_TAGS = {"1 / 4 · One task", "2 / 4 · + Eval", "3 / 4 · Separate and formalize", "4 / 4 · + Evolution", "+ Interface"}
RULING_2311 = {"toolUse", "A system of agents", "Goal · criteria · scoped Memory"}
RULING_1210 = {"Context · configs · weights · state · versions"}
# Part 3 v11 (Ang, 2026-12-10): nine stories of the draft (now essays/archive/), first-break legend; v12 (Ang, 2026-12-10): ring = story 2, "told in depth".
OVERLAY = {"fig3-incident-map.svg": {str(i) for i in range(1, 10)} | {"Nine stories", "first break, SATE.C side",
                                                                    "first break, HURM side", "told in depth"},
           "fig4-gap-map.svg": {f"G{i}" for i in range(1, 6)} | {"Five gaps", "gap", "slot defined, not demonstrated"}}
bad = {}
for svg in sorted(f for f in HERE.glob("*.svg") if not f.name.startswith("v18-")):
    texts = [html.unescape(t) for t in re.findall(r"<text[^>]*>(.*?)</text>", svg.read_text())]
    extra = STEP_TAGS | RULING_2311 | RULING_1210 | OVERLAY.get(svg.name, set())
    miss = [t for t in texts if t not in extra and norm(t.rstrip(" →←")) not in srcn]
    print(f"{svg.name}: {len(texts)} labels, missing: {miss}")
    if miss:
        bad[svg.name] = miss
sys.exit(1 if bad else 0)
