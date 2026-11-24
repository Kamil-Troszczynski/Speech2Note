#!/usr/bin/env python3
"""Render a Markdown note to a print-ready PDF with the same content.

Supports headings, tables, fenced code, GitHub-style callouts (``> [!NOTE]``) and Mermaid diagrams.
Diagrams are drawn locally in headless Chromium, so the note's content is never sent to a
third-party rendering service. Mermaid's script is downloaded once and cached.

    python md_to_pdf.py notes.md               # writes notes.pdf next to it
    python md_to_pdf.py notes.md -o out.pdf

Requirements (once):  pip install markdown playwright && python -m playwright install chromium
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
from pathlib import Path

INSTALL_HINT = "pip install markdown playwright && python -m playwright install chromium"
MERMAID_VERSION = "10.9.1"
MERMAID_URL = f"https://cdn.jsdelivr.net/npm/mermaid@{MERMAID_VERSION}/dist/mermaid.min.js"
CACHE_DIR = Path.home() / ".cache" / "transcript-notes"
RENDER_TIMEOUT_MS = 30_000

CALLOUT = re.compile(r'<blockquote>\s*<p>\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*', re.IGNORECASE)
MERMAID_BLOCK = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)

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
             border-radius: 0 6px 6px 0; break-inside: avoid; }
blockquote p { margin: 4pt 0; }
blockquote.callout-warning, blockquote.callout-caution { border-left-color: #c0392b; background: #fbeceb; }
blockquote.callout-tip { border-left-color: #6b8f71; background: #eef4ef; }
.mermaid { text-align: center; margin: 12pt 0; break-inside: avoid; }
.mermaid svg { max-width: 100%; height: auto; }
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
    path = CACHE_DIR / f"mermaid-{MERMAID_VERSION}.min.js"
    if not path.is_file():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        with urllib.request.urlopen(MERMAID_URL, timeout=60) as response:
            partial.write_bytes(response.read())
        partial.replace(path)
    return path


def to_html(markdown_text: str, title: str) -> tuple[str, bool]:
    """Convert Markdown to a full HTML page; also report whether it contains Mermaid diagrams."""
    import markdown

    diagrams: list[str] = []

    def stash(match: re.Match) -> str:
        diagrams.append(match.group(1))
        return f"\n\nMERMAIDPLACEHOLDER{len(diagrams) - 1}\n\n"

    text = MERMAID_BLOCK.sub(stash, markdown_text)
    text = re.sub(r"^(\s*[-*]) \[( |x|X)\] ", _checkbox, text, flags=re.MULTILINE)
    body = markdown.markdown(text, extensions=["extra", "sane_lists", "toc"], output_format="html5")
    body = CALLOUT.sub(_callout, body)
    for index, source in enumerate(diagrams):
        block = f'<div class="mermaid">{html.escape(source)}</div>'
        body = body.replace(f"<p>MERMAIDPLACEHOLDER{index}</p>", block)
    page = (f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
            f"<style>{CSS}</style></head><body>{body}</body></html>")
    return page, bool(diagrams)


def _checkbox(match: re.Match) -> str:
    checked = " checked" if match.group(2).lower() == "x" else ""
    return f'{match.group(1)} <input type="checkbox" disabled{checked}> '


def _callout(match: re.Match) -> str:
    # The note's own bold title ("Concept: …") labels the box, so no extra English heading is added.
    return f'<blockquote class="callout callout-{match.group(1).lower()}"><p>'


def render_pdf(page_html: str, has_diagrams: bool, output: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.set_content(page_html, wait_until="load")
        if has_diagrams:
            page.add_script_tag(path=str(mermaid_script()))
            page.evaluate("""async () => {
                mermaid.initialize({ startOnLoad: false, theme: 'neutral', securityLevel: 'strict' });
                await mermaid.run({ querySelector: '.mermaid', suppressErrors: true });
            }""")
            page.wait_for_function(
                "() => [...document.querySelectorAll('.mermaid')].every(d => d.querySelector('svg'))",
                timeout=RENDER_TIMEOUT_MS)
        footer = ('<div style="font-size:8px;color:#8c7b6f;width:100%;text-align:center;">'
                  '<span class="pageNumber"></span> / <span class="totalPages"></span></div>')
        page.pdf(path=str(output), format="A4", print_background=True, display_header_footer=True,
                 header_template="<div></div>", footer_template=footer, prefer_css_page_size=True)
        browser.close()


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
    page_html, has_diagrams = to_html(source.read_text(encoding="utf-8"), title)
    render_pdf(page_html, has_diagrams, output)
    print(f"PDF written: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
