# TrendScan

Tool of the Technology Trend & Innovation Management team. Since 30.11.2026 **one weekly report**
covers both former functions (Trend Scouting and the monthly Quellenscanning):

| | |
|---|---|
| Questions | Which new technology trends and signals are out there? Is there anything new in our selected sources? |
| Where | **Publication sources** = the team's list `reference/Quellenportfolio.md` (22 scanning sources since 30.11.2026: reports, radars, journals, institutions, e.g. BIS Innovation Hub, Bank of England FinTech, ECB Working Papers; feeds and watched overview pages; some are listed as "manuell prüfen"; `mode: scanning` in `config/sources.yaml`); **news sources** only in `config/sources.yaml` (`mode: scouting`: MIT TR, IEEE Spectrum, heise, Hacker News, Hugging Face Daily Papers, Import AI, The Batch, and the news of Finextra, Google Threat Intelligence and InfoQ, whose reports are in the list); plus the **free web search** in the five areas (Bing News per area, per radar trend and open queries; only quality sites: the `quality_domains` of `config/sources.yaml`, which include the sites of the news sources, plus every source of the list; the most dropped sites are named in the search log) |
| Looks for | Breakthroughs, research, start-ups, open source, new applications, adoption; new publications, **new versions and substantial updates** of studies, reports and radars |
| Report | `Trend_Scouting_<Stichtag>.md`: 1 Executive Summary (starting with the result of the week) · 2 Trends und Entwicklungen (each topic once as a card: first possible trend signals, then developments in known radar trends; 🔥🔥🔥 marks hot topics; then Weitere bemerkenswerte Funde: 🔥🔥🔥 news no topic cites) · 3 **Neue Veröffentlichungen aus dem Quellenportfolio** (each once as a folded card, most important first, with why it is interesting and its radar relation) · 4 **Prompts für Perplexity** (every hot topic: Deep Dive, Trend News or Blogbeitrag; every hot publication: Deep Dive or Lesetipp) · 5 Buzzwords · 6 Quellenverzeichnis · Anhang with search log and Scanabdeckung (reachable, check by hand, long quiet) |
| Schedule | weekly (default Fridays 12:00), with a self-check for missed developments |
| Report period | from the day after the last weekly report up to the day it is written |

Older `Quellenscanning_<Stichtag>.md` reports stay readable in the app (marked "monthly, old"). The
command `python -m trendscan scanning` only says that the Quellenscanning is part of the weekly report;
`python -m trendscan schedule setup` removes the old monthly schedule.

> **Gemini overloaded at report time?** A scheduled report whose Gemini parts failed because Gemini was briefly overloaded (HTTP 5xx, network) is written again after 30 and, if needed, another 60 minutes, and only then saved and emailed. A quota limit or a rejected key does not wait. Reports created by hand in the app never wait. Keep the Mac on until about 13:45.

Focus areas: **Data & AI, Digital Transformation, Finanztechnologien, Distributed Ledger Technology (DLT),
Cybersecurity**. `reference/Trend_Radar.md` is the reference for classification, never a search filter.

* **Daily collection** (09:00, no email): feeds only show their newest entries, so TrendScan collects
  every day; the reports select their period afterwards.
* **Mac switched off?** launchd skips a time when the Mac is off (after sleep it runs on wake). So every
  job also starts at login and catches up: the collection if the last one is more than 6 hours old,
  a report if the last scheduled report is missing. Times before a job was set up never count as missed.
* **Before a report** TrendScan collects only if the period ends today and the last collection is more
  than 6 hours old; the scouting self-check runs whenever the period reaches into the last 7 days.
