#!/usr/bin/env python3
"""Check that every label in a diagram-design HTML file fits inside its box, with real font metrics.

diagram-design's own checks estimate text width from a per-character budget. Formulas typeset by
diagram_math.py, wide glyphs and fallback fonts break that estimate, and the label then runs into or
past the edge of its box. This script renders the diagram in headless Chromium, measures the bounding
box of every <text> and every typeset formula, and reports a label that

* sticks out of the node it sits in, or comes closer to its edge than the padding;
* sticks out of its arrow-label mask;
* sticks out of the viewBox (it would be cut off in the PNG, SVG and PDF).

It measures twice: with the diagram's web fonts, and with them blocked, so the label also fits when a
viewer falls back to a system font (which is usually wider).

    python check_diagram_text.py diagrams/*.html      # exit code 1 if any label does not fit

Requirements: pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PAD_X = 6      # minimum gap between a label and the left/right edge of its node
PAD_Y = 3      # minimum gap to the top/bottom edge
EDGE = 2       # minimum gap to the viewBox edge

MEASURE_JS = """([padX, padY, edge]) => {
  const svg = document.querySelector('svg');
  const vb = svg.viewBox.baseVal;
  const inner = (el) => el.closest('svg') !== svg;          // shapes inside typeset formulas
  const shapes = [...svg.querySelectorAll('rect, polygon')].filter(el =>
      !inner(el) && !el.closest('defs, marker, pattern, clipPath, mask, symbol'));
  const box = (el) => { const b = el.getBBox(); return { x: b.x, y: b.y, w: b.width, h: b.height }; };
  const full = (b) => b.w >= vb.width - 1 && b.h >= vb.height - 1;
  const isMask = (el) => el.classList.contains('mask') ||
      (!el.getAttribute('stroke') && getComputedStyle(el).stroke === 'none');
  const polyPoints = (el) => [...el.points].map(p => [p.x, p.y]);
  const inPoly = (pts, x, y) => {
    let inside = false;
    for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
      const [xi, yi] = pts[i], [xj, yj] = pts[j];
      if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  };
  const labels = [...svg.querySelectorAll('text'), ...svg.querySelectorAll('g.tex')]
      .filter(el => !inner(el) && el.closest('g.tex') === (el.matches('g.tex') ? el : null) &&
                    !el.closest('defs'));
  const problems = [];
  for (const el of labels) {
    const t = box(el);
    if (t.w === 0) continue;
    const name = el.matches('g.tex') ? '$' + el.dataset.tex + '$' : el.textContent.trim();
    const cx = t.x + t.w / 2, cy = t.y + t.h / 2;
    if (t.x < vb.x + edge || t.y < vb.y + edge || t.x + t.w > vb.x + vb.width - edge ||
        t.y + t.h > vb.y + vb.height - edge)
      problems.push([name, 'runs past the viewBox edge (it will be cut off)']);
    // The smallest shape around the label's centre is its container (node, diamond or label mask).
    let best = null, bestArea = Infinity;
    for (const s of shapes) {
      const b = box(s);
      if (full(b)) continue;
      const hit = s.tagName === 'polygon' ? inPoly(polyPoints(s), cx, cy)
                                          : cx >= b.x && cx <= b.x + b.w && cy >= b.y && cy <= b.y + b.h;
      if (hit && b.w * b.h < bestArea) { best = s; bestArea = b.w * b.h; }
    }
    if (!best) continue;
    const b = box(best);
    const mask = isMask(best) && !shapes.some(s => s !== best && !isMask(s) &&
        Math.abs(box(s).x - b.x) < 0.5 && Math.abs(box(s).y - b.y) < 0.5);
    const px = mask ? 0 : padX, py = mask ? 0 : padY;
    if (best.tagName === 'polygon') {
      const pts = polyPoints(best);
      const corners = [[t.x, t.y], [t.x + t.w, t.y], [t.x, t.y + t.h], [t.x + t.w, t.y + t.h]];
      if (!corners.every(([x, y]) => inPoly(pts, x, y)))
        problems.push([name, 'sticks out of its diamond / polygon']);
      continue;
    }
    // Rounded ends (pills, rx >= 16) lose usable width at the corners.
    const rx = parseFloat(best.getAttribute('rx') || 0);
    const extra = rx >= 16 ? rx / 2 : 0;
    const left = t.x - b.x, right = b.x + b.w - (t.x + t.w);
    const top = t.y - b.y, bottom = b.y + b.h - (t.y + t.h);
    const what = mask ? 'its label mask' : 'its box';
    if (Math.min(left, right) < px + extra - 0.01)
      problems.push([name, `too wide for ${what}: ${Math.min(left, right).toFixed(1)}px from the side, ` +
                           `needs ${(px + extra).toFixed(0)}px`]);
    if (Math.min(top, bottom) < py - 0.01)
      problems.push([name, `too tall for ${what}: ${Math.min(top, bottom).toFixed(1)}px from the edge, ` +
                           `needs ${py}px`]);
  }
  return problems;
}"""


def check(path: Path, browser, block_fonts: bool) -> list[tuple[str, str]]:
    context = browser.new_context()
    if block_fonts:
        context.route("**/*", lambda route: route.abort()
                      if "fonts.g" in route.request.url else route.continue_())
    page = context.new_page()
    page.goto(path.resolve().as_uri(), wait_until="load")
    page.evaluate("() => document.fonts.ready.then(() => true)")
    problems = page.evaluate(MEASURE_JS, [PAD_X, PAD_Y, EDGE])
    context.close()
    return [tuple(p) for p in problems]


def find_problems(path: Path, browser) -> list[str]:
    """Measure ``path`` with its web fonts and with fallback fonts; one line per label that does not fit."""
    found: dict[tuple[str, str], list[str]] = {}
    for mode, block in (("web fonts", False), ("fallback fonts", True)):
        for problem in check(path, browser, block):
            found.setdefault(problem, []).append(mode)
    return [f"'{label}' {issue} ({', '.join(modes)})" for (label, issue), modes in found.items()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that diagram labels fit their boxes.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Missing dependency: pip install playwright && python -m playwright install chromium")
    failed = False
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for path in args.files:
            problems = find_problems(path, browser)
            if not problems:
                print(f"OK {path}")
                continue
            failed = True
            for problem in problems:
                print(f"FAIL {path.name}: {problem}")
        browser.close()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
