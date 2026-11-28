#!/usr/bin/env python3
"""Typeset LaTeX labels inside diagram-design HTML files, in place.

In a diagram, write a formula as an ordinary SVG <text> with a ``data-tex`` attribute; the element's
text is the plain fallback and its x / y / font-size / text-anchor / fill place the formula:

    <text class="sublabel" x="316" y="81" font-size="11" data-tex="r_i = y_i - F_{m-1}(x_i)">r = y - F(x)</text>

This script renders every such label with MathJax (locally, in headless Chromium) and replaces it with a
nested <svg> of plain paths, positioned so the formula's baseline and anchor match the <text> it
replaces. The result needs no fonts or scripts, so diagram-design's self_check.py, verify_geometry.py,
export_svg.py and export_png.py work on it unchanged.

The replacement keeps the LaTeX source and placement in data-* attributes, so the script is idempotent:
run it again after editing a ``data-tex`` value and the formula is re-rendered.

    python diagram_math.py diagrams/*.html

Optional attributes: data-tex-size (font size if no font-size attribute; default 12),
data-tex-anchor (start | middle | end; default text-anchor or middle), data-tex-color (default the
text's fill, else the diagram's ink colour via currentColor), data-tex-display="1" (display style).

Requirements: pip install playwright && python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mathjax import RENDER_ONE_JS, load_mathjax  # noqa: E402

TEX_TEXT = re.compile(r"<text\b(?P<attrs>[^>]*\bdata-tex=\"[^\"]*\"[^>]*)>(?P<body>.*?)</text>", re.DOTALL)
TEX_GROUP = re.compile(r"<g class=\"tex\"(?P<attrs>[^>]*)>.*?</g><!--/tex-->", re.DOTALL)
ATTR = re.compile(r"([\w:-]+)=\"([^\"]*)\"")
SVG_OPEN = re.compile(r"^<svg\b[^>]*>")


def attrs_of(fragment: str) -> dict[str, str]:
    return {name: html.unescape(value) for name, value in ATTR.findall(fragment)}


def label_from_text(match: re.Match) -> dict[str, str]:
    a = attrs_of(match.group("attrs"))
    return {
        "tex": a["data-tex"],
        "x": a.get("x", "0"),
        "y": a.get("y", "0"),
        "size": a.get("font-size", a.get("data-tex-size", "12")),
        "anchor": a.get("data-tex-anchor", a.get("text-anchor", "middle")),
        "color": a.get("data-tex-color", a.get("fill", "")),
        "display": a.get("data-tex-display", "0"),
        "fallback": re.sub(r"<[^>]+>", "", match.group("body")).strip(),
    }


def label_from_group(match: re.Match) -> dict[str, str]:
    a = attrs_of(match.group("attrs"))
    return {key: a.get(f"data-{key}" if key != "tex" else "data-tex", "") for key in
            ("tex", "x", "y", "size", "anchor", "color", "display", "fallback")}


def build_group(label: dict[str, str], svg: str, view_box: str) -> str:
    min_x, min_y, width, height = (float(v) for v in view_box.split())
    size = float(label["size"] or 12)
    scale = size / 1000.0                       # MathJax works in 1/1000 em
    w, h = width * scale, height * scale
    x = float(label["x"])
    left = {"start": x, "end": x - w}.get(label["anchor"], x - w / 2)
    top = float(label["y"]) + min_y * scale     # viewBox y=0 is the baseline
    color = label["color"]
    style = f' style="color: {html.escape(color)}"' if color else ""
    inner = SVG_OPEN.sub("", svg)               # keep MathJax's paths, write our own <svg> tag
    data = " ".join(f'data-{k}="{html.escape(v, quote=True)}"' for k, v in label.items() if k != "tex")
    return (f'<g class="tex" data-tex="{html.escape(label["tex"], quote=True)}" {data}>'
            f'<svg x="{left:.2f}" y="{top:.2f}" width="{w:.2f}" height="{h:.2f}" viewBox="{view_box}"'
            f' overflow="visible" aria-hidden="true"{style}>{inner}</g><!--/tex-->')


def process(path: Path, page) -> int:
    source = path.read_text(encoding="utf-8")
    labels: list[tuple[re.Match, dict[str, str]]] = []
    for m in TEX_GROUP.finditer(source):
        labels.append((m, label_from_group(m)))
    for m in TEX_TEXT.finditer(source):
        labels.append((m, label_from_text(m)))
    if not labels:
        return 0
    failures = 0
    out, pos = [], 0
    for m, label in sorted(labels, key=lambda item: item[0].start()):
        try:
            rendered = page.evaluate(RENDER_ONE_JS, [label["tex"], label["display"] == "1"])
        except Exception as exc:  # MathJax can throw instead of returning an merror node
            rendered = {"error": str(exc).splitlines()[0]}
        if rendered["error"]:
            print(f"{path.name}: LaTeX error in {label['tex']!r}: {rendered['error']}", file=sys.stderr)
            failures += 1
            continue
        out.append(source[pos:m.start()])
        out.append(build_group(label, rendered["svg"], rendered["viewBox"]))
        pos = m.end()
    out.append(source[pos:])
    path.write_text("".join(out), encoding="utf-8")
    print(f"{path}: {len(labels) - failures} formula(s) typeset" + (f", {failures} failed" if failures else ""))
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Typeset data-tex labels in diagram HTML files.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Missing dependency: pip install playwright && python -m playwright install chromium")
    failures = 0
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_content("<!doctype html><html><body></body></html>")
        load_mathjax(page)
        for path in args.files:
            failures += process(path, page)
        browser.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