* **Classification per finding** (Gemini, ~20 findings per request, cached): technology area; relation
  to the radar (Neues Signal (kein Bezug zu bestehenden Radartrends) · Teiltrend von · Obertrend, verbindet · Bezug zu ·
  Entwicklung in · nicht relevant; whether something becomes a radar trend is the team's decision) with trend IDs and reasoning; "Was ist neu" (facts per the source) separate from "Warum
  interessant" (assessment); maturity (Forschung · Ankündigung · Pilot · produktiv); vendor claims;
  new version/update; relevance for financial markets and central banks (hoch/mittel/gering/unklar).
* **Report layout**: main part for the team, one piece of information per line, citations [n] link to
  the source. Section 3: every relevant publication of the portfolio once with "Warum interessant" and the
  radar relation, all in one list of folded cards (title line visible; 🌱 neues Signal, 🌿 Teiltrend, 🌳 Obertrend,
  🔥🔥🔥 hot). The Perplexity prompts are built by TrendScan from the stored findings (no Gemini), only with
  public sources, facts from them and radar trend names; they are not in the email (user decision
  2026-11-28). Lesetipp and Trend News were dropped the same day. Section 2: the same
  logic, each topic once as a card (Was ist passiert · Warum wichtig · Bezug zum Trend · Umsetzungsstand ·
  Relevanz · Vertiefen as a concrete question where worth it), grouped as "Mögliche Trendsignale – zur
  Diskussion im Team" (only really new topics, 🌱) and "Entwicklungen in bestehenden Radartrends" (incl.
  🌿 Teiltrend, 🌳 Obertrend). A possible trend signal is always a new topic without relation to the radar;
  the app tab and the key figures count the same. Method, coverage table, search log and method
  limits in a folded "Technischer Anhang" at the end.
* **Reports**: TrendScan writes everything exact from the stored findings (titles, dates, links,
  numbered sources, coverage of every source, "keine neuen relevanten Inhalte"); Gemini writes only the
  synthesis and may cite only existing numbers. Reports are final versions (no DRAFT/APPROVED); creating
  one again for the same Stichtag replaces it. Each report is saved in `data/reports/` with a finding
  list (CSV) and emailed. The email is designed (key figures, the overview with clickable sources) and
  carries the report as a designed **HTML page** (opens in any browser, offline, printable; also a
  download in the app) plus the finding list (.csv). Its button "TrendScan öffnen" appears only if
  `TRENDSCAN_APP_URL` is an address colleagues can reach (not localhost). No artificial limits on the
  number of findings.
* **Scan rhythm vs. publication cadence**: every source is checked daily, whatever its cadence; only
  what is new is reported, so a yearly report is found on the day it appears. The cadence from the
  reference list (or `cadence:` in sources.yaml) is used in the report: rare sources without news are
  "erwartbar ruhig", and a source quiet far beyond its cadence (e.g. a daily source for 14 days, a
  monthly one for 75) is flagged in the scan coverage, usually a changed website layout.
* **Split of the source portfolio**: news streams (daily portals, blogs, daily papers; `mode: scouting`)
  feed section 2 of the weekly report, rarely publishing sources (reports, radars, journals,
  institutions; `mode: scanning`) its section 3; one daily collection serves both. Sources with news and
  big reports have two entries with the same `list_entry`: the news in scouting, the reports in scanning
  (Finextra Research, Google M-Trends, InfoQ Trends Reports). The Scanabdeckung in the appendix names the
  news portals too, so every entry of the portfolio is accounted for.
* **Old findings**: findings TrendScan found more than 2 years ago are deleted after each daily
  collection (`TRENDSCAN_KEEP_FINDINGS_DAYS`, default 730; 0 = keep forever). The reports and their
  finding lists (.csv, all findings of the period) keep them. The known links of watched pages stay,
  so old editions never come back as new.
* **Switched-off sources** (`enabled: false` in sources.yaml): their findings belong to no function and
  disappear from reports and app; they stay in the database and come back if the source is switched on.
* **Vertiefung sources** (priority in the reference list): checked daily too; their single papers are
  listed separately (folded) and not summarised, new issues/editions appear with the main publications.
* **Updates of known publications**: watched pages with `track_updates: true` are re-read weekly; a
  substantial change of their text becomes a finding "Aktualisiert: …".
