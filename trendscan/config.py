"""Central settings. Every other module gets configuration from here.

Settings come from environment variables (optionally loaded from a local .env file).
The API key and the mail password are read here and nowhere else, and are never printed or logged.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
REFERENCE_DIR = PROJECT_ROOT / "reference"     # the team's reference files: read only, never changed
DATA_DIR = PROJECT_ROOT / "data"

# Load .env from the project root into os.environ (does not override variables
# that are already set in the shell).
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    # "radar" (default): trend scouting with A/B/C classification (app.py).
    # "evidence": the earlier evidence pipeline with full text and page quotes (app_evidence.py).
    pipeline: str = "radar"
    gemini_model: str = "gemini-3.5-flash-lite"
    max_analyses_per_scan: int = 30   # protects the free-tier daily quota (Gemini requests per scan)
    radar_batch_size: int = 20        # findings classified together in one Gemini request
    seconds_between_calls: float = 12  # ~5 requests/minute; measured: 7 s caused frequent 429 retries
    # Full text of papers and reports (PDF)
    max_doc_chars: int = 60_000        # text sent to Gemini per document (whole pages, from page 1)
    max_fulltext_per_scan: int = 10    # full-text analyses (and PDF downloads) per scan
    max_pdf_mb: int = 25               # larger PDFs are skipped and flagged
    pdf_timeout_seconds: float = 120   # time limit for one PDF download
    max_doc_seconds_per_scan: float = 300   # time budget for all PDF downloads in one scan
    revision_check_days: int = 90      # look for new versions of items first seen in this many days
    # Scheduled scans run unattended, so slow PDF servers can be given more time.
    scheduled_pdf_timeout_seconds: float = 300
    scheduled_doc_seconds_per_scan: float = 1200
    keep_findings_days: int = 730      # findings found longer ago are deleted (reports keep them); 0 = never
    db_path: Path = DATA_DIR / "trendscan.db"
    sources_file: Path = CONFIG_DIR / "sources.yaml"
    profiles_file: Path = CONFIG_DIR / "trend_profiles.yaml"   # evidence pipeline only
    trends_file: Path = CONFIG_DIR / "trends.yaml"            # web search terms per trend id
    trend_radar_file: Path = REFERENCE_DIR / "Trend_Radar.md"
    source_list_file: Path = REFERENCE_DIR / "Quellenportfolio.md"
    # Email digest. "test" saves each digest to data/digests/ and sends nothing;
    # "smtp" sends it through the mail server below.
    email_mode: str = "test"
    email_to: tuple[str, ...] = ()
    # Attachments of the report email. Bank mail filters let only PDF through from outside
    # (tested 2026-11-27): there set TRENDSCAN_EMAIL_ATTACH=pdf.
    email_attach: tuple[str, ...] = ("pdf", "html", "csv")
    email_from: str = "TrendScan <trendscan@localhost>"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    digest_dir: Path = DATA_DIR / "digests"
    reports_dir: Path = DATA_DIR / "reports"   # scanning reports (Markdown) and finding lists (CSV)
    app_url: str = "http://localhost:8501"     # where the app runs; digest links point here
    # repr=False keeps secrets out of print(settings), logs and tracebacks.
    gemini_api_key: str | None = field(default=None, repr=False)
    smtp_password: str | None = field(default=None, repr=False)

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)


ATTACHMENTS = ("pdf", "html", "csv")


def attachments(value: str) -> tuple[str, ...]:
    """'pdf, csv' -> ('pdf', 'csv'); empty -> all three. Unknown kinds are an error, not silently ignored."""
    kinds = [k.strip().lower() for k in value.split(",") if k.strip()]
    if not kinds:
        return Settings.email_attach
    if wrong := [k for k in kinds if k not in ATTACHMENTS]:
        raise ValueError(f"TRENDSCAN_EMAIL_ATTACH: unknown {', '.join(wrong)} (use pdf, html, csv)")
    return tuple(k for k in ATTACHMENTS if k in kinds)


def load_settings() -> Settings:
    env = os.environ
    return Settings(
        pipeline=env.get("TRENDSCAN_PIPELINE", Settings.pipeline).strip().lower(),
        radar_batch_size=int(env.get("TRENDSCAN_RADAR_BATCH_SIZE", Settings.radar_batch_size)),
        gemini_model=env.get("TRENDSCAN_GEMINI_MODEL", Settings.gemini_model),
        max_analyses_per_scan=int(env.get("TRENDSCAN_MAX_ANALYSES_PER_SCAN", Settings.max_analyses_per_scan)),
        seconds_between_calls=float(env.get("TRENDSCAN_SECONDS_BETWEEN_CALLS", Settings.seconds_between_calls)),
        max_doc_chars=int(env.get("TRENDSCAN_MAX_DOC_CHARS", Settings.max_doc_chars)),
        max_fulltext_per_scan=int(env.get("TRENDSCAN_MAX_FULLTEXT_PER_SCAN", Settings.max_fulltext_per_scan)),
        max_pdf_mb=int(env.get("TRENDSCAN_MAX_PDF_MB", Settings.max_pdf_mb)),
        pdf_timeout_seconds=float(env.get("TRENDSCAN_PDF_TIMEOUT_SECONDS", Settings.pdf_timeout_seconds)),
        max_doc_seconds_per_scan=float(env.get("TRENDSCAN_MAX_DOC_SECONDS_PER_SCAN", Settings.max_doc_seconds_per_scan)),
        revision_check_days=int(env.get("TRENDSCAN_REVISION_CHECK_DAYS", Settings.revision_check_days)),
        scheduled_pdf_timeout_seconds=float(env.get("TRENDSCAN_SCHEDULED_PDF_TIMEOUT_SECONDS",
                                                    Settings.scheduled_pdf_timeout_seconds)),
        scheduled_doc_seconds_per_scan=float(env.get("TRENDSCAN_SCHEDULED_DOC_SECONDS_PER_SCAN",
                                                     Settings.scheduled_doc_seconds_per_scan)),
        keep_findings_days=int(env.get("TRENDSCAN_KEEP_FINDINGS_DAYS", Settings.keep_findings_days)),
        db_path=Path(env.get("TRENDSCAN_DB_PATH", Settings.db_path)),
        email_mode=env.get("TRENDSCAN_EMAIL_MODE", Settings.email_mode).strip().lower(),
        email_to=tuple(a.strip() for a in env.get("TRENDSCAN_EMAIL_TO", "").split(",") if a.strip()),
        email_from=env.get("TRENDSCAN_EMAIL_FROM", Settings.email_from),
        email_attach=attachments(env.get("TRENDSCAN_EMAIL_ATTACH", "")),
        smtp_host=env.get("TRENDSCAN_SMTP_HOST") or None,
        smtp_port=int(env.get("TRENDSCAN_SMTP_PORT", Settings.smtp_port)),
        smtp_user=env.get("TRENDSCAN_SMTP_USER") or None,
        app_url=env.get("TRENDSCAN_APP_URL", Settings.app_url).strip(),
        gemini_api_key=env.get("GEMINI_API_KEY") or None,
        smtp_password=env.get("TRENDSCAN_SMTP_PASSWORD") or None,
    )


def load_sources(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [s for s in data.get("sources", []) if s.get("enabled", True)]


def load_web_search(path: Path) -> dict:
    """The `web_search:` section of sources.yaml (Bing News, Hacker News, quality domains)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("web_search") or {}


