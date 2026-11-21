"""Full-text retrieval: find the PDF and extract its text per page, or, if the source page has
no PDF, read the article on the page itself (split into numbered passages).

`fetch_document` never raises for an unreachable or unreadable document. It returns a Document
whose `status` says what happened, so the scan can flag the problem and carry on.

Every request outside the feeds goes through `POLITE`: it respects each site's robots.txt and
waits at least the site's requested delay (crawl-delay) between two requests to that site.
"""

from __future__ import annotations

import io
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from urllib import robotparser
from urllib.parse import quote, urljoin, urlsplit

import requests

from .sources import USER_AGENT, Item, canonical_url

# pypdf warns about fonts it cannot fully decode (seen for math formulas in BIS reports).
# The affected characters show up as "�" in the extracted text; the warnings only clutter the log.
logging.getLogger("pypdf").setLevel(logging.ERROR)

MAX_PAGES = 300            # never extract more pages than this from one PDF
MIN_TEXT_CHARS = 500       # less text than this in the whole PDF -> treat as scanned / no text layer
MIN_WEB_CHARS = 300        # less article text than this on a web page -> nothing to analyse
PASSAGE_CHARS = 3000       # web articles are split into passages of about this size
MIN_SECONDS_PER_HOST = 3   # minimum pause between two requests to the same site
MAX_CRAWL_DELAY = 30       # a site asking for more is treated as 30 s (keeps a scan bounded)


class SlowDownload(requests.Timeout):
    """The server answered but delivered too slowly to finish within the time limit."""


class BlockedByRobots(Exception):
    """The site's robots.txt does not allow us to fetch this address."""


@dataclass
class Document:
    status: str       # ok | inaccessible | blocked | no_pdf | too_large | no_text | unreadable
    detail: str = ""                  # short human-readable reason when status != ok
    pdf_url: str | None = None
    pages: list[str] = field(default_factory=list)   # PDF: pages[0] is page 1; web: passage 1
    kind: str = "pdf"                 # pdf | web
    labels: list[str] = field(default_factory=list)  # web: section heading of each passage


# ---------- politeness: robots.txt and crawl-delay ----------

