#!/usr/bin/env python3
"""Render a Markdown note to a print-ready PDF with the same content.

Supports headings, tables, fenced code, GitHub-style callouts (``> [!NOTE]``), images and diagrams:

* SVG diagrams made with the diagram-design skill, referenced as ``![alt](diagrams/name.svg)``, are
  inlined into the page, so they stay vector and keep their own fonts and styles;
* other local images (PNG, JPG, …) are embedded, so the PDF is self-contained;
* Mermaid code blocks (the fallback) are drawn locally in headless Chromium. Mermaid's script is
  downloaded once and cached;
* LaTeX math, ``$inline$`` and ``$$display$$`` (as on GitHub and Obsidian), is typeset with MathJax into
  plain SVG paths, also locally. The MathJax bundle is downloaded once and cached.

Nothing in the note is sent to a third-party rendering service.

    python md_to_pdf.py notes.md               # writes notes.pdf next to it
    python md_to_pdf.py notes.md -o out.pdf

Requirements (once):  pip install markdown playwright && python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import base64
import html
import mimetypes
import re
import sys
from pathlib import Path

from assets_cache import cached_download
from fonts import font_face_css
from mathjax import RENDER_ONE_JS, load_mathjax

INSTALL_HINT = "pip install markdown playwright && python -m playwright install chromium"
MERMAID_VERSION = "10.9.1"
MERMAID_URL = f"https://cdn.jsdelivr.net/npm/mermaid@{MERMAID_VERSION}/dist/mermaid.min.js"
RENDER_TIMEOUT_MS = 30_000
# A4 minus the @page margins, in CSS px (96 per inch): the area one box must fit into.
CONTENT_WIDTH_PX = round((210 - 16 - 16) / 25.4 * 96)
CONTENT_HEIGHT_PX = round((297 - 18 - 20) / 25.4 * 96)
LONG_BOX_SHARE = 0.4   # taller boxes often leave a large gap at the bottom of the page before them

CALLOUT = re.compile(r'<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*', re.IGNORECASE)
CALLOUT_START = re.compile(r"(\n[ \t]*\n)([ \t]*> ?\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\])", re.IGNORECASE)
MERMAID_BLOCK = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)
IMG_TAG = re.compile(r'<img\b[^>]*?\bsrc="([^"]+)"[^>]*>')
IMG_ALT = re.compile(r'\balt="([^"]*)"')
IMG_ONLY_PARAGRAPH = re.compile(r"<p>\s*(<figure\b.*?</figure>)\s*</p>", re.DOTALL)
XML_PROLOG = re.compile(r"^\s*<\?xml[^>]*\?>\s*")
GOOGLE_FONTS_IMPORT = re.compile(r"@import\s+url\(['\"]?https://fonts\.googleapis\.com/[^)]*\)\s*;?")
# Code is protected before math is looked for, so a "$" in code never starts a formula.
CODE_FENCE = re.compile(r"^(`{3,}|~{3,}).*?^\1[ \t]*$", re.DOTALL | re.MULTILINE)
CODE_SPAN = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)", re.DOTALL)
MATH_DISPLAY = re.compile(r"\$\$(.+?)\$\$", re.DOTALL)
# Pandoc's rule: no space just inside the dollars, and no digit right after the closing one ($5 and $10).
MATH_INLINE = re.compile(r"(?<![\\$\w])\$(?=[^\s$])([^$\n]*?[^\s\\$])\$(?![\d$])")
QUOTE_PREFIX = re.compile(r"^[ \t]*>[ \t]?", re.MULTILINE)

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
body { font-family: "Inter", "Segoe UI", "Helvetica Neue", Arial, "DejaVu Sans", sans-serif;
       font-size: 10.5pt; line-height: 1.55; color: #26211d; }
h1 { font-size: 21pt; margin: 0 0 6pt; color: #1f1a17; border-bottom: 3px solid #e8964f; padding-bottom: 6pt; }
h2 { font-size: 14.5pt; margin: 20pt 0 6pt; color: #b2551f; break-after: avoid; }
h3 { font-size: 12pt; margin: 14pt 0 4pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: #b2551f; text-decoration: none; }
code { font-family: "JetBrains Mono", "DejaVu Sans Mono", Consolas, monospace; font-size: 9pt;
       background: #f6efe8; padding: 1px 4px; border-radius: 3px; }
pre { background: #f6efe8; padding: 8pt 10pt; border-radius: 6px; overflow-wrap: anywhere;
      white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 8pt 0; font-size: 9.5pt; break-inside: avoid; }
th { background: #fbe8d6; text-align: left; }
th, td { border: 1px solid #ebdacb; padding: 5pt 7pt; vertical-align: top; }
blockquote { margin: 10pt 0; padding: 6pt 12pt; border-left: 4px solid #e8964f; background: #fdf4ec;
             border-radius: 0 6px 6px 0; break-inside: avoid; }  /* a box starts and ends on one page */
blockquote p { margin: 4pt 0; }
blockquote.callout-warning, blockquote.callout-caution { border-left-color: #c0392b; background: #fbeceb; }
blockquote.callout-tip { border-left-color: #6b8f71; background: #eef4ef; }
.math-display { text-align: center; margin: 8pt 0; overflow-x: auto; break-inside: avoid; }
.math-error { color: #c0392b; font-family: monospace; }
.mermaid { text-align: center; margin: 12pt 0; break-inside: avoid; }
.mermaid svg { max-width: 100%; height: auto; }
figure.diagram { margin: 12pt 0 14pt; break-inside: avoid; text-align: center; }
figure.diagram svg { display: block; width: 100%; max-width: 720px; height: auto; margin: 0 auto;
                     border-radius: 6px; }
figure.diagram img { max-width: 100%; height: auto; }
figure.diagram figcaption { font-size: 8.5pt; color: #8c7b6f; margin-top: 4pt; }
hr { border: none; border-top: 1px solid #ebdacb; margin: 16pt 0; }
input[type=checkbox] { margin-right: 4pt; }
"""