UNDEFINED_MARKERS = ("noch zu klären", "noch zu klaeren")


def parse_trend_radar(text: str) -> list[dict]:
    """Rows of the table in Trend_Radar.md: | ID | Trend | Kurzbeschreibung |.
    A description that says the definition is still open is an internal note: it is dropped
    (never sent anywhere) and the trend is marked `undefined`."""
    trends = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not line.lstrip().startswith("|") or cells[0] in ("ID", "") or set(cells[0]) <= set("-: "):
            continue
        desc = cells[2].replace("**", "").strip()
        undefined = any(m in desc.lower() for m in UNDEFINED_MARKERS)
        name = cells[1].replace("**", "").strip()
        # "BOAT | BOAT | Business Orchestration and Automation Technologies: …": the name is only the ID,
        # the full name opens the description (user decision 2026-11-30; no edit of the reference file)
        if name == cells[0] and not undefined and (m := re.match(r"([^:]{3,80}):\s", desc)):
            name = m.group(1).strip()
        trends.append({"id": cells[0], "name": name, "description": "" if undefined else desc,
                       "undefined": undefined})
    return trends


def load_trends(search_file: Path, radar_file: Path | None = None) -> tuple[str, list[dict]]:
    """Return (version, trends). Names and descriptions come from the reference Trend_Radar.md,
    the web search terms from config/trends.yaml. `version` changes whenever either file changes,
    so all findings are classified again after the radar was edited.
    Without the reference file (tests), trends.yaml may list the trends itself."""
    import hashlib
    raw = search_file.read_text(encoding="utf-8") if search_file.exists() else ""
    data = yaml.safe_load(raw) or {}
    if radar_file is not None and radar_file.exists():
        radar_text = radar_file.read_text(encoding="utf-8")
        trends = parse_trend_radar(radar_text)
        searches = data.get("search") or {}
        for t in trends:
            t["search"] = searches.get(t["id"], "") or ""
    else:
        radar_text = ""
        trends = [dict(t, undefined=not (t.get("description") or "").strip()) for t in data.get("trends", [])]
    version = hashlib.sha256((raw + radar_text).encode("utf-8")).hexdigest()[:8]
    return version, trends