* **The source list** `reference/Quellenportfolio.md` is the team's file, kept word for word (columns
  Quelle · Inhalt und Nutzen · Veröffentlichungsrhythmus · Zugang). TrendScan numbers its rows in list
  order. Each entry of `config/sources.yaml` names its row with `list_entry:` and adds what the list does
  not have: how to read it, the function (`mode`), `priority: Vertiefung`. To update the list, replace the
  file; a new row then needs an entry in sources.yaml (tests/test_portfolio.py names what is missing).
* **Reference files** in `reference/` are read only: trend names and descriptions come straight from
  `Trend_Radar.md` (a description saying the definition is still open is never sent); the scan
  coverage lists every entry of the source list. Technical setup: `config/sources.yaml`
  (feeds, link patterns, `mode: scanning|scouting`, search queries, quality sites) and
  `config/trends.yaml` (search terms per trend ID).

> **Data rule:** only public source material and the radar's trend names and short public
> descriptions are sent to Gemini. On the free tier Google may use submitted content to improve
> its products. Gemini's own Google Search is not part of the free tier (tested 20 Nov 2026).

### The app

A reader for both functions (switch in the sidebar). At the very top, a **status bar**: *Today's
collection* is ✅ Completed (also with zero new findings), 🔄 Running, ❌ Failed, ⏳ Not yet run or
❔ Status unavailable (run history unreadable, or a run that never reported back), always with the time
the last successful run finished; then how many new findings it brought for the selected function (never the total of both;
classified, waiting for Gemini – counted live –, sources not reachable), and when the next collection and the next report come. **ℹ️ How TrendScan works** explains the four steps with the
actual schedule times. Below, the **latest report** of the
selected function; older reports are chosen by year, then report, and downloaded with their
finding list (.csv). **🔍 Search in all reports** lists every report that mentions a term (with the
matching lines) and opens it. Reports are kept in one folder per year: `data/reports/2026/…`.
**Delete a report:** sidebar → ⚙️ Admin → *Delete a report* (the report shown is preselected; a
confirmation dialog asks first). The report and its finding list are deleted; the findings stay in
TrendScan, so the report can be created again for the same period.
Below, the **findings**, filtered by period (default: last 7 days), area or text. No period reaches back before the first collection: older entries are only what the feeds still listed that day, so they are not shown ("📅 … TrendScan started collecting on …"). Reports follow the same rule: a report period never starts before the first collection; the header then says "Zeitraum 21.11.2026 – … (TrendScan sammelt seit 21.11.2026)".
Every tab uses the same card as section 3 of the report: Quelle (publisher, date), Art, Worum es
geht; then **🤖 Gemini's classification**: Sektoren, Bezug zum Trend (trend names as "Name (ID)"),
Neuheitsgrad (🔥 1–3, explained), Warum interessant, Umsetzungsstand, Quellentyp, Branchen-Relevanz. The report
adds "Vertiefen" where worth it. **🗞 Recent findings**: the relevant findings, newest first.
**🗂 All**: everything collected, also rated not relevant or not yet classified; toggle buttons with
counts switch groups on and off. **🔗 By radar trend**: the relevant findings by radar trend, only
trends with findings from at least two different publishers (new patterns outside the radar are not
detected automatically). **📚 By source**: every relevant finding once, grouped like the report: the numbered sources of the portfolio (section 3), the news feeds and the web search by publisher (section 2). Creating a report by hand is the exception
(a special period, or repeating a failed report): "Create a report for a special period" under the
report. Schedules are set in the sidebar (⏰ Schedules).

### Commands

```bash
streamlit run app.py                              # the app: latest report, older reports, findings
python -m trendscan scan                          # collect now from all sources (no email)
python -m trendscan scouting [--from … --to …] [--no-email] [--collect auto|always|never]   # the weekly report
python -m trendscan report [--from … --to …] [--email]   # the weekly report only, no collection
python -m trendscan schedule setup                # daily collection 09:00, weekly report Fri 12:00
python -m trendscan schedule status
```