def require_dependencies() -> None:
    try:
        import markdown  # noqa: F401
        import playwright  # noqa: F401
    except ImportError:
        sys.exit(f"Missing dependencies. Install them with:\n  {INSTALL_HINT}")


def mermaid_script() -> Path:
    """Path to a cached copy of mermaid.min.js, downloading it on first use."""
    return cached_download(MERMAID_URL, f"mermaid-{MERMAID_VERSION}.min.js")


def protect_math(text: str) -> tuple[str, list[tuple[str, bool]]]:
    """Replace $…$ / $$…$$ with placeholders Markdown leaves alone; return the formulas (tex, display)."""
    code: list[str] = []
    formulas: list[tuple[str, bool]] = []

    def keep_code(match: re.Match) -> str:
        code.append(match.group(0))
        return f"CODEPLACEHOLDER{len(code) - 1}X"

    def display(match: re.Match) -> str:
        formulas.append((QUOTE_PREFIX.sub("", match.group(1)).strip(), True))
        return f"MATHPLACEHOLDER{len(formulas) - 1}X"

    def inline(match: re.Match) -> str:
        formulas.append((match.group(1), False))
        return f"MATHPLACEHOLDER{len(formulas) - 1}X"

    text = CODE_FENCE.sub(keep_code, text)
    text = CODE_SPAN.sub(keep_code, text)
    text = MATH_DISPLAY.sub(display, text)
    text = MATH_INLINE.sub(inline, text)
    text = re.sub(r"CODEPLACEHOLDER(\d+)X", lambda m: code[int(m.group(1))], text)
    return text, formulas


def insert_math(body: str, formulas: list[tuple[str, bool]]) -> str:
    """Put each formula back as an element for MathJax; a display formula alone in a paragraph is a block."""
    for index, (tex, is_display) in enumerate(formulas):
        source = html.escape(tex)
        if is_display:
            block = f'<div class="math-display" data-tex-display="1">{source}</div>'
            body = re.sub(rf"<p>\s*MATHPLACEHOLDER{index}X\s*</p>", lambda _, block=block: block, body, count=1)
        body = body.replace(f"MATHPLACEHOLDER{index}X",
                            f'<span class="math" data-tex-display="{int(is_display)}">{source}</span>')
    return body


