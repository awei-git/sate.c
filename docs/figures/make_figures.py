"""Generate the Figure 1 build-up set (fig1-step1..4, step 4 = fig1-one-worker.svg), fig2-group.svg, and the Part 3/4
overlays (fig3-incident-map.svg, fig4-gap-map.svg) from Ang's architecture page (docs/ang-architecture-2026-12-09.md).
Every label is copied from that transcription, except the tags and marks listed in check_figure_text.py.

Steps 1-3 are drawn as their own simple figures (Ang, 2026-12-09): step 1 is a straight chain,
step 2 the task loop, step 3 the core with HURM around it. Step 4 is the full figure.

Part 2 figures use plain names (Ang, 2026-12-09): no "S · (re)Create" style prefixes, toolUse,
"A system of agents"; the interface circles leave Steps 3-4 and appear only in the full figure (fig1-one-worker.svg),
which Part 2 shows in its own interface section. The Part 3/4 overlays keep the page's labels.

Usage: python3 docs/figures/make_figures.py   (then rsvg-convert for the PNGs)
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent
FONT = "Helvetica Neue, Helvetica, Arial, sans-serif"

INK = "#1f2a33"
MUTED = "#5b6773"
TEAL = "#0f5c63"
TEAL_LIGHT = "#e8f3f3"
H_FILL, H_STROKE = "#fbf1de", "#c9963e"
SUP_FILL, SUP_STROKE = "#eef2f7", "#8394ab"
BOX_STROKE = "#7a8794"
IFACE = "#8394ab"

# Ang, 2026-12-09: Part 2 figures drop the letter prefixes and write toolUse.
PLAIN = {"H · Human": "Human", "R · Runtime": "Runtime", "U · Tool use": "toolUse", "M · Memory": "Memory",
         "S · (re)Create": "Create", "A · Act": "Act", "T · Eval": "Eval", "E · Improve": "Improve",
         "Goal · criteria · scoped M": "Goal · criteria · scoped Memory"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Svg:
    def __init__(self, w, h, plain=False):
        self.w, self.h, self.parts, self.plain = w, h, [], plain

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill="#fff", stroke=BOX_STROKE, rx=8, sw=1.4, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, s, size=14, weight="normal", fill=INK, anchor="middle", italic=False, rotate=None):
        st = ' font-style="italic"' if italic else ""
        rt = f' transform="rotate({rotate} {x} {y})"' if rotate is not None else ""
        if self.plain:
            s = PLAIN.get(s, s)
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
                 f'text-anchor="{anchor}"{st}{rt}>{esc(s)}</text>')

    def box(self, x, y, w, h, title, lines=(), fill="#fff", stroke=BOX_STROKE, tfill=INK, lfill=MUTED, sw=1.4):
        self.rect(x, y, w, h, fill=fill, stroke=stroke, sw=sw)
        n = 1 + len(lines)
        top = y + h / 2 - (n - 1) * 9 + 5
        self.text(x + w / 2, top, title, size=15, weight="bold", fill=tfill)
        for i, ln in enumerate(lines):
            self.text(x + w / 2, top + 19 * (i + 1), ln, size=12.5, fill=lfill)

    def arrow(self, pts, label=None, lx=None, ly=None, anchor="middle", color=INK):
        d = "M " + " L ".join(f"{x} {y}" for x, y in pts)
        self.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6" marker-end="url(#ah)"/>')
        if label:
            self.text(lx, ly, label, size=12, fill=MUTED, anchor=anchor, italic=True)

    def iface(self, x1, y1, x2, y2):
        self.add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{IFACE}" stroke-width="1.3" '
                 f'stroke-dasharray="5 4"/>')
        self.add(f'<circle cx="{x1}" cy="{y1}" r="4" fill="#fff" stroke="{IFACE}" stroke-width="1.3"/>')

    def arrow2(self, x, y1, y2, color=INK):
        """Vertical two-way arrow, y1 < y2 (Memory read and write, Ang, 2026-12-10)."""
        self.add(f'<path d="M {x} {y1} L {x} {y2}" fill="none" stroke="{color}" stroke-width="1.6" '
                 f'marker-start="url(#ah)" marker-end="url(#ah)"/>')

    def iface2(self, x, y1, y2):
        """Vertical interface with arrowheads at both ends; the circle sits on the support at y2 (y1 < y2)."""
        self.add(f'<line x1="{x}" y1="{y1 + 8}" x2="{x}" y2="{y2 - 13}" stroke="{IFACE}" stroke-width="1.3" '
                 f'stroke-dasharray="5 4"/>')
        self.add(f'<path d="M {x - 4.5} {y1 + 9} L {x} {y1 + 1} L {x + 4.5} {y1 + 9} z" fill="{IFACE}"/>')
        self.add(f'<path d="M {x - 4.5} {y2 - 14} L {x} {y2 - 6} L {x + 4.5} {y2 - 14} z" fill="{IFACE}"/>')
        self.add(f'<circle cx="{x}" cy="{y2}" r="4" fill="#fff" stroke="{IFACE}" stroke-width="1.3"/>')

    def legend(self, y):
        x = self.w / 2 - 210
        self.add(f'<circle cx="{x}" cy="{y - 4}" r="4" fill="#fff" stroke="{IFACE}" stroke-width="1.3"/>')
        self.add(f'<line x1="{x + 4}" y1="{y - 4}" x2="{x + 44}" y2="{y - 4}" stroke="{IFACE}" '
                 f'stroke-width="1.3" stroke-dasharray="5 4"/>')
        self.text(x + 52, y, "Application interfaces", size=12.5, fill=MUTED, anchor="start")
        x2 = self.w / 2 + 60
        self.arrow([(x2, y - 4), (x2 + 40, y - 4)])
        self.text(x2 + 50, y, "Lifecycle / handoffs", size=12.5, fill=MUTED, anchor="start")

    def legend_lifecycle(self, y):
        x2 = self.w / 2 - 80
        self.arrow([(x2, y - 4), (x2 + 40, y - 4)])
        self.text(x2 + 50, y, "Lifecycle / handoffs", size=12.5, fill=MUTED, anchor="start")

    def save(self, name, title):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" font-family="{FONT}">\n'
                f'<title>{esc(title)}</title>\n'
                '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                f'orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{INK}"/></marker></defs>\n'
                f'<rect width="{self.w}" height="{self.h}" fill="#ffffff"/>\n')
        (OUT / name).write_text(head + "\n".join(self.parts) + "\n</svg>\n")


def supports(s, top, bottom, h_lines, m_lines):
    """H across the top, M across the bottom, R left, U right."""
    W = s.w
    s.rect(40, 62, W - 80, 58, fill=H_FILL, stroke=H_STROKE)
    s.text(W / 2, 86 if h_lines else 96, "H · Human", size=15, weight="bold")
    for i, ln in enumerate(h_lines):
        s.text(W / 2, 106 + 18 * i, ln, size=12.5, fill=MUTED)
    s.rect(40, top, 70, bottom - top, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(80, (top + bottom) / 2, "R · Runtime", size=15, weight="bold", rotate=-90)
    s.rect(W - 110, top, 70, bottom - top, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(W - 75, (top + bottom) / 2, "U · Tool use", size=15, weight="bold", rotate=90)
    my = bottom + 22
    mh = 36 + 19 * len(m_lines)
    s.rect(40, my, W - 80, mh, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(W / 2, my + 24, "M · Memory", size=15, weight="bold")
    for i, ln in enumerate(m_lines):
        s.text(W / 2, my + 44 + 19 * i, ln, size=12.5, fill=MUTED)
    return my, mh


# Step 3 tag: "Separate and formalize" (Ang, 2026-12-10): HURM is already present in Steps 1-2, Step 3 separates and formalizes it.
STEPS = {1: ("fig1-step1-create.svg", "One task"),
         2: ("fig1-step2-eval.svg", "+ Eval"),
         3: ("fig1-step3-hurm.svg", "Separate and formalize"),
         4: ("fig1-step4-evolution.svg", "+ Evolution")}


NEEDS_RED = "#b8432f"
GAP_INK = "#7a3e9d"


def tag_pill(s, text, x=None, w=None):
    w = w or (40 + 7.6 * len(text))
    x = x if x is not None else s.w - 40 - w
    s.rect(x, 20, w, 30, fill=TEAL_LIGHT, stroke=TEAL, rx=15)
    s.text(x + w / 2, 40, text, size=13, weight="bold", fill=TEAL)


def badge(s, x, y, label, filled=True, color=NEEDS_RED, dash=None):
    w = 24 if len(label) == 1 else 34
    d = f' stroke-dasharray="{dash}"' if dash else ""
    s.add(f'<rect x="{x - w / 2}" y="{y - 12}" width="{w}" height="24" rx="12" '
          f'fill="{color if filled else "#ffffff"}" stroke="{color}" stroke-width="2"{d}/>')
    s.text(x, y + 5, label, size=13, weight="bold", fill="#ffffff" if filled else color)


def chain_box(s, x, y, w, h, title, lines=(), kind="core"):
    styles = {"core": dict(fill="#fff", stroke=TEAL),
              "act": dict(fill=TEAL, stroke=TEAL, tfill="#ffffff", lfill="#d7ecec"),
              "h": dict(fill=H_FILL, stroke=H_STROKE),
              "plain": dict()}
    s.box(x, y, w, h, title, lines, **styles[kind])


def step1_chain():
    """Step 1, one task: one straight chain, Input -> Create -> Act -> Output -> Deliver.
    No Human box: Human is defined and formalized in Step 3 (Ang, 2026-12-10)."""
    s = Svg(1040, 210, plain=True)
    s.text(40, 40, "One worker, two nested loops", size=19, weight="bold", anchor="start")
    tag_pill(s, "1 / 4 · One task")
    items = [("Input", ["Goal · criteria"], "plain"),
             ("S · (re)Create", ["Restore · bind", "scope & budget"], "core"),
             ("A · Act", ["Plan · execute · observe"], "act"),
             ("Output", ["Artifacts · evidence"], "plain"), ("Deliver", [], "plain")]
    w, gap, y, h = 150, 18, 92, 76
    x = (s.w - len(items) * w - (len(items) - 1) * gap) / 2
    for i, (t, ln, k) in enumerate(items):
        chain_box(s, x, y, w, h, t, ln, k)
        if i < len(items) - 1:
            s.arrow([(x + w + 1, y + h / 2), (x + w + gap - 1, y + h / 2)])
        x += w + gap
    s.legend_lifecycle(198)
    s.save("fig1-step1-create.svg", "One worker, two nested loops")


def step2_loop():
    """Step 2, + Eval: the task loop, Act and Eval with revise and accept / stop."""
    s = Svg(1040, 380, plain=True)
    s.text(40, 40, "One worker, two nested loops", size=19, weight="bold", anchor="start")
    tag_pill(s, "2 / 4 · + Eval")
    y0 = 150
    chain_box(s, 30, y0, 140, 60, "Input", ["Goal · criteria"], "plain")
    s.arrow([(171, y0 + 30), (199, y0 + 30)])
    chain_box(s, 200, y0, 160, 60, "S · (re)Create", ["Restore"], "core")
    s.rect(400, 72, 330, 270, fill=TEAL_LIGHT, stroke=TEAL, sw=1.4, rx=12)
    s.text(416, 96, "Task loop", size=14, weight="bold", fill=TEAL, anchor="start")
    s.arrow([(361, y0 + 30), (418, y0 + 30)])
    chain_box(s, 420, 150, 290, 60, "A · Act", ["Plan · execute · observe"], "act")
    chain_box(s, 420, 262, 290, 60, "T · Eval", ["Outcome · process · real effects"], "core")
    s.arrow([(515, 210), (515, 260)])
    s.arrow([(615, 262), (615, 212)], "revise", 623, 241, anchor="start")
    s.arrow([(711, 292), (760, 292), (760, y0 + 52), (789, y0 + 52)], "accept / stop", 766, 280, anchor="start")
    chain_box(s, 790, y0, 220, 70, "Output", ["Artifacts · evidence · status"], "plain")
    s.arrow([(900, y0 + 70), (900, 288)], "finish", 908, 255, anchor="start")
    chain_box(s, 820, 290, 160, 42, "Deliver", [], "plain")
    s.legend_lifecycle(368)
    s.save("fig1-step2-eval.svg", "One worker, two nested loops")


def step3_hurm():
    """Step 3, separate and formalize the support: the core as one block; Human above, Memory below, Runtime left, toolUse right.
    No interface circles here (Ang, 2026-12-09): they appear after Step 4, in the full figure."""
    s = Svg(1000, 560, plain=True)
    s.text(40, 40, "One worker, two nested loops", size=19, weight="bold", anchor="start")
    tag_pill(s, "3 / 4 · Separate and formalize")
    W = s.w
    s.rect(40, 62, W - 80, 58, fill=H_FILL, stroke=H_STROKE)
    s.text(W / 2, 86, "H · Human", size=15, weight="bold")
    s.text(W / 2, 106, "Direction · authorization · correction · pause / stop", size=12.5, fill=MUTED)
    top, bottom = 150, 420
    s.rect(40, top, 70, bottom - top, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(80, (top + bottom) / 2, "R · Runtime", size=15, weight="bold", rotate=-90)
    s.rect(W - 110, top, 70, bottom - top, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(W - 75, (top + bottom) / 2, "U · Tool use", size=15, weight="bold", rotate=90)
    s.rect(40, 450, W - 80, 58, fill=SUP_FILL, stroke=SUP_STROKE)
    s.text(W / 2, 474, "M · Memory", size=15, weight="bold")
    s.text(W / 2, 494, MEMORY_LINE, size=12.5, fill=MUTED)
    # The whole core as one block
    s.rect(160, top, 680, bottom - top, fill="#fbfdfd", stroke=TEAL, sw=1.6, rx=14)
    cy = 250
    chain_box(s, 180, cy, 120, 56, "Input", [], "plain")
    s.arrow([(301, cy + 28), (319, cy + 28)])
    chain_box(s, 320, cy, 150, 56, "S · (re)Create", [], "core")
    s.arrow([(471, cy + 28), (489, cy + 28)])
    s.rect(490, 180, 180, 200, fill=TEAL_LIGHT, stroke=TEAL, sw=1.2, rx=10)
    s.text(502, 200, "Task loop", size=13, weight="bold", fill=TEAL, anchor="start")
    chain_box(s, 505, 212, 150, 52, "A · Act", [], "act")
    chain_box(s, 505, 312, 150, 52, "T · Eval", [], "core")
    s.arrow([(555, 264), (555, 310)])
    s.arrow([(605, 312), (605, 266)])
    s.arrow([(656, 338), (690, 338), (690, cy + 28), (699, cy + 28)])
    chain_box(s, 700, cy, 120, 56, "Output", [], "plain")
    s.arrow([(760, cy + 57), (760, 362)])
    chain_box(s, 705, 364, 110, 40, "Deliver", [], "plain")
    s.arrow2(250, bottom + 1, 449)  # core <-> Memory, both ways
    s.legend_lifecycle(546)
    s.save("fig1-step3-hurm.svg", "One worker, two nested loops")


# (label, x, y, needs failure?) on the step-4 canvas, Part 3 verdicts. #3 sits on Input (the assignment never arrived);
# Part 3 v11 (Ang, 2026-12-10): nine stories, each at its first break.
# Filled = first break on the SATE.C side, outlined = HURM side. v12 (Ang, 2026-12-10): only story 2
# is ringed, the story told in depth.
# Story 6 sits once on the C strip for both faces (collaboration, collision). (label, x, y, filled, ringed)
INCIDENTS = [
    ("9", 80, 91, False, False),                            # Human
    ("1", 75, 300, False, False), ("3", 75, 560, False, False),  # Runtime
    ("7", 236, 370, True, False),                           # Act
    ("5", 614, 500, True, False),                           # Improve
    ("8", 236, 650, True, False),                           # Output
    ("2", 90, 919, False, True), ("4", 870, 919, False, False),  # Memory
    ("6", 90, None, True, False)]                           # C strip (y set in fig1)
# G6-G9 added with the Part 4 revision (review, 2026-12-12): G6 on Input, G7 on Human, G8 on (re)Create, G9 on Adopt change.
GAPS = [("G1", 624, 500), ("G2", 624, 370), ("G4", 244, 500), ("G5", 80, 91), ("G5", 885, 300),
        ("G6", 354, 140), ("G7", 122, 91), ("G8", 334, 252), ("G9", 771, 370)]
# G3 re-ruled (Ang, 2026-12-09): the slot is Output's interface-stamped evidence half; drawn solid, not dashed.
SLOTS = [("G3", 244, 650)]


# Memory description (Ang, 2026-12-10): broad scope, dot style matching Human's line.
MEMORY_LINE = "Context · configs · weights · state · versions"


def fig1(step=4, name=None, tag=None, overlay=None, plain=False, ifaces=True, mem_line="Read / write throughout",
         mem_both=False):
    """Figure 1 grown in four steps on one canvas (Ang, 2026-12-09): 1 Create (H creates an
    agent that acts and outputs) -> 2 + Eval (task loop) -> 3 + HURM (R, U, M and interfaces) ->
    4 + Evolution (improvement loop). Step 4 is the full figure."""
    s = Svg(960, (1040 if ifaces else 1000) + (58 if overlay == "incidents" else 0), plain=plain)
    s.text(60, 40, "One worker, two nested loops", size=19, weight="bold", anchor="start")
    if tag:
        tag_pill(s, tag)
    else:
        s.rect(780, 20, 140, 30, fill=TEAL_LIGHT, stroke=TEAL, rx=15)
        s.text(850, 40, f"{step} / 4 · {STEPS[step][1]}", size=13, weight="bold", fill=TEAL)
    top, bottom = 140, 870
    if step >= 3:
        my, mh = supports(s, top, bottom, ["Direction · authorization · correction · pause / stop"],
                          [mem_line])
    else:
        W = s.w
        s.rect(40, 62, W - 80, 58, fill=H_FILL, stroke=H_STROKE)
        s.text(W / 2, 86, "H · Human", size=15, weight="bold")
        s.text(W / 2, 106, "Direction · authorization · correction · pause / stop", size=12.5, fill=MUTED)
        s.arrow([(480, 120), (480, 138)])

    # Input
    s.box(330, 140, 300, 50, "Input", ["Goal · criteria · scoped M" if step >= 3 else "Goal · criteria"])
    if step >= 4:
        # Improvement loop (outer)
        s.rect(140, 215, 680, 545, fill="none", stroke=TEAL, dash="7 5", sw=1.6, rx=14)
        s.text(156, 238, "Improvement loop", size=14, weight="bold", fill=TEAL, anchor="start")
    s.box(310, 252, 340, 54, "S · (re)Create", ["Restore · bind scope & budget"])
    s.arrow([(480, 190), (480, 250)])
    if step >= 2:
        # Task loop (inner)
        s.rect(170, 330, 390, 290, fill=TEAL_LIGHT, stroke=TEAL, sw=1.4, rx=12)
        s.text(186, 352, "Task loop", size=14, weight="bold", fill=TEAL, anchor="start")
    s.box(215, 370, 300, 62, "A · Act", ["Plan · execute · observe"], fill=TEAL, stroke=TEAL,
          tfill="#ffffff", lfill="#d7ecec")
    if step >= 2:
        s.box(215, 500, 300, 62, "T · Eval", ["Outcome · process · real effects"], stroke=TEAL)
        s.arrow([(310, 432), (310, 498)])
        s.arrow([(420, 500), (420, 434)], "revise", 428, 471, anchor="start")
    if step >= 4:
        # Right column: Adopt change / E · Improve
        s.box(600, 370, 195, 62, "Adopt change", ["Version · record · rollback"])
        s.box(600, 500, 195, 62, "E · Improve", ["Propose · test · compare"])
        s.arrow([(697, 500), (697, 434)], "supported gain", 705, 471, anchor="start")
        s.arrow([(697, 370), (697, 279), (652, 279)], "refresh input", 705, 330, anchor="start")
    # S -> Act
    s.arrow([(365, 306), (365, 368)])
    # Output
    s.box(215, 650, 300, 80, "Output", ["Artifacts · evidence · status", "Logs · traces · state"])
    if step >= 2:
        s.arrow([(365, 562), (365, 648)], "accept / stop", 373, 610, anchor="start")
    else:
        s.arrow([(365, 432), (365, 648)])
    if step >= 4:
        s.arrow([(515, 690), (640, 690), (640, 564)], "feedback", 580, 682, anchor="middle")
    # Deliver
    s.box(300, 800, 260, 42, "Deliver")
    s.arrow([(365, 730), (365, 798)], "finish", 373, 786, anchor="start")
    if step >= 4:
        s.arrow([(760, 562), (760, 821), (562, 821)], "no gain / stop", 752, 640, anchor="end")
    if overlay == "incidents":
        # C strip (v11): story 6 is a C failure, between agents, so it gets its own band under the worker.
        cy0 = my + mh + 14
        s.rect(40, cy0, s.w - 80, 44, fill="none", stroke=TEAL, dash="7 5", sw=1.6, rx=10)
        s.text(140, cy0 + 28, "C", size=15, weight="bold", fill=TEAL)
        s.text(480, cy0 + 28, "Collaboration · collision · commutation", size=12.5, fill=MUTED)
        mh += 58
    if step >= 3 and not ifaces:
        if mem_both:
            s.arrow2(250, 761, my - 1)  # core <-> Memory, both ways
        s.legend_lifecycle(my + mh + 32)
    elif step >= 3:
        # Application interfaces: R, U, H, M to the core
        s.iface(110, 400, 168, 400)
        s.iface(110, 690, 213, 690)
        s.iface(850, 400, 797 if step >= 4 else 517, 400)
        s.iface(850, 530, 797 if step >= 4 else 517, 530)
        if step >= 4:
            s.iface(250, 120, 250, 213)
        else:
            s.iface(320, 120, 320, 250)
        if mem_both:
            s.iface2(250, 761 if step >= 4 else 731, my)  # Memory's interface runs both ways
        else:
            s.iface(250, my, 250, 762 if step >= 4 else 732)
        s.legend(my + mh + 32)
    else:
        s.legend_lifecycle(950)
    if overlay == "incidents":
        for lab, x, y, filled, ringed in INCIDENTS:
            y = y if y is not None else my + mh - 58 + 14 + 22
            if ringed:
                s.add(f'<rect x="{x - 21}" y="{y - 19}" width="42" height="38" rx="19" fill="none" '
                      f'stroke="{NEEDS_RED}" stroke-width="1.6"/>')
            badge(s, x, y, lab, filled=filled)
        ly = my + mh + 62
        badge(s, 200, ly - 4, "5")
        s.text(220, ly, "first break, SATE.C side", size=12.5, fill=MUTED, anchor="start")
        badge(s, 430, ly - 4, "4", filled=False)
        s.text(450, ly, "first break, HURM side", size=12.5, fill=MUTED, anchor="start")
        s.add(f'<rect x="{660 - 21}" y="{ly - 23}" width="42" height="38" rx="19" fill="none" '
              f'stroke="{NEEDS_RED}" stroke-width="1.6"/>')
        badge(s, 660, ly - 4, "2", filled=False)
        s.text(690, ly, "told in depth", size=12.5, fill=MUTED, anchor="start")
    elif overlay == "gaps":
        for lab, x, y in GAPS:
            badge(s, x, y, lab, filled=False, color=GAP_INK, dash="4 3")
        for lab, x, y in SLOTS:
            badge(s, x, y, lab, filled=False, color=GAP_INK)
        ly = my + mh + 62
        badge(s, 300, ly - 4, "G1", filled=False, color=GAP_INK, dash="4 3")
        s.text(325, ly, "gap", size=12.5, fill=MUTED, anchor="start")
        badge(s, 440, ly - 4, "G3", filled=False, color=GAP_INK)
        s.text(465, ly, "slot defined, not demonstrated", size=12.5, fill=MUTED, anchor="start")
    s.save(name or STEPS[step][0], "One worker, two nested loops")


def fig2():
    s = Svg(960, 960, plain=True)
    s.text(60, 40, "A system of agents", size=19, weight="bold", anchor="start")
    top, bottom = 140, 760
    my, mh = supports(s, top, bottom, [],
                      ["Shared information, scoped to each agent as needed.",
                       "Requests · config · skills · evidence · state · artifacts · logs · traces"])

    s.box(330, 140, 300, 50, "Input", ["Goal · criteria · scope · budget"])
    s.rect(140, 215, 680, 425, fill="none", stroke=TEAL, dash="7 5", sw=1.6, rx=14)
    s.text(156, 238, "[C] · Collaboration · collision · commutation", size=14, weight="bold",
           fill=TEAL, anchor="start")
    s.arrow([(480, 190), (480, 213)])
    s.box(175, 260, 255, 320, "Orchestrator", ["Plan · assign · collect · combine", "Check the combined result"],
          fill=TEAL_LIGHT, stroke=TEAL, sw=2)
    rows = [(260, "Workers", "Produce task artifacts", "task", "artifact"),
            (385, "Evaluators", "Inspect · test · form verdicts", "candidate", "verdict"),
            (510, "Evolvers", "Propose · test · compare", "target", "proposal")]
    for y, name, line, out_l, back_l in rows:
        s.box(575, y, 220, 70, name, [line], stroke=TEAL)
        cy = y + 35
        s.arrow([(432, cy - 8), (573, cy - 8)])
        s.arrow([(573, cy + 8), (432, cy + 8)])
        s.text(502, cy - 15, out_l + " →", size=12, fill=MUTED, italic=True)
        s.text(502, cy + 27, back_l + " ←", size=12, fill=MUTED, italic=True)
    # Output
    s.box(300, 660, 360, 80, "Output", ["Result · evidence · status", "Logs · traces · state"])
    s.arrow([(302, 580), (302, 615), (360, 615), (360, 658)], "deliver / stop", 370, 611, anchor="start")
    # Application interfaces
    s.iface(110, 415, 173, 415)
    s.iface(850, 295, 797, 295)
    s.iface(850, 545, 797, 545)
    s.iface(220, 120, 220, 213)
    s.iface(220, my, 220, 642)
    s.legend(my + mh + 32)
    s.save("fig2-group.svg", "A system of agents")


if __name__ == "__main__":
    step1_chain()
    step2_loop()
    step3_hurm()
    fig1(4, plain=True, ifaces=False, mem_line=MEMORY_LINE, mem_both=True)
    fig1(4, "fig1-one-worker.svg", tag="+ Interface", plain=True, mem_line=MEMORY_LINE, mem_both=True)  # the full figure: Part 2's interface section
    fig2()
    fig1(4, "fig3-incident-map.svg", tag="Nine stories", overlay="incidents", plain=True, mem_line=MEMORY_LINE,
         mem_both=True)  # Memory line + two-way interface (2026-12-10); plain names (Ang, 2026-12-10); nine stories + C strip (v11)
    fig1(4, "fig4-gap-map.svg", tag="Nine gaps", overlay="gaps")