The earlier evidence pipeline (full text, page quotes, versions, editions) is switched off but kept:
`TRENDSCAN_PIPELINE=evidence` and `streamlit run app_evidence.py`. Sections below marked
*(evidence pipeline)* describe it.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your key after GEMINI_API_KEY=
```

Get a free key in Google AI Studio → *Get API key*. `.env` is git-ignored; never commit it.

## Run

```bash
streamlit run app.py        # opens http://localhost:8501 → click "Run scan"
python -m trendscan scan    # the same scan from the terminal
python -m trendscan history # last scans and their results
python -m trendscan prune --dry-run   # which findings are older than 2 years (deleted after every collection)
python -m trendscan digest --preview   # what the next email digest would contain
python -m pytest -v         # offline tests (fake feeds + fake Gemini)
```

## Scheduled scans

```bash
python -m trendscan schedule setup                                  # both jobs with the default times
python -m trendscan schedule install --job collect --time 09:00     # daily collection (no email)
python -m trendscan schedule install --job scouting --time 12:00    # the weekly report, Fridays
python -m trendscan schedule status
python -m trendscan schedule remove --job scouting
```

The same can be done in the app: sidebar → "⏰ Schedules" (time per job, Save / Turn off).
Jobs: `local.trendscan.scan` (daily collection), `local.trendscan.scouting` (weekly report). The monthly
`local.trendscan.scanning` is retired; `schedule setup` removes it.
The schedule always runs the project's `.venv/bin/python`, however it was set.
On macOS, `install` registers a launchd job (`~/Library/LaunchAgents/local.trendscan.scan.plist`)
that runs `python -m trendscan scan --scheduled`. If the Mac was asleep at that time, the scan runs
when it wakes up; if it was switched off, that day's scan is skipped. The schedule file contains
only paths; the API key is read from `.env` when the scan starts.

- **One scan at a time.** A lock file next to the database stops a second scan (app button or
  scheduler) while one is running. The OS releases it if a scan crashes.
- **History.** Every scan is recorded in the `scan_runs` table. The app shows the last scan,
  including scheduled ones, and a scan history; crashed or stopped scans are marked as such.
- **Longer PDF limits.** Nobody waits for a scheduled scan, so it allows 300 s per PDF and 1200 s
  in total (manual scans: 120 s / 300 s). Gemini caps are the same for both.
- **Mac sleep.** The scan runs under macOS `caffeinate`, which keeps the Mac awake until the scan
  ends (on mains power also during the short "maintenance" wakes of a sleeping Mac). On battery
  with the Mac asleep, or with the lid closed, the scan only progresses while the Mac is awake;
  for reliable timing keep the Mac on power, or choose a time when you usually work.
- **Log.** `data/logs/scan.log` (rotated at 1 MB, git-ignored). The API key is replaced by `***`
  should a library ever include it in a message.

Windows/Linux: automatic installation is not implemented. Schedule the same command with Task
Scheduler or cron, e.g. `0 7 * * * cd /path/to/trendscan && .venv/bin/python -m trendscan scan --scheduled`.
If the project lives in `~/Documents` or `~/Desktop`, macOS may block background access to it;
`~/workspace` is not affected.

## How it works

```
config/sources.yaml ─┐
                     ▼
   sources.py  fetch RSS / arXiv API → normalized Item (URL, title, authors, date, stable id)
                     ▼
   runs.py     lock (one scan at a time) + record in `scan_runs`  ← app button, CLI, scheduler
                     ▼
   storage.py  SQLite `items` (PRIMARY KEY item_id → no duplicates)
                     ▼
   scan.py     revision check: arXiv API (current version of known papers), HEAD request
               (change stamp of known report PDFs) → changed documents are fetched again
                     ▼
   documents.py  papers/reports (per source: `fulltext`): find PDF → text per page; no PDF → read
                 the article on the page itself → numbered passages. robots.txt and crawl-delay
                 respected. PDF versions archived in `document_versions`
                 (unreachable, blocked, too slow, too large, scanned → flagged, abstract is used instead)
                     ▼
   scan.py     cache_key = content hash + profiles version + model + prompt version
                           (+ hash of the document text sent, for full-text analyses)
               matches stored analysis?  → reuse (no API call)
               otherwise                 → analysis.py → Gemini (JSON schema) → our checks
               429 / auth / network      → stop calling Gemini, leave items "pending"
                     ▼
   versions.py   two versions of a document → own text comparison → Gemini summarizes only
                 the passages that differ → quotes checked against both versions
                     ▼
   editions.py   new edition of a recurring report (title without year/issue matches, same
                 publisher) → linked to the previous edition → Gemini compares the opening
                 pages of both → quotes checked against each edition
                     ▼
   app.py      Streamlit evidence inbox
