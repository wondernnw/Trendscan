"""Finding new material beyond feeds: free web search and watching overview pages.

  bing_news     one Bing News search (RSS, free, no key), kept only from quality sites
  hackernews    the current Hacker News front page (official Algolia API), strong stories only
  watch_page    the links to publications on an overview page that has no feed

Every result becomes an `Item` with the original address, title, publisher and date taken
from the result itself or from the publication's own page, never invented by Gemini.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

import feedparser
import requests

from .documents import POLITE, BlockedByRobots, _get_page
from .sources import USER_AGENT, Item, _pace, canonical_url, short_hash, strip_html, to_iso

log = logging.getLogger("trendscan")

BING_URL = "https://www.bing.com/news/search"
HN_URL = "https://hn.algolia.com/api/v1/search"
WEB_SOURCE = {"id": "web-bing", "name": "Websuche (Bing News)"}
HN_SOURCE = {"id": "hackernews", "name": "Hacker News (Top)"}


# ---------- quality filter ----------

def site_of(url: str) -> str:
    host = urlsplit(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def is_quality(url: str, domains: list[str]) -> bool:
    """True if the address belongs to one of the listed sites (or a subdomain of one)."""
    host = site_of(url)
    return any(host == d or host.endswith("." + d) for d in (d.lower().strip() for d in domains))


# ---------- Bing News ----------

@dataclass
class SearchResult:
    items: list[Item] = field(default_factory=list)
    dropped: int = 0               # results from sites outside the quality list
    dropped_sites: dict[str, int] = field(default_factory=dict)   # which sites, how often
    total: int = 0                 # results the search returned


def _real_url(bing_link: str) -> str:
    """Bing wraps results as bing.com/news/apiclick.aspx?…&url=<original>; return the original."""
    if "bing.com" in urlsplit(bing_link).netloc:
        target = parse_qs(urlsplit(bing_link).query).get("url")
        if target:
            return target[0]
    return bing_link


def bing_news(query: str, label: str, domains: list[str], max_items: int | None = None, days: int = 7,
              timeout: int = 30, get=requests.get) -> SearchResult:
    """Search Bing News for `query`; keep the newest results from quality sites."""
    _pace(BING_URL)
    resp = get(BING_URL, params={"q": query, "format": "rss", "qft": f'interval="{8 if days <= 7 else 9}"',
                                 "setlang": "en-us"},
               headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    entries = feedparser.parse(resp.content).entries
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out = SearchResult(total=len(entries))
    for e in entries:
        url = canonical_url(_real_url(e.get("link", "")))
        if not url.startswith("https://") and not url.startswith("http://"):
            continue
        if not is_quality(url, domains):
            out.dropped += 1
            out.dropped_sites[site_of(url)] = out.dropped_sites.get(site_of(url), 0) + 1
            continue
        published = to_iso(e.get("published_parsed"))
        if published and published < cutoff.isoformat():
            continue
        out.items.append(Item(
            item_id=f"web:{short_hash(url)}", source_id=WEB_SOURCE["id"], source_name=WEB_SOURCE["name"],
            source_kind="news", url=url, title=strip_html(e.get("title", "")),
            publisher=e.get("news_source") or site_of(url), published=published,
            summary=strip_html(e.get("summary", "")), channel="web", found_via=f"Bing News: {label}"))
    out.items = out.items[:max_items] if max_items else out.items      # default: no cap
    return out


# ---------- Hacker News ----------

def hackernews(min_points: int = 150, max_items: int | None = None, timeout: int = 30,
               get=requests.get, source: dict | None = None) -> list[Item]:
    """Stories on the Hacker News front page with at least `min_points` votes."""
    _pace(HN_URL)
    resp = get(HN_URL, params={"tags": "front_page", "hitsPerPage": 50},
               headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    hits = [h for h in resp.json().get("hits", []) if h.get("url") and (h.get("points") or 0) >= min_points]
    hits.sort(key=lambda h: h["points"], reverse=True)
    items = []
    for h in hits[:max_items] if max_items else hits:
        url = canonical_url(h["url"])
        items.append(Item(
            item_id=f"hn:{h['objectID']}", source_id=(source or HN_SOURCE)["id"], source_name=(source or HN_SOURCE)["name"],
            source_kind="news", url=url, title=h.get("title", ""), publisher=site_of(url),
            published=h.get("created_at"), summary="", channel="web",
            found_via=f"Hacker News · {h['points']} points"))
    return items


# ---------- Hugging Face Daily Papers ----------

HF_URL = "https://huggingface.co/api/daily_papers"


def hf_daily_papers(source: dict, timeout: int = 30, get=requests.get) -> list[Item]:
    """The papers of Hugging Face Daily Papers with the most upvotes (community pre-selection of AI
    research; mostly arXiv preprints, not peer reviewed)."""
    _pace(HF_URL)
    resp = get(HF_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    rows = []
    for d in resp.json():
        paper = d.get("paper") or {}
        if not paper.get("id") or not (d.get("title") or paper.get("title")):
            continue
        try:
            votes = int(paper.get("upvotes") or 0)
        except (TypeError, ValueError):
            votes = 0
        rows.append((votes, d, paper))
    rows.sort(key=lambda r: r[0], reverse=True)
    items = []
    for votes, d, paper in rows[: source.get("max_items", 20)]:
        items.append(Item(
            item_id=f"hf:{paper['id']}", source_id=source["id"], source_name=source["name"], source_kind="paper",
            url=f"https://huggingface.co/papers/{paper['id']}", title=strip_html(d.get("title") or paper["title"]),
            publisher="Hugging Face Daily Papers (Preprint)", published=d.get("publishedAt") or paper.get("publishedAt"),
            summary=strip_html(d.get("summary") or paper.get("summary") or ""),
            found_via=f"Hugging Face Daily Papers · {votes} Upvotes"))
    return items


# ---------- page watch ----------

class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href, self._text = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def page_links(page_url: str, html: str, pattern: str) -> list[tuple[str, str]]:
    """Links on the page whose address matches `pattern`, in page order, without duplicates.
    Returns (address, link text); the longest link text wins when a link appears twice."""
    parser = _Links()
    parser.feed(html)
    found: dict[str, str] = {}
    rx = re.compile(pattern)
    base = re.search(r"<base[^>]+href=[\"']([^\"']+)[\"']", html, flags=re.I)   # relative links resolve against it
    base_url = urljoin(page_url, base.group(1)) if base else page_url
    for href, text in parser.links:
        if not href or href.startswith(("mailto:", "javascript:", "#")):
            continue
        url = canonical_url(urljoin(base_url, href.split(";jsessionid")[0])).rstrip("/")
        if rx.search(url) and len(text) >= len(found.get(url, "")):
            found[url] = text
    return list(found.items())


def probe_editions(template: str, year: int | None = None, timeout: float = 30) -> list[str]:
    """Addresses built from `template` ({year} = this year and next year) that exist."""
    year = year or datetime.now().year
    found = []
    for y in (year, year + 1):
        url = template.format(year=y)
        try:
            POLITE.wait(url)
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, allow_redirects=True)
        except (BlockedByRobots, requests.RequestException):
            continue
        # A missing edition often redirects to a general page, or answers 200 with an empty
        # placeholder page. Count it only if it stays at that address and its title names the year.
        title = re.search(r"<title[^>]*>(.*?)</title>", resp.text, flags=re.S | re.I)
        if (resp.status_code == 200 and canonical_url(resp.url).rstrip("/") == canonical_url(url).rstrip("/")
                and title and str(y) in title.group(1)):
            found.append(canonical_url(url))
    return found


def page_details(url: str, timeout: float = 60) -> dict:
    """Title, date and description from the publication's own page (empty dict if unavailable)."""
    try:
        html = _get_page(url, timeout)
    except Exception:
        return {}
    try:
        import trafilatura
        meta = trafilatura.extract_metadata(html)
    except Exception:
        meta = None
    if meta is None:
        title = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.S | re.I)
        return {"title": strip_html(title.group(1)) if title else ""}
    return {"title": meta.title or "", "date": meta.date or None, "description": meta.description or ""}


