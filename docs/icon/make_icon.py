#!/usr/bin/env python3
"""The SATE.C icon: one lifecycle loop with a smaller copy of itself inside, and a smaller one
inside that (drawn as a dot). A system that defines the system below it, drawn three levels deep.

    python docs/icon/make_icon.py                 # writes icon.svg and icon-dark.svg next to this file
    python docs/icon/make_icon.py --png           # also icon-512.png and icon-64.png (rsvg-convert)

The PNG files are rendered from the SVG; edit this script, not the files it writes.
"""

import math
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZE = 128
C = SIZE / 2
TEAL, RED = "#0f5c63", "#b8432f"          # the palette of docs/figures
TEAL_ON_DARK = "#7cc7cc"                   # the same loops on a dark page (icon-dark.svg)
GAP = 64                                   # degrees left open in each loop, centred at GAP_AT
GAP_AT = -60                               # upper right; angles clockwise from 3 o'clock
LEVELS = [(46, 12), (23, 8)]               # (radius, stroke) of each loop, outermost first
DOT = 7                                    # the innermost level


def point(r, deg):
    a = math.radians(deg)
    return C + r * math.cos(a), C + r * math.sin(a)


def loop(r, w, teal=TEAL):
    """An arc from the gap's far side clockwise round to its near side, then an arrowhead
    pointing on, clockwise, into the gap."""
    start, end = GAP_AT + GAP / 2, GAP_AT - GAP / 2 + 360
    head = 0.95 * w                        # half-width of the arrowhead's base
    back = math.degrees(1.1 * w / r)       # the shaft stops where the arrowhead begins
    x0, y0 = point(r, start)
    x1, y1 = point(r, end - back)
    arc = (f'<path d="M{x0:.2f} {y0:.2f} A{r} {r} 0 1 1 {x1:.2f} {y1:.2f}" fill="none" '
           f'stroke="{teal}" stroke-width="{w}" stroke-linecap="round"/>')
    tip = point(r, end + math.degrees(0.6 * w / r))
    outer, inner = point(r + head, end - back), point(r - head, end - back)
    arrow = (f'<path d="M{outer[0]:.2f} {outer[1]:.2f} L{tip[0]:.2f} {tip[1]:.2f} '
             f'L{inner[0]:.2f} {inner[1]:.2f} Z" fill="{teal}" stroke="{teal}" '
             f'stroke-width="{w / 4:.2f}" stroke-linejoin="round"/>')
    return arc + "\n  " + arrow


def svg(teal=TEAL):
    body = "\n  ".join(loop(r, w, teal) for r, w in LEVELS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
            f'width="{SIZE}" height="{SIZE}">\n'
            f'  <title>SATE.C</title>\n  {body}\n'
            f'  <circle cx="{C}" cy="{C}" r="{DOT}" fill="{RED}"/>\n</svg>\n')


def main():
    out = HERE / "icon.svg"
    out.write_text(svg())
    print(out)
    dark = HERE / "icon-dark.svg"
    dark.write_text(svg(TEAL_ON_DARK))
    print(dark)
    if "--png" in sys.argv:
        if not shutil.which("rsvg-convert"):
            sys.exit("--png needs rsvg-convert (librsvg)")
        for px in (512, 64):
            png = HERE / f"icon-{px}.png"
            subprocess.run(["rsvg-convert", "-w", str(px), "-h", str(px), "-o", str(png), str(out)],
                           check=True)
            print(png)


if __name__ == "__main__":
    main()