```

| File | Responsibility |
|---|---|
| `trendscan/config.py` | Settings from env/.env; the only place the API key is read |
| `trendscan/sources.py` | Fetch + normalize feeds; stable ids; content fingerprint |
| `trendscan/documents.py` | Polite fetching (robots.txt, crawl-delay); PDFs per page or web articles per passage; check quotes and figure/table labels |
| `trendscan/versions.py` | Compare two versions (ignoring moved and re-flowed text), prompt and checks for the change summary |
| `trendscan/editions.py` | Link new editions of recurring publications to the previous edition; comparison prompt |
| `trendscan/storage.py` | SQLite tables `items`, `analyses`, `documents`, `document_versions`, `version_changes`, `edition_links`, `scan_runs`, `digests` |
| `trendscan/analysis.py` | Prompts, output schemas, Gemini call, error classification, citation checks |
| `trendscan/scan.py` | Orchestration, caching decision, throttling, per-scan caps |
| `trendscan/runs.py` | One-scan-at-a-time lock, scan history, settings for scheduled scans |
| `trendscan/schedule.py` | Install/remove the macOS launchd schedule |
| `trendscan/__main__.py` | Command line (`scan`, `schedule`, `history`, `digest`), log file |
| `trendscan/digest.py` | Email digest: collect what is new, build the email, save (test mode) or send |
| `app.py` | UI only |

## Configuration

| Setting | Where | Default |
|---|---|---|
| Pipeline | `TRENDSCAN_PIPELINE` | `radar` (trend scouting); `evidence` = earlier pipeline |
| Sources, page watch, web search | `config/sources.yaml` | see "Trend scouting" above |
| Trend radar | `config/trends.yaml` (bump `version` after edits → all findings are classified again) | 23 trends |
| Findings per Gemini request | `TRENDSCAN_RADAR_BATCH_SIZE` | 20 |
| Trend profiles (evidence pipeline) | `config/trend_profiles.yaml` | 5 fictional profiles |
| Model | `TRENDSCAN_GEMINI_MODEL` | `gemini-3.5-flash-lite` |
| Max Gemini calls per scan | `TRENDSCAN_MAX_ANALYSES_PER_SCAN` | 30 |
| Pause between calls (s) | `TRENDSCAN_SECONDS_BETWEEN_CALLS` | 12 (≈ 5 requests/min) |
| Text sent per document | `TRENDSCAN_MAX_DOC_CHARS` | 60000 characters (whole pages from page 1) |
| Full-text analyses per scan | `TRENDSCAN_MAX_FULLTEXT_PER_SCAN` | 10 |
| PDF size limit | `TRENDSCAN_MAX_PDF_MB` | 25 |
| Time limit per PDF download (s) | `TRENDSCAN_PDF_TIMEOUT_SECONDS` | 120 |
| Time budget for PDF downloads per scan (s) | `TRENDSCAN_MAX_DOC_SECONDS_PER_SCAN` | 300 |
| Revision check window | `TRENDSCAN_REVISION_CHECK_DAYS` | 90 days since an item was first seen |
| PDF time limits, scheduled scans (s) | `TRENDSCAN_SCHEDULED_PDF_TIMEOUT_SECONDS`, `TRENDSCAN_SCHEDULED_DOC_SECONDS_PER_SCAN` | 300, 1200 |
| Database | `TRENDSCAN_DB_PATH` | `data/trendscan.db` |

**Free-tier limits:** limits apply per Google Cloud project (not per key); exceeding requests/min,
tokens/min or requests/day returns HTTP 429; daily quota resets at midnight Pacific time. Check
your project's current per-model limits in AI Studio. Each item costs one request.

**Short outages.** The free tier is regularly "overloaded" (HTTP 503) or slow for a minute or two.
TrendScan then waits 60 s and retries the same request once; if that fails too, it stops calling
Gemini for this scan and the remaining items stay pending. A quota limit (429), a rejected key or an
unknown model stops at once.

## Full text from web pages *(evidence pipeline)*

Many publications have no PDF (ECB articles, FSB speeches and press releases). TrendScan then reads
the article on the source page itself, using [trafilatura](https://trafilatura.readthedocs.io) to
drop menus, footers and cookie notices. The text is split into numbered **passages** (about 3,000
characters, a new one at every section heading); each passage carries its section heading.
Gemini cites passages, TrendScan checks each quote against that passage, and the inbox links to
the page with the quote highlighted (`#:~:text=…`, supported by Chrome, Edge and Safari).