GENERIC_LINK_TEXTS = {"english", "deutsch", "download", "pdf", "mehr", "more", "read more", "weiterlesen", "hier", "here",
                      "link", "report", "bericht", "hauptmenü", "menü"}


def title_from_url(url: str) -> str:
    """'…/tr_technology_radar_vol_35_en.pdf' -> 'Technology Radar Vol 35'."""
    name = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"\.(pdf|html?|aspx)$", "", name, flags=re.I)
    name = re.sub(r"(^|_)(tr|en|de|final|web)(?=_|$)", " ", name, flags=re.I)
    words = [w for w in re.split(r"[_\-\s]+", name) if w]
    return " ".join(w if w.isupper() else w.capitalize() for w in words) or url


def watch_item(source: dict, url: str, link_text: str, details: dict) -> Item:
    date = details.get("date")
    published = None
    if date:
        try:
            published = datetime.fromisoformat(date).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            published = None
    title = details.get("title") or link_text or url
    if len(title.strip()) < 15 or title.strip().lower() in GENERIC_LINK_TEXTS:
        title = f"{source['name']}: {title_from_url(url)}"     # "English", "Download" … say nothing
    return Item(
        item_id=f"{source['id']}:{short_hash(url)}", source_id=source["id"], source_name=source["name"],
        source_kind=source.get("kind", "report"), url=url, title=strip_html(title),
        publisher=source.get("publisher") or source["name"], published=published,
        summary=strip_html(details.get("description") or ""), channel="watch",
        found_via=f"Neu auf der Übersichtsseite: {source['name']}")