CADENCES = {   # cadence -> days without anything new after which a source looks suspiciously quiet
    "daily": 14, "monthly": 75, "quarterly": 150, "semiannual": 270, "yearly": 450, "irregular": None}
CADENCE_NAMES = {"daily": "laufend/täglich", "monthly": "monatlich", "quarterly": "quartalsweise",
                 "semiannual": "halbjährlich", "yearly": "jährlich", "irregular": "unregelmäßig"}
_CADENCE_WORDS = [("semiannual", r"halbjährlich|halbjaehrlich|semi-?annual"),
                  ("quarterly", r"vierteljährlich|quartal|quarterly"),
                  ("yearly", r"jährlich|jaehrlich|annual|yearly"),
                  ("monthly", r"monatlich|monthly"),
                  ("daily", r"täglich|taeglich|kontinuierlich|daily|continuous"),
                  # "laufend" alone promises no calendar ("laufend, ohne festen Kalender"): irregular
                  ("irregular", r"unregelmäßig|unregelmaessig|projektbezogen|meilenstein|fortlaufend|ohne festen|laufend")]


def cadence_of(text: str) -> str:
    """The first cadence named in a free-text description ("Hauptbericht jährlich; ergänzende Inhalte
    laufend" -> yearly). Unknown -> irregular."""
    text = (text or "").lower()
    if re.search(r"täglich|taeglich|wöchentlich|woechentlich|kontinuierlich|daily|weekly", text):
        return "daily"                       # "laufend, typischerweise täglich": daily wins; weekly shares
                                             # the bucket (quiet for 14 days is suspicious for both)
    found = [(m.start(), key) for key, rx in _CADENCE_WORDS if (m := re.search(rx, text))]
    if not found:
        return "irregular"
    pos = min(f[0] for f in found)
    for key, _ in _CADENCE_WORDS:            # at the same position, the more specific word wins (halbjährlich)
        if (pos, key) in found:
            return key
    return "irregular"


def list_no(value) -> str:
    """'01', '1', 1 -> '1' (numbers of the source list are compared without leading zeros)."""
    text = str(value or "").strip()
    return str(int(text)) if text.isdigit() else text


def parse_source_list(text: str) -> list[dict]:
    """Entries of the reference source list. Three formats:
    - tables "| Quelle | Inhalt und Nutzen | Veröffentlichungsrhythmus | Zugang |" without numbers (the team's
      Quellenportfolio.md since 2026-11-28): numbered in the order of the list; priority, function and links
      come from config/sources.yaml (`list_entry:` names the row)
    - tables "| Nr. | Quelle | Nutzen | Zugang | Veröffentlichung | Priorität | Funktion |" (earlier version)
    - sections "### 01 · Name" followed by "- **URL:** …" and "- **Prüfung:** …" (Scanning_Sources v1.0)."""
    if entries := _unnumbered_tables(text):
        return entries
    entries = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.lstrip().startswith("|") and len(cells) >= 6 and cells[0].isdigit():
            link = re.search(r"\[([^\]]+)\]\((https?://[^)]+)\)", cells[1])
            name = (link.group(1) if link else cells[1]).strip()
            extra = re.sub(r"\[[^\]]+\]\([^)]+\)", "", cells[1]).strip(" –-")
            entries.append({"list_no": list_no(cells[0]), "name": name + (f" – {extra}" if extra else ""),
                            "url": link.group(2) if link else "", "cadence_text": cells[4],
                            "cadence": cadence_of(cells[4]), "priority": cells[5] or "Kern",
                            "function": cells[6] if len(cells) > 6 else ""})
    if entries:
        return entries
    for m in re.finditer(r"^###\s+(\d+)\s*·\s*(.+?)\s*$(.*?)(?=^###\s|^##\s|\Z)", text, flags=re.M | re.S):
        url = re.search(r"\*\*URL:\*\*\s*(\S+)", m.group(3))
        check = re.search(r"\*\*Prüfung:\*\*\s*(.+)", m.group(3))
        entries.append({"list_no": list_no(m.group(1)), "name": m.group(2), "url": url.group(1) if url else "",
                        "cadence_text": check.group(1).strip() if check else "",
                        "cadence": cadence_of(check.group(1) if check else ""), "priority": "Kern"})
    return entries