class Politeness:
    """Per-site robots.txt rules and pacing. One instance (POLITE) is shared by all downloads."""

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.clock, self.sleep = clock, sleep
        self.rules: dict[str, robotparser.RobotFileParser] = {}
        self.last: dict[str, float] = {}

    def _rules(self, url: str) -> robotparser.RobotFileParser:
        parts = urlsplit(url)
        host = f"{parts.scheme}://{parts.netloc}"
        if host not in self.rules:
            rp = robotparser.RobotFileParser()
            try:
                resp = requests.get(host + "/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=(10, 20))
                if resp.status_code >= 500:
                    rp.disallow_all = True            # site error: don't fetch for now (RFC 9309)
                else:
                    # 4xx means "no rules": everything allowed. We fetch the file with our own
                    # name, because some sites refuse Python's default client name.
                    rp.parse(resp.text.splitlines() if resp.status_code == 200 else [])
            except requests.RequestException:
                rp.disallow_all = True                # unreachable: don't fetch for now
            self.rules[host] = rp
        return self.rules[host]

    def allowed(self, url: str) -> bool:
        return self._rules(url).can_fetch(USER_AGENT, url)

    def wait(self, url: str) -> None:
        """Check robots.txt, then pause so that requests to one site keep the requested distance."""
        if not self.allowed(url):
            raise BlockedByRobots(url)
        host = urlsplit(url).netloc
        delay = min(max(MIN_SECONDS_PER_HOST, self._rules(url).crawl_delay(USER_AGENT) or 0), MAX_CRAWL_DELAY)
        if host in self.last:
            remaining = self.last[host] + delay - self.clock()
            if remaining > 0:
                self.sleep(remaining)
        self.last[host] = self.clock()


POLITE = Politeness()
BLOCKED_DETAIL = "the site's robots.txt does not allow automated access to this address"


class _TooLarge(Exception):
    pass


# ---------- finding the PDF ----------

FULL_TEXT_LABEL = re.compile(r"\bfull[\s-]+(?:text|report)\b", flags=re.I)


def discover_pdf_url(page_url: str, timeout_s: float = 120) -> str | None:
    """Find the PDF that belongs to a publication page.

    Deliberately strict, because attaching the wrong document would produce confident
    but false page citations. Accepted, in this order:
      1. the page's own address + ".pdf"
      2. the page's `citation_pdf_url` meta tag
      3. the only PDF link on the page that is on the same host (BIS sometimes shortens
         the file name, e.g. "ready-run" for the page "ready-to-run")
      4. among several same-host PDFs, the only one whose link text says "full text" or
         "full report" (FSB pages also link related documents, e.g. last year's methodology)
    Otherwise we take none.
    """
    if page_url.lower().endswith(".pdf"):
        return page_url
    return find_pdf_link(page_url, _get_page(page_url, timeout_s))


def _get_page(page_url: str, timeout_s: float) -> str:
    return _get(page_url, max_bytes=5_000_000, timeout_s=timeout_s).decode("utf-8", errors="replace")


def find_pdf_link(page_url: str, html: str) -> str | None:
    """The PDF rules of `discover_pdf_url`, applied to a page that was already downloaded."""
    expected = canonical_url(page_url).rstrip("/") + ".pdf"
    links = {canonical_url(urljoin(page_url, href)) for href in re.findall(r'href="([^"]+\.pdf)"', html, flags=re.I)}
    if expected in links:
        return expected
    meta = re.search(r'<meta[^>]+name="citation_pdf_url"[^>]+content="([^"]+)"', html, flags=re.I)
    if meta:
        return urljoin(page_url, meta.group(1))
    same_host = [u for u in links if urlsplit(u).netloc == urlsplit(expected).netloc]
    if len(same_host) == 1:
        return same_host[0]
    labelled = {canonical_url(urljoin(page_url, href))
                for href, text in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', html, flags=re.I | re.S)
                if FULL_TEXT_LABEL.search(re.sub(r"<[^>]+>", " ", text))}
    labelled &= set(same_host)
    return labelled.pop() if len(labelled) == 1 else None


# ---------- downloading ----------

def _get(url: str, max_bytes: int, timeout_s: float) -> bytes:
    """GET with a size cap, a time limit, and one retry for connection problems / 5xx errors.

    A download that is merely too slow (SlowDownload) is not retried straight away:
    a second attempt would most likely be just as slow and double the waiting time.
    """
    POLITE.wait(url)                       # robots.txt + crawl-delay (raises BlockedByRobots)
    last: Exception | None = None
    started = time.monotonic()
    for attempt in range(2):
        remaining = timeout_s - (time.monotonic() - started)   # the limit covers both attempts together
        if attempt:
            if remaining < 10:
                break
            time.sleep(3)
        try:
            return _get_once(url, max_bytes, remaining)
        except SlowDownload:
            raise
        except (requests.Timeout, requests.ConnectionError) as exc:
            last = exc
        except requests.HTTPError as exc:
            if exc.response is not None and exc.response.status_code < 500:
                raise                      # 4xx will not get better by retrying
            last = exc
    raise last  # type: ignore[misc]


def _get_once(url: str, max_bytes: int, timeout_s: float) -> bytes:
    started = time.monotonic()
    with requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(10, 30), stream=True) as resp:
        resp.raise_for_status()
        chunks, size = [], 0
        for chunk in resp.iter_content(64 * 1024):
            size += len(chunk)
            if size > max_bytes:
                raise _TooLarge()
            if time.monotonic() - started > timeout_s:
                total = int(resp.headers.get("content-length") or 0)
                of = f" of {total / 1e6:.1f}" if total else ""
                raise SlowDownload(f"download too slow: {size / 1e6:.1f}{of} MB after {timeout_s:.0f} s")
            chunks.append(chunk)
        return b"".join(chunks)


def pdf_signature(pdf_url: str) -> str | None:
    """A cheap change stamp for a PDF on the server (no download): etag, last-modified, size.
    None if the server cannot be asked or gives none of these."""
    try:
        POLITE.wait(pdf_url)
        resp = requests.head(pdf_url, headers={"User-Agent": USER_AGENT}, timeout=(10, 15), allow_redirects=True)
        resp.raise_for_status()
    except (requests.RequestException, BlockedByRobots):
        return None
    parts = [resp.headers.get(h, "") for h in ("etag", "last-modified", "content-length")]
    return "|".join(parts) if any(parts) else None


# ---------- text extraction ----------