Which sources get full text is set per source with `fulltext:` in `config/sources.yaml`
(default: on for papers and reports, off for news). MIT Technology Review is set to `false`: its
articles are commercial content behind a metered paywall, so only the feed teaser is used.
Web pages are not version-tracked (they change for trivial reasons).

**Polite fetching.** Every request outside the feeds checks the site's `robots.txt` (read with
TrendScan's own name; a missing file allows everything, a server error means "not now") and keeps
the site's requested pause between requests (`crawl-delay`; arXiv asks for 15 s, ECB for 5 s;
at least 3 s, at most 30 s). An address the site does not allow is flagged "blocked" and not fetched.

## Page-level evidence (papers and reports) *(evidence pipeline)*

For items of kind `paper` or `report`, TrendScan reads the PDF and asks Gemini for evidence
entries: claim, verbatim quote, PDF page, and figure/table/section where relevant. TrendScan then
checks each entry itself against the stored page text:

- **Quote**: found on the cited page, found on another page (the link is corrected), or not found (flagged).
- **Figure / table label**: checked to appear on that page.
- **Section names**: cannot be checked automatically and are shown "as reported by Gemini".

Page numbers are PDF page numbers (what a viewer opens with `#page=N`), which can differ from
the numbers printed on the pages.

## Version tracking *(evidence pipeline)*

Every scan checks whether papers and reports already in the inbox have changed at the source:

- **arXiv**: one API request returns the current version number of all stored papers.
- **Other PDFs**: a HEAD request reads the file's change stamp (etag, last-modified, size).

A changed document is downloaded again and archived next to the old one. TrendScan then compares
the two texts itself. A passage counts as changed only if some of its wording appears nowhere in
the other version, so figures that moved, shifted page breaks and re-flowed lines are ignored.
Gemini sees only the differing passages and returns a summary, whether the change is substantive,
whether an earlier assessment should be revisited, and up to six changes with quotes. Each quote
is checked against the page text of the version it is said to come from.

The inbox links both versions when both are online (arXiv keeps every version). If a publisher
replaced the file at the same address, the old version is no longer online; TrendScan says so and
compares against the text it stored.

## Email digest *(evidence pipeline; the radar pipeline emails its reports)*

After each scheduled scan TrendScan builds a digest of what no earlier digest reported:
emerging signals, trend matches, new versions with substantive changes, and new editions. Each
entry has the source link, what happened, the assessment, central-bank relevance, next step and
an evidence note (how many quotes were verified). Items without a trend match are only counted;
items not yet analysed wait for a later digest. Each section lists at most 15 entries, the rest
follow in the next digest. No new entries means no digest.

- **Test mode (default):** nothing is sent. The digest is saved to `data/digests/` as `.html`
  (browser) and `.eml` (opens in Apple Mail/Outlook), and shown in the app under "Last email digest".
- **Sending:** set `TRENDSCAN_EMAIL_MODE=smtp` and the `TRENDSCAN_SMTP_*` / `TRENDSCAN_EMAIL_TO`
  settings in `.env` (see `.env.example`). The connection is always encrypted (STARTTLS) and the
  password never appears in logs. Check with IT before sending from a script.