def _unnumbered_tables(text: str) -> list[dict]:
    """Rows of tables whose first column is "Quelle" (no number column), numbered in list order."""
    entries, cols = [], None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            cols = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "Quelle":
            cols = {c.lower(): i for i, c in enumerate(cells)}
            continue
        if cols is None or set("".join(cells)) <= set("-: "):
            continue
        rhythm = next((cells[i] for c, i in cols.items() if c.startswith("veröffentlichung") and i < len(cells)), "")
        entries.append({"list_no": str(len(entries) + 1), "name": cells[0], "url": "", "cadence_text": rhythm,
                        "cadence": cadence_of(rhythm), "priority": "", "function": ""})
    return entries


def same_source(a: str, b: str) -> bool:
    """Names of the list and of `list_entry:` are compared without case and spacing differences."""
    norm = lambda x: re.sub(r"\s+", " ", (x or "").replace("–", "-")).strip().lower()
    return norm(a) == norm(b)


def number_sources(sources: list[dict], entries: list[dict]) -> list[dict]:
    """Give every configured source the number of its row in the source list (`list_entry:` = name of the
    row). Sources without `list_entry` keep their own `list_no` (team additions, older configurations)."""
    out = []
    for s in sources:
        if name := s.get("list_entry"):
            match = next((e for e in entries if same_source(e["name"], name)), None)
            s = {**s, "list_no": match["list_no"] if match else ""}
        out.append(s)
    return out


FEED_HOST = re.compile(r"^(www|feeds?|rss)\.")


def quality_sites(settings: "Settings") -> tuple[list[str], list[str]]:
    """(all quality sites, sites added from the source portfolio). The web search keeps results from the
    `quality_domains` of sources.yaml AND from every source of the team's source portfolio, so a source
    the team trusts is never dropped (user decision 2026-11-30). Addresses like feed.infoq.com count as
    infoq.com."""
    from urllib.parse import urlsplit
    data = yaml.safe_load(settings.sources_file.read_text(encoding="utf-8")) or {}
    listed = [d.lower().strip() for d in ((data.get("web_search") or {}).get("quality_domains") or [])]
    _, entries = load_source_list(settings.source_list_file)
    added: list[str] = []
    for s in number_sources(data.get("sources") or [], entries):
        if not s.get("list_no"):
            continue                                   # an additional feed of TrendScan, not the portfolio
        for url in (s.get("home"), s.get("url")):
            host = FEED_HOST.sub("", urlsplit(url or "").netloc.lower())
            if host and not any(host == d or host.endswith("." + d) for d in listed + added):
                added.append(host)
    return listed + added, added


def load_source_list(path: Path) -> tuple[str, list[dict]]:
    """(title, entries) of the reference source list; ("", []) if the file is missing."""
    if not path.exists():
        return "", []
    text = path.read_text(encoding="utf-8")
    version = re.search(r"\*\*Version:\*\*\s*([\w.]+)|^Stand:\s*(.+?)\s*$|Stand:\s*([\d.]+\d)", text, flags=re.M)
    label = next(g for g in version.groups() if g).strip() if version else ""
    return f"{path.stem} ({label})" if label else path.stem, parse_source_list(text)


def load_profiles(path: Path) -> tuple[int, list[dict]]:
    """Return (version, profiles)."""
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return int(data.get("version", 1)), data.get("profiles", [])
