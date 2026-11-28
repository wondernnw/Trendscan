"""The report as PDF for the email (user decision 2026-11-27).

Web mail such as Gmail shows an HTML attachment as source text in its preview; a PDF is shown properly
by every mail preview. The PDF is printed by a Chrome-like browser that is already installed (Chrome,
Edge, Chromium) in headless mode. Without such a browser there is no PDF: the email still goes out with
the HTML report. Nothing leaves the computer: the browser only reads a local file.

A PDF cannot fold sections (that would need JavaScript, which only Acrobat runs and mail filters block).
Instead every folded card becomes an open section with a heading, and the PDF gets bookmarks from the
headings: a foldable outline in the sidebar of every PDF reader (user decision 2026-11-28).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

log = logging.getLogger("trendscan")

TIMEOUT_S = 90
CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
NAMES = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "msedge"]


def find_browser() -> str | None:
    """Path of a Chrome-like browser; TRENDSCAN_BROWSER overrides the search."""
    if (own := os.environ.get("TRENDSCAN_BROWSER")) and Path(own).exists():
        return own
    for path in CANDIDATES:
        if Path(path).exists():
            return path
    return next((p for n in NAMES if (p := shutil.which(n))), None)


CARD = re.compile(r"<details( class=\"appendix\")?><summary>(.*?)</summary>(.*?)</details>", re.S)
PRINT_CSS = ("<style>section.card { margin:14px 0 6px; } section.card > h3 { font-size:15px; margin:0 0 4px; } "
             "section.appendix > h2 { font-size:18px; } section > .fold { padding:0; border:0; } "
             "pre { font-size:10.5px; }</style>")          # prompts: fewer wrapped lines to copy


def for_print(html: str) -> str:
    """Every folded section open, its title a heading: in a PDF nothing can be clicked open, but the
    headings become bookmarks. A card is a level-3 heading (below its section), the appendix level 2."""
    def section(m: re.Match) -> str:
        level, css = ("2", "appendix") if m.group(1) else ("3", "card")
        return f'<section class="{css}"><h{level}>{m.group(2)}</h{level}>{m.group(3)}</section>'
    out = CARD.sub(section, html).replace("Zum Aufklappen auf eine Veröffentlichung klicken. ", "") \
        .replace("Zum Aufklappen auf eine Veröffentlichung klicken.", "")
    return out.replace("</head>", PRINT_CSS + "</head>", 1)


def html_to_pdf(html: str) -> bytes | None:
    """The PDF of an HTML page, or None (no browser, error, timeout)."""
    browser = find_browser()
    if not browser:
        log.info("No PDF: no Chrome, Edge or Chromium found.")
        return None
    with tempfile.TemporaryDirectory(prefix="trendscan_pdf_") as tmp:
        page, out = Path(tmp) / "report.html", Path(tmp) / "report.pdf"
        page.write_text(for_print(html), encoding="utf-8")
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
               f"--user-data-dir={Path(tmp) / 'profile'}", "--no-pdf-header-footer",
               "--generate-pdf-document-outline",                # bookmarks from the headings
               f"--print-to-pdf={out}", page.as_uri()]
        try:
            subprocess.run(cmd, capture_output=True, timeout=TIMEOUT_S, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("No PDF: %s", exc)
            return None
        if not out.exists() or out.stat().st_size == 0:
            log.warning("No PDF: the browser wrote no file.")
            return None
        return out.read_bytes()