def extract_pages(pdf_bytes: bytes) -> list[str]:
    """Return the text of each page. Index 0 is PDF page 1 (what a viewer opens with #page=1)."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = []
    for page in reader.pages[:MAX_PAGES]:
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""                      # one broken page should not lose the whole document
        pages.append(text.replace("\x00", "").strip())
    return pages


def fetch_document(item: Item, max_mb: int = 25, timeout_s: float = 120) -> Document:
    """PDF if the source has one, otherwise the article text of the source page.
    `timeout_s` is the time limit for each download (source page, then PDF)."""
    html = None
    pdf_url = item.pdf_url
    if not pdf_url and item.url.lower().endswith(".pdf"):
        pdf_url = item.url
    if not pdf_url:
        try:
            html = _get_page(item.url, timeout_s)          # fetched once: PDF search + web text
        except BlockedByRobots:
            return Document("blocked", BLOCKED_DETAIL)
        except _TooLarge:
            return Document("inaccessible", "source page too large to read")
        except requests.RequestException as exc:
            return Document("inaccessible", f"source page not reachable ({_short(exc)})")
        pdf_url = find_pdf_link(item.url, html)
    if not pdf_url:
        return web_document(item.url, html)

    try:
        data = _get(pdf_url, max_bytes=max_mb * 1_000_000, timeout_s=timeout_s)
    except BlockedByRobots:
        return Document("blocked", BLOCKED_DETAIL, pdf_url)
    except _TooLarge:
        return Document("too_large", f"PDF is larger than {max_mb} MB", pdf_url)
    except requests.RequestException as exc:
        return Document("inaccessible", f"PDF not reachable ({_short(exc)})", pdf_url)

    if b"%PDF" not in data[:1024]:
        return Document("unreadable", "the link did not return a PDF file", pdf_url)
    try:
        pages = extract_pages(data)
    except Exception as exc:
        return Document("unreadable", f"PDF could not be parsed ({type(exc).__name__})", pdf_url)
    if sum(len(p) for p in pages) < MIN_TEXT_CHARS:
        return Document("no_text", "PDF has no text layer (probably scanned)", pdf_url)
    return Document("ok", "", pdf_url, pages)


# ---------- web pages without a PDF ----------

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def web_document(url: str, html: str) -> Document:
    """Main article text of a web page (menus, footers, cookie banners removed), in passages."""
    import warnings
    warnings.filterwarnings("ignore", message="SOCKS support")   # harmless import notice from urllib3
    import trafilatura

    markdown = trafilatura.extract(html, url=url, output_format="markdown", include_tables=True,
                                   include_comments=False, favor_precision=True) or ""
    passages, labels = split_passages(markdown)
    if sum(len(p) for p in passages) < MIN_WEB_CHARS:
        return Document("no_text", "no PDF link and no readable article text on the source page")
    return Document("ok", "", None, passages, kind="web", labels=labels)


def split_passages(markdown: str, size: int = PASSAGE_CHARS) -> tuple[list[str], list[str]]:
    """Split article text into numbered passages for citations.

    A new passage starts at every section heading (levels 1-3) and whenever a passage reaches
    about `size` characters (always at a paragraph boundary). Each passage is labelled with its
    section heading. Smaller headings (often "Chart B.1") stay inside the text, so figure and
    chart labels can still be checked. Markdown symbols are removed, because quotes are checked
    against this text.
    """
    passages, labels = [], []
    current: list[str] = []
    label = ""

    def close():
        text = "\n\n".join(current).strip()
        if text:
            passages.append(text)
            labels.append(label)
        current.clear()

    for block in re.split(r"\n\s*\n", markdown):
        block = block.strip()
        if not block:
            continue
        heading = _HEADING.match(block.splitlines()[0])
        if heading and len(heading.group(1)) <= 3:
            close()
            label = _plain_markdown(heading.group(2))
            block = "\n".join(block.splitlines()[1:]).strip()
            current.append(label)                       # the heading is part of the passage text
            if not block:
                continue
        block = _plain_markdown(block)
        if current and sum(len(c) for c in current) + len(block) > size:
            close()
        current.append(block)
    close()
    return passages, labels


def _plain_markdown(text: str) -> str:
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.M)                 # smaller headings: keep the words
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)             # [text](link) -> text
    text = re.sub(r"(\*\*|__|\*|`)", "", text)                          # emphasis, code marks
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|>])", r"\1", text)           # escaped characters
    text = re.sub(r"^\s*[-+]\s+", "- ", text, flags=re.M)
    return text.strip()


def text_fragment_link(url: str, quote_text: str) -> str:
    """Link that makes the browser scroll to and highlight the quote (#:~:text=start,end).
    Browsers without support simply open the page."""
    words = quote_text.split()
    if not words:
        return url

    def enc(part: list[str]) -> str:
        return quote(" ".join(part), safe="").replace("-", "%2D")

    frag = enc(words) if len(words) <= 8 else f"{enc(words[:4])},{enc(words[-4:])}"
    return f"{url}#:~:text={frag}"


def _short(exc: Exception) -> str:
    if isinstance(exc, SlowDownload):
        return str(exc)
    resp = getattr(exc, "response", None)
    if resp is not None:
        return f"HTTP {resp.status_code}"
    return type(exc).__name__


# ---------- text for the prompt ----------

def paged_text(pages: list[str], max_chars: int, labels: list[str] | None = None) -> tuple[str, int]:
    """Join whole pages with [[page N]] markers until `max_chars` is reached. With `labels`
    (web articles) the markers read [[passage N | section: heading]].

    Returns (text, number_of_pages_included). Pages are never cut in half, except
    when page 1 alone is longer than the limit.
    """
    parts, total = [], 0
    for n, page in enumerate(pages, start=1):
        if labels is None:
            marker = f"[[page {n}]]"
        else:
            label = labels[n - 1] if n - 1 < len(labels) else ""
            marker = f"[[passage {n} | section: {label}]]" if label else f"[[passage {n}]]"
        chunk = f"{marker}\n{page}\n"
        if total + len(chunk) > max_chars:
            if n == 1:
                parts.append(chunk[:max_chars])
            break
        parts.append(chunk)
        total += len(chunk)
    return "\n".join(parts), len(parts)


# ---------- checking citations against the page text ----------

def alnum(text: str) -> str:
    """Letters and digits only, lower-cased. Makes quote matching robust against PDF
    line breaks, hyphenation, ligatures and typographic quotes."""
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in text if ch.isalnum())


def locate_quote(quote: str, cited_page: int, pages: list[str]) -> tuple[str, int | None]:
    """Check where a quote really appears.

    Returns (status, page):
      verified     — found on the cited page
      other_page   — found, but on a different page (returned)
      spans_pages  — found across the break between the returned page and the next
      near_match   — almost word for word on the returned page, with small differences
                     (footnote marks inside the sentence, omitted words, a rebuilt table row)
      not_found    — not in the analysed pages
      too_short    — fewer than 20 letters/digits: too little to verify
    """
    # A quote with "…" is checked as fragments that must all be on the same page.
    fragments = [f for f in (alnum(p) for p in re.split(r"\[?(?:\.\.\.|…)\]?", quote)) if f]
    if sum(len(f) for f in fragments) < 20:
        return "too_short", None
    norm = [alnum(p) for p in pages]

    def on(text: str) -> bool:
        return all(f in text for f in fragments)

    if 1 <= cited_page <= len(norm) and on(norm[cited_page - 1]):
        return "verified", cited_page
    for n, text in enumerate(norm, start=1):
        if on(text):
            return "other_page", n
    for n in range(1, len(norm)):
        if on(norm[n - 1] + norm[n]):
            return "spans_pages", n
    quote_text = "".join(fragments)
    order = ([cited_page] if 1 <= cited_page <= len(norm) else []) + [
        n for n in range(1, len(norm) + 1) if n != cited_page]
    for n in order:
        if _overlap(quote_text, norm[n - 1]) >= NEAR_MATCH:
            return "near_match", n
    return "not_found", None


NEAR_MATCH = 0.85      # share of the quote that must appear on the page, in order
MIN_BLOCK = 8          # ignore shared runs shorter than this many characters (chance matches)


def _overlap(quote: str, page: str) -> float:
    """Share of `quote` found on `page` as in-order runs of at least MIN_BLOCK characters."""
    blocks = SequenceMatcher(None, quote, page, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks if b.size >= MIN_BLOCK) / len(quote)


def locator_on_page(locator_type: str, locator: str, page_text: str) -> bool | None:
    """For "Figure 3" / "Table 2" / "Chart B.1": does that label appear on the page?
    None = not checkable."""
    if locator_type not in ("figure", "table"):
        return None
    text = alnum(page_text)
    label = alnum(locator or "")
    if len(label) >= 4 and label in text:          # the exact label, e.g. "Chart B.1", "Chart A"
        return True
    number = re.search(r"\d+", locator or "")
    if not number:
        return None if not label else False
    prefixes = ("figure", "fig", "graph", "chart") if locator_type == "figure" else ("table", "tab")
    return any(p + number.group() in text for p in prefixes)
