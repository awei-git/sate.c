"""Check every <text> in the figures against the transcription (docs/ang-architecture-2026-12-09.md).
Allowed extra strings: the build-up step tags, from Ang's 2026-12-09 ruling
(Create -> + Eval -> + HURM -> + Evolution), not from the page; and, in the Part 3/4 overlays only, the
story numbers 1-9 (v11: Ang, 2026-12-10), the gap marks G1-G9, and their tags and legend words, from Parts 3 and 4
("slot defined, not demonstrated" for G3: Ang's 2026-12-09 ruling); and in the Part 2 figures, the plain names
and titles from Ang's 2026-12-09 ruling (toolUse, "A system of agents", step tags "One task" / "Separate and formalize" (Step 3 renamed by Ang, 2026-12-10),
"+ Interface"); and the Memory line "Context · configs · weights · state · versions" (Ang, 2026-12-10).
The Part 3 incident figures (v18-*) are checked against essays/part3-mistakes.md instead; see below."""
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
# Part 3 v11 (Ang, 2026-12-10): nine stories, first-break legend; v12 (Ang, 2026-12-10): ring = story 2, "told in depth".
OVERLAY = {"fig3-incident-map.svg": {str(i) for i in range(1, 10)} | {"Nine stories", "first break, SATE.C side",
                                                                    "first break, HURM side", "told in depth"},
           "fig4-gap-map.svg": {f"G{i}" for i in range(1, 10)} | {"Nine gaps", "gap", "slot defined, not demonstrated"}}
bad = {}
# The Part 3 incident figures (v18-*) illustrate Part 3, not the architecture page, so their labels are
# checked against the essay that embeds them. Matching ignores case (box labels are capitalised) and
# straight/curly apostrophes; a leading "+ " is a connector, not text. FURNITURE are panel kickers.
# PARAPHRASE maps a label that condenses Part 3 to the Part 3 wording it condenses; that wording must
# still be in Part 3, so a rewrite of the sentence fails the check just as a changed label would.
PART3 = HERE.parent.parent / "essays" / "part3-mistakes.md"
FURNITURE = {"Where it broke", "Before / after", "Before / proposed"}
PARAPHRASE = {
    "v18-12-health-signal.svg": {
        "measured existence,": "measured existence while the system needed evidence of completed work",
        "not completed work": "measured existence while the system needed evidence of completed work"},
    "v18-14-old-rows.svg": {
        "general API · decisions page": "the general API, the decisions page, the today page, the strategy page and an explanation output",
        "today · strategy · explanation": "the general API, the decisions page, the today page, the strategy page and an explanation output"},
}
fold = lambda s: norm(s).replace("\u2019", "'").lower()
p3 = PART3.read_text()
p3f = fold(p3)
for svg in sorted(HERE.glob("v18-*.svg")):
    if f"figures/{svg.stem}.png" not in p3:
        bad[svg.name] = ["not embedded in Part 3"]
        print(f"{svg.name}: not embedded in Part 3")
        continue
    texts = [html.unescape(t) for t in re.findall(r"<text[^>]*>(.*?)</text>", svg.read_text())]
    para = PARAPHRASE.get(svg.name, {})
    miss = [t for t in texts if t not in FURNITURE
            and (fold(para[t]) not in p3f if t in para else fold(t.rstrip(" →←").removeprefix("+ ")) not in p3f)]
    print(f"{svg.name}: {len(texts)} labels against Part 3, missing: {miss}")
    if miss:
        bad[svg.name] = miss
for svg in sorted(set(HERE.glob("*.svg")) - set(HERE.glob("v18-*.svg"))):
    texts = [html.unescape(t) for t in re.findall(r"<text[^>]*>(.*?)</text>", svg.read_text())]
    extra = STEP_TAGS | RULING_2311 | RULING_1210 | OVERLAY.get(svg.name, set())
    miss = [t for t in texts if t not in extra and norm(t.rstrip(" →←")) not in srcn]
    print(f"{svg.name}: {len(texts)} labels, missing: {miss}")
    if miss:
        bad[svg.name] = miss
sys.exit(1 if bad else 0)