def to_html(markdown_text: str, title: str, base_dir: Path = Path(".")) -> tuple[str, bool, bool]:
    """Convert Markdown to a full HTML page; also report whether it has Mermaid diagrams and math.

    Relative image paths are resolved against ``base_dir`` (the Markdown file's folder).
    """
    import markdown

    text, diagrams = protect_mermaid(markdown_text)
    text, formulas = protect_math(text)
    # Python-Markdown merges blockquotes separated only by a blank line (GitHub does not), so two
    # callouts in a row would become one box; an HTML comment between them keeps them apart.
    text = CALLOUT_START.sub(r"\1<!-- callout -->\n\n\2", text)
    text = re.sub(r"^(\s*[-*]) \[( |x|X)\] ", _checkbox, text, flags=re.MULTILINE)
    body = markdown.markdown(text, extensions=["extra", "sane_lists", "toc"], output_format="html5")
    body = CALLOUT.sub(_callout, body)
    body = IMG_TAG.sub(lambda m: _embed_image(m, base_dir), body)
    body = IMG_ONLY_PARAGRAPH.sub(r"\1", body)
    body = insert_math(body, formulas)
    body = insert_mermaid(body, diagrams)
    body, fonts = use_static_diagram_fonts(body)
    page = (f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f"{fonts}<style>{CSS}</style></head><body>{body}</body></html>")
    return page, bool(diagrams), bool(formulas)


def protect_mermaid(text: str) -> tuple[str, list[str]]:
    """Replace Mermaid code blocks with placeholders; return the diagram sources."""
    diagrams: list[str] = []

    def stash(match: re.Match) -> str:
        diagrams.append(match.group(1))
        return f"\n\nMERMAIDPLACEHOLDER{len(diagrams) - 1}\n\n"

    return MERMAID_BLOCK.sub(stash, text), diagrams


def insert_mermaid(body: str, diagrams: list[str]) -> str:
    """Put each Mermaid source back as an element for Mermaid to draw."""
    for index, source in enumerate(diagrams):
        block = f'<div class="mermaid">{html.escape(source)}</div>'
        body = body.replace(f"<p>MERMAIDPLACEHOLDER{index}</p>", block)
    return body


def use_static_diagram_fonts(body: str) -> tuple[str, str]:
    """Swap the diagrams' Google Fonts import for embedded static fonts; return (body, <style>).

    Static fonts embed as TrueType; Google's variable fonts would become Type 3 fonts in the PDF.
    Without inlined diagrams, or when the fonts cannot be fetched, the body is returned unchanged.
    """
    if '<figure class="diagram"><svg' not in body:
        return body, ""
    faces = font_face_css()
    if not faces:
        return body, ""
    return GOOGLE_FONTS_IMPORT.sub("", body), f"<style>{faces}</style>"


def _embed_image(match: re.Match, base_dir: Path) -> str:
    """Inline a local SVG (diagram-design export) or embed a local raster image as a data URI."""
    src = html.unescape(match.group(1))
    if re.match(r"^[a-z][a-z0-9+.-]*:", src, re.IGNORECASE):  # http:, https:, data:, file: …
        return match.group(0)
    path = (base_dir / src).resolve()
    if not path.is_file():
        print(f"Warning: image not found: {src}", file=sys.stderr)
        return match.group(0)
    alt_match = IMG_ALT.search(match.group(0))
    alt = alt_match.group(1) if alt_match else ""
    caption = f"<figcaption>{alt}</figcaption>" if alt else ""
    if path.suffix.lower() == ".svg":
        # export_svg.py namespaces ids per file, so several diagrams can share one page safely.
        svg = XML_PROLOG.sub("", path.read_text(encoding="utf-8"))
        return f'<figure class="diagram">{svg}{caption}</figure>'
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<figure class="diagram"><img src="data:{mime};base64,{data}" alt="{alt}">{caption}</figure>'


def _checkbox(match: re.Match) -> str:
    checked = " checked" if match.group(2).lower() == "x" else ""
    return f'{match.group(1)} <input type="checkbox" disabled{checked}> '


def _callout(match: re.Match) -> str:
    # The note's own bold title ("Concept: …") labels the box, so no extra English heading is added.
    return f'<blockquote class="callout callout-{match.group(1).lower()}"><p>'


