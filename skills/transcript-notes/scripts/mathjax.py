"""Shared helpers for rendering LaTeX with MathJax inside headless Chromium (Playwright).

MathJax's SVG output turns every formula into plain SVG paths: no web fonts, no network at render time,
and the result can be dropped into a PDF page or nested inside a diagram's SVG. The MathJax bundle is
downloaded once and cached next to Mermaid's, in ~/.cache/transcript-notes/.
"""

from __future__ import annotations

from pathlib import Path

from assets_cache import cached_download

MATHJAX_VERSION = "3.2.2"
MATHJAX_URL = f"https://cdn.jsdelivr.net/npm/mathjax@{MATHJAX_VERSION}/es5/tex-svg-full.js"

# Must be defined before the bundle loads. fontCache 'none' writes the glyph paths into every formula,
# so each SVG is self-contained (no shared <defs>, no ids that could collide between formulas).
CONFIG_JS = """window.MathJax = {
  tex: { packages: {'[+]': ['ams', 'boldsymbol', 'color']} },
  svg: { fontCache: 'none' },
  startup: { typeset: false },
};"""

# tex2svg for one formula -> {svg, viewBox, error}. The <svg> MathJax returns is wrapped in <mjx-container>.
RENDER_ONE_JS = """([tex, display]) => {
  const node = MathJax.tex2svg(tex, { display });
  const svg = node.querySelector('svg');
  const error = node.querySelector('[data-mml-node="merror"]');
  // Glyphs are filled outlines. MathJax also strokes them at width 0, which some PDF renderers draw as a
  // hairline that thickens every letter; drop the stroke.
  svg.querySelectorAll('[stroke="currentColor"]').forEach(g => g.setAttribute('stroke', 'none'));
  return { svg: svg.outerHTML, viewBox: svg.getAttribute('viewBox'),
           error: error ? error.textContent : null };
}"""


def mathjax_script() -> Path:
    """Path to a cached copy of MathJax's tex-svg-full bundle, downloading it on first use."""
    return cached_download(MATHJAX_URL, f"mathjax-{MATHJAX_VERSION}-tex-svg-full.js")


def load_mathjax(page) -> None:
    """Load and start MathJax in a Playwright page."""
    page.add_script_tag(content=CONFIG_JS)
    page.add_script_tag(path=str(mathjax_script()))
    page.wait_for_function("() => window.MathJax && MathJax.startup && MathJax.startup.promise")
    page.evaluate("() => MathJax.startup.promise.then(() => true)")
