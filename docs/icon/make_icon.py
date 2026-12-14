#!/usr/bin/env python3
"""The SATE.C icon: one lifecycle loop with a second loop inside it that turns the other way.
A system, and the system it defines below it.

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
INK, VERMILION = "#1f2430", "#d9412b"                  # outer loop, inner loop, on a light page
INK_ON_DARK, VERMILION_ON_DARK = "#e6e8ee", "#ff5f47"  # the same loops on a dark page (icon-dark.svg)
GAP = 64                                   # degrees left open in each loop
# (radius, stroke, direction, where the gap is centred); angles clockwise from 3 o'clock.
# The outer loop turns clockwise with its gap at the upper right; the inner one turns the
# other way with its gap opposite, at the lower left.
OUTER = (46, 12, +1, -60)
INNER = (23, 9, -1, 120)


def point(r, deg):
    a = math.radians(deg)
    return C + r * math.cos(a), C + r * math.sin(a)


def loop(r, w, turn, gap_at, colour):
    """An arc from the gap's far side round to its near side (clockwise when `turn` is +1),
    then an arrowhead pointing on into the gap."""
    start = gap_at + turn * GAP / 2
    end = start + turn * (360 - GAP)
    head = 0.95 * w                        # half-width of the arrowhead's base
    back = math.degrees(1.1 * w / r)       # the shaft stops where the arrowhead begins
    x0, y0 = point(r, start)
    x1, y1 = point(r, end - turn * back)
    sweep = 1 if turn > 0 else 0
    arc = (f'<path d="M{x0:.2f} {y0:.2f} A{r} {r} 0 1 {sweep} {x1:.2f} {y1:.2f}" fill="none" '
           f'stroke="{colour}" stroke-width="{w}" stroke-linecap="round"/>')
    tip = point(r, end + turn * math.degrees(0.6 * w / r))
    outer, inner = point(r + head, end - turn * back), point(r - head, end - turn * back)
    arrow = (f'<path d="M{outer[0]:.2f} {outer[1]:.2f} L{tip[0]:.2f} {tip[1]:.2f} '
             f'L{inner[0]:.2f} {inner[1]:.2f} Z" fill="{colour}" stroke="{colour}" '
             f'stroke-width="{w / 4:.2f}" stroke-linejoin="round"/>')
    return arc + "\n  " + arrow


def svg(outer=INK, inner=VERMILION):
    body = loop(*OUTER, outer) + "\n  " + loop(*INNER, inner)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
            f'width="{SIZE}" height="{SIZE}">\n'
            f'  <title>SATE.C</title>\n  {body}\n</svg>\n')


def main():
    out = HERE / "icon.svg"
    out.write_text(svg())
    print(out)
    dark = HERE / "icon-dark.svg"
    dark.write_text(svg(INK_ON_DARK, VERMILION_ON_DARK))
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