def typeset_math(page) -> None:
    """Replace every formula element with MathJax SVG; report formulas MathJax could not parse."""
    load_mathjax(page)
    errors = page.evaluate("""(renderOne) => {
        const render = eval(renderOne);
        const errors = [];
        for (const el of document.querySelectorAll('[data-tex-display]')) {
            const tex = el.textContent;
            const out = render([tex, el.dataset.texDisplay === '1']);
            if (out.error) { errors.push(tex + '  ->  ' + out.error); el.classList.add('math-error'); continue; }
            el.innerHTML = out.svg;
        }
        return errors;
    }""", RENDER_ONE_JS)
    for error in errors:
        print(f"Warning: LaTeX error: {error}", file=sys.stderr)


def check_boxes(page) -> list[tuple[str, int]]:
    """Measure every callout box at print width; return (title, height in px) of the tall ones."""
    page.emulate_media(media="print")
    boxes = page.evaluate("""() => [...document.querySelectorAll('blockquote')].map(b => {
        const style = getComputedStyle(b);
        const height = b.getBoundingClientRect().height
            + parseFloat(style.marginTop) + parseFloat(style.marginBottom);
        const title = (b.querySelector('strong') || b).textContent.trim().slice(0, 60);
        return [title, Math.round(height)];
    })""")
    return [(title, height) for title, height in boxes if height > CONTENT_HEIGHT_PX * LONG_BOX_SHARE]


def draw_mermaid(page) -> None:
    """Draw every Mermaid block in the page and wait until all of them hold an SVG."""
    page.add_script_tag(path=str(mermaid_script()))
    page.evaluate("""async () => {
        mermaid.initialize({ startOnLoad: false, theme: 'neutral', securityLevel: 'strict' });
        await mermaid.run({ querySelector: '.mermaid', suppressErrors: true });
    }""")
    page.wait_for_function(
        "() => [...document.querySelectorAll('.mermaid')].every(d => d.querySelector('svg'))",
        timeout=RENDER_TIMEOUT_MS)


def report_tall_boxes(page) -> bool:
    """Warn about boxes over the page budget; return False if one is taller than a page."""
    fits = True
    for title, height in check_boxes(page):
        share = height / CONTENT_HEIGHT_PX
        if share > 1:
            fits = False
            print(f"Error: box '{title}' is {share:.0%} of a page and will be cut. Condense it.",
                  file=sys.stderr)
        else:
            print(f"Note: box '{title}' takes {share:.0%} of a page; it may leave a gap before it. "
                  "Consider condensing it.", file=sys.stderr)
    return fits


def render_pdf(page_html: str, has_diagrams: bool, output: Path, has_math: bool = False) -> bool:
    """Write the PDF; return False if a box is taller than a page (it cannot stay on one page)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": CONTENT_WIDTH_PX, "height": CONTENT_HEIGHT_PX})
        page.set_content(page_html, wait_until="load")
        # Diagram SVGs import their web fonts; wait for them (offline, the fallback fonts are used).
        page.evaluate("() => document.fonts.ready.then(() => true)")
        if has_math:
            typeset_math(page)
        if has_diagrams:
            draw_mermaid(page)
        fits = report_tall_boxes(page)
        footer = ('<div style="font-size:8px;color:#8c7b6f;width:100%;text-align:center;">'
                  '<span class="pageNumber"></span> / <span class="totalPages"></span></div>')
        page.pdf(path=str(output), format="A4", print_background=True, display_header_footer=True,
                 header_template="<div></div>", footer_template=footer, prefer_css_page_size=True)
        browser.close()
    return fits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a Markdown note to PDF (same content).")
    parser.add_argument("markdown_file", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="PDF path (default: next to the .md file)")
    args = parser.parse_args(argv)
    source: Path = args.markdown_file
    if not source.is_file():
        sys.exit(f"File not found: {source}")
    require_dependencies()
    output = args.output or source.with_suffix(".pdf")
    title = next((line[2:].strip() for line in source.read_text(encoding="utf-8").splitlines()
                  if line.startswith("# ")), source.stem)
    page_html, has_diagrams, has_math = to_html(source.read_text(encoding="utf-8"), title, source.parent)
    fits = render_pdf(page_html, has_diagrams, output, has_math)
    print(f"PDF written: {output}")
    return 0 if fits else 1


if __name__ == "__main__":
    sys.exit(main())