- `python -m trendscan digest` creates a digest now; `--preview` writes `data/digests/preview.html`
  without remembering anything as reported.

**Report email attachments:** the report as **PDF** (every mail preview shows it, also Gmail and phones),
as **HTML** (folded sections, opens in the browser by double-click; web mail like Gmail shows HTML
attachments as source text in its preview, so download it first) and the finding list as **CSV**.
The PDF is printed locally by an installed Chrome, Edge or Chromium (headless, about 5 seconds;
`TRENDSCAN_BROWSER` sets the path). Without such a browser the email goes out without the PDF.
`TRENDSCAN_EMAIL_ATTACH` chooses the attachments (default `pdf,html,csv`). **For recipients at the bank
set `TRENDSCAN_EMAIL_ATTACH=pdf`:** its mail filter drops external emails with HTML or CSV attachments
without notice (tested 27.11.2026); PDF gets through. The finding list stays in the app and the
report folder.

Feed and Gemini text is HTML-escaped in the email, and only http(s) links are kept.

Each entry has an **Open in TrendScan** button (and the email one for the whole inbox). It opens
the app at `TRENDSCAN_APP_URL` (default `http://localhost:8501`) showing just that item, with its
evidence expanded. The app runs on your computer, so the buttons work only there and only while the
app is running; on other devices use the source links in the email.

## Editions of recurring publications *(evidence pipeline)*

A new edition at a new address (BIS Annual Economic Report 2026 after 2025, Economic Bulletin
Issue 7 after Issue 6) is linked to the previous edition when:

- both are reports from the same publisher (set the same `publisher` in `sources.yaml` for
  feeds of one institution),
- both titles contain an edition marker (year, "May 2026", quarter, "Issue 7", "2nd edition"),
  the markers differ, and the titles are otherwise identical.

Wording is not compared: editions are rewritten, so shared sentences say little. Whether the
addresses follow the same pattern (`…/aer-2025`, `…/aer-2026`) is recorded and shown as
supporting evidence. Each link states why it was made.

When both PDFs are read, Gemini receives the opening pages of each edition (half the text budget
each, usually the overview) and reports the overall shift, continuing themes, up to six
differences with quotes from both editions, technology relevance and whether an earlier
assessment should be revisited. Quotes are checked against the edition they are said to come from.
"Removed" means not addressed in the compared pages of the new edition.

## Known limitations

- An edition is only linked to a previous edition that is in the inbox. FSB and ECB feeds list only
  recent items, so a yearly report's previous edition is usually not there (the BIS Annual Economic
  Report feed lists all editions, so it works from the first scan).
- Edition comparisons cover the opening pages only; in long reports the first pages include cover,
  copyright and contents.
- Web article extraction can miss text inside interactive charts or tabs, and very short pages
  (event notices) have little to analyse. Passages are TrendScan's own numbering, not the site's.
- Text-fragment links highlight the quote only in browsers that support them; Firefox opens the page.
- An item is reported in a digest once. If a later full-text analysis changes its assessment, the
  digest does not report it again.

- A paper first seen at v2 or later is not compared with versions TrendScan never read.
- For heavily revised documents, each differing passage is shown to Gemini in shortened form.

- Only the first `TRENDSCAN_MAX_DOC_CHARS` characters of a document are analysed (whole pages).
  For dense papers that is roughly 12 pages. The inbox states which pages were not analysed.
- Some servers deliver PDFs slowly (BIS at roughly 20 KB/s when measured). Downloads that exceed
  the time limit are flagged, retried on up to three scans, and then analysed from the abstract.
- A verified quote proves the sentence is in the document, not that Gemini's interpretation is right.
- News items are analysed from the feed teaser only.
- Scheduled scans are installed automatically only on macOS, and only run while the Mac is on.

## Roadmap

1. ~~Scheduled scans~~ (done)
2. ~~Linking new editions published at a new address to the previous edition~~ (done)
3. Team review workflow (status, comments, assignment)
4. More sources (BIS AER, FSB, ECB added; next: international AI news, industry reports, trend radars)
