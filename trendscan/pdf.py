"""The report as PDF for the email (user decision 2026-11-27).

Web mail such as Gmail shows an HTML attachment as source text in its preview; a PDF is shown properly
by every mail preview. The PDF is printed by a Chrome-like browser that is already installed (Chrome,
Edge, Chromium) in headless mode. Without such a browser there is no PDF: the email still goes out with
the HTML report. Nothing leaves the computer: the browser only reads a local file.
"""

from __future__ import annotations

import logging
import os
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


def for_print(html: str) -> str:
    """Every folded section open: in a PDF nothing can be clicked open."""
    return html.replace("<details>", "<details open>").replace('<details class="appendix">',
                                                                '<details class="appendix" open>')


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