def _year(link: tuple[str, str]) -> int:
    years = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", " ".join(link))]
    return max(years, default=0)


FIRST_CHECK_MAX_AGE_DAYS = 31     # first check of a page: only publications of the last month are new


def watch_page(source: dict, seen: set[str], first_check_items: int = 3,
               timeout: float = 60, sleep=time.sleep, now: datetime | None = None) -> tuple[list[Item], list[str]]:
    """Check one overview page. Returns (items for NEW publications, all matching links).

    On the very first check every link is new to TrendScan, but most are old publications.
    Then only the `first_check_items` newest links (overview pages list the newest first) are
    candidates, and of those only publications of the last FIRST_CHECK_MAX_AGE_DAYS days become
    findings; a link without a date is not shown to be new (user decision 2026-11-28: a newly added
    page brought reports from 2025). Every link is remembered, so later each genuinely new link counts."""
    html = _get_page(source["url"], timeout)              # robots.txt + pacing (may raise)
    links = page_links(source["url"], html, source["link_pattern"])
    if source.get("probe"):
        known = {u for u, _ in links}
        links += [(u, "") for u in probe_editions(source["probe"]) if u not in known]
    if not seen:
        # Most overview pages list the newest first, but some go oldest first (2017 … 2026).
        # A year in the address or link text decides where there is one; page order otherwise.
        new = sorted(links, key=lambda link: -_year(link))[:first_check_items]
    else:
        new = [(u, t) for u, t in links if u not in seen]      # every genuinely new link, no cap
    items = [watch_item(source, url, text, page_details(url, timeout)) for url, text in new]
    if not seen:
        oldest = ((now or datetime.now(timezone.utc)) - timedelta(days=FIRST_CHECK_MAX_AGE_DAYS)).isoformat()
        items = [i for i in items if i.published and i.published >= oldest]
    return items, [u for u, _ in links]


# ---------- substantial updates of known publications ----------

UPDATE_CHECK_DAYS = 7          # check each known publication page at most once a week
UPDATE_THRESHOLD = 0.85        # text similarity below this counts as a substantial update
MIN_CHANGED_CHARS = 400        # ... and at least this much text must be new


def page_text(url: str, timeout: float = 60) -> str:
    """Main text of a page (navigation, footer etc. removed); '' if it cannot be read."""
    html = _get_page(url, timeout)
    try:
        import trafilatura
        return trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    except Exception:
        return ""


def _lines(text: str) -> list[str]:
    return [l.strip() for l in re.split(r"(?<=[.!?])\s+|\n+", text) if len(l.strip()) > 20]


def check_updates(source: dict, store, now: datetime | None = None, timeout: float = 60) -> list[Item]:
    """Re-read the pages of publications already known on this watched source (at most once per
    UPDATE_CHECK_DAYS). The first read only remembers the text. If the text later changed
    substantially, the change becomes a finding "Aktualisiert: <title>" with the new text as summary."""
    import difflib
    now = now or datetime.now(timezone.utc)
    due = (now - timedelta(days=UPDATE_CHECK_DAYS)).isoformat()
    updates = []
    for link in store.watch_links(source["id"]):
        if link["checked_at"] and link["checked_at"] > due:
            continue
        try:
            text = page_text(link["url"], timeout)
        except Exception:
            continue                                     # unreachable now: try again next time
        if not text:
            continue
        old = link["text"]
        store.set_watch_text(source["id"], link["url"], text, now.isoformat(timespec="seconds"))
        if not old:
            continue                                     # first read: remember only
        a, b = _lines(old), _lines(text)
        ratio = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
        added = [l for l in b if l not in set(a)]
        if ratio >= UPDATE_THRESHOLD or sum(len(l) for l in added) < MIN_CHANGED_CHARS:
            continue
        known = store.item_by_url(link["url"])
        title = known.title if known else link["url"]
        changed = round((1 - ratio) * 100)
        updates.append(Item(
            item_id=f"{source['id']}:{short_hash(link['url'])}:upd{now:%Y%m%d}", source_id=source["id"],
            source_name=source["name"], source_kind=source.get("kind", "report"), url=link["url"],
            title=f"Aktualisiert: {title}", publisher=source.get("publisher") or source["name"],
            published=now.isoformat(), summary=f"Neuer Text auf der Seite (ca. {changed} % geändert): "
                                               + " ".join(added)[:600],
            channel="watch", found_via=f"Inhaltliche Aktualisierung erkannt: {source['name']}"))
    return updates
