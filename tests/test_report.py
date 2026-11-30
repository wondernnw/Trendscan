"""The weekly report (Trend_Scouting_*; since 30.11.2026 with the Quellenscanning), following the team's prompt
templates; orchestration (collect → self-check → report → save → email) and the CLI. Offline.

Run:  .venv/bin/python -m pytest tests/test_report.py -v
"""

from __future__ import annotations

import csv
import email
import io
from dataclasses import asdict, replace
from datetime import date, datetime
from email import policy

import pytest

from trendscan import __main__ as cli
from trendscan import discovery, radar
from trendscan.analysis import GeminiUnavailable
from trendscan.radar import FindingBatch, RadarReport
from trendscan.report import (CoverageCheck, MissedTopic, ScoutingSynthesis, build_report,
                              clean_refs, default_period, email_report, in_period, save_report)
from trendscan.runs import run_function
from trendscan.storage import Store

from test_radar import FakeAnalyzer, env, finding, item  # noqa: F401  (env is a fixture)

pytestmark = pytest.mark.radar
NOW = datetime(2026, 12, 1, 12, 0).astimezone()


def f(rel="existing", trends=("QC",), **kw) -> dict:
    d = finding(1, rel, list(trends), **kw).model_dump()
    d.pop("ref")
    return d


def add(store, n, published, result, source_id="feed", channel="source", title=None, url=None):
    it = replace(item(n, source_id=source_id, channel=channel, title=title or f"Finding {n}", url=url),
                 published=published)
    store.upsert_item(it)
    if result:
        store.save_radar(it.item_id, "k", "m", result=result)
    return it


class Writer(FakeAnalyzer):
    """Fake Gemini for report syntheses: cites [1], [2] and an invalid [99]."""

    def __init__(self, fail=None, missed=()):
        super().__init__(fail=fail)
        self.missed = list(missed)

    def generate(self, prompt, schema):
        self.prompts.append(prompt)
        if self.fail:
            raise self.fail
        def topic(title, relation, trend_ids, deepen="", refs=(1,)):
            return {"title": title, "facts": "Pilot [1] [99].", "assessment": "Wichtig.", "relation": relation,
                    "trend_ids": list(trend_ids), "maturity": "Pilot", "evidence": "Pilot [1].",
                    "relevance_financial_markets": "hoch", "relevance_central_banks": "mittel", "deepen": deepen,
                    "refs": list(refs)}
        if schema is ScoutingSynthesis:
            return ScoutingSynthesis(
                executive_summary="Kurz: Agentic Payments [1].",
                topics=[topic("Agentic Payments", "new_trend", [], deepen="Wer haftet, wenn der Agent zahlt?"),
                        topic("QC", "existing", ["QC", "XX"]),
                        topic("Quantum Sensing", "subtrend", ["QC", "ZZ"], refs=(1, 99))],
                buzzwords=[{"term": "AgentPay", "explanation": "Neuer Begriff.", "refs": [1]}])
        if schema is CoverageCheck:
            return CoverageCheck(missed=[MissedTopic(area="DLT", topic="t", query=q) for q in self.missed])
        return super().generate(prompt, schema)


@pytest.fixture
def data(env):
    settings, store = env
    add(store, 1, "2026-11-05T09:00:00+00:00", f("new_trend", (), novelty=3, is_update=True,
                                                 relevance_central_banks="hoch"), title="Radar [2026] *new*")
    add(store, 2, "2026-11-06T09:00:00+00:00", f("subtrend", source_type="vendor"))
    add(store, 3, "2026-11-08T10:00:00+00:00", f("none"), title="Noise")
    add(store, 4, "2026-11-09T10:00:00+00:00", None, title="Still waiting")
    add(store, 5, "2026-10-01T10:00:00+00:00", f(), title="Outside the period")
    add(store, 6, "2026-11-07T10:00:00+00:00", f("new_trend", (), novelty=3), source_id="web", channel="web",
        title="Web candidate", url="https://good.example/w")
    for day, rows in (("2026-11-05", [{"source": "Feed", "source_id": "feed", "mode": "scanning", "status": "ok",
                                       "found": 4, "new": 4, "detail": "", "channel": "Quellenliste", "url": ""},
                                      {"source": "Watched page", "source_id": "watched", "mode": "scanning",
                                       "status": "error", "found": 0, "new": 0, "detail": "Timeout",
                                       "channel": "Seitenbeobachtung", "url": ""}]),):
        run = store.start_run("scheduled")
        store.finish_run(run, "ok", asdict(RadarReport(new=4, source_log=rows)))
        with store._conn() as c:
            c.execute("UPDATE scan_runs SET started_at=? WHERE run_id=?", (f"{day}T12:00:00+00:00", run))
    from trendscan.config import load_source_list
    return settings, store


def weekly(settings, store, analyzer=None, start=date(2026, 11, 1), end=date(2026, 11, 30)):
    return build_report(settings, store, "scouting", start, end, analyzer=analyzer or Writer(), now=NOW)


def test_default_periods():
    assert default_period("scanning", date(2026, 12, 1)) == (date(2026, 11, 1), date(2026, 11, 30))
    assert default_period("scanning", date(2026, 1, 1)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert default_period("scouting", date(2026, 11, 20)) == (date(2026, 11, 14), date(2026, 11, 20))


def main_part(md: str) -> str:
    return md.split("Technischer Anhang")[0]


def test_weekly_report_follows_the_template(data):
    """One weekly report since 30.11.2026: trends from news and web search, and the new publications of the
    portfolio's scanning sources (formerly the monthly Quellenscanning) in a section of their own."""
    settings, store = data
    rep = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=Writer(),
                       now=NOW, self_check=[("Selbstprüfung: DLT", "tokenised gold")])
    md = rep.markdown
    assert rep.filename == "Trend_Scouting_2026-11-30"
    assert md.startswith("# Technology Trend Scouting – Wochenbericht – Stichtag 30.11.2026")
    heads = [l for l in md.splitlines() if l.startswith("## ")]
    assert heads == ["## 1. Executive Summary", "## 2. Trends und Entwicklungen",
                     "## 3. Neue Veröffentlichungen aus dem Quellenportfolio (2)", "## 4. Prompts für Perplexity",
                     "## 5. Neue Buzzwords und Begriffe", "## 6. Quellenverzeichnis"]
    assert "Outside the period" not in md and "Noise" not in md and "Neuer Trend" not in md
    assert "DRAFT" not in md and "Trend News der Woche" not in md and "Lesetipp des Monats" not in md
    # news first ([1]), then the publications by source list entry, newest first ([2], [3])
    assert "Kurz: Agentic Payments [\\[1\\]](https://good.example/w)." in md
    assert ("**Auf einen Blick:** 3 relevante Funde · 2 neue Veröffentlichungen aus dem Quellenportfolio · "
            "1 mögliches Trendsignal · 3 Hot Topics (🔥🔥🔥) · 1 zum Vertiefen · 1 Hot Publikation (🔥🔥🔥) · ") in md
    assert "## 1. Executive Summary\n\n**Diese Woche:** 1 mögliches Trendsignal zur Diskussion im Team und " in md
    # 2: each topic once, as a card; only really new topics are trend signals, sub-trends are developments
    part = md.split("## 2. Trends und Entwicklungen")[1].split("## 3.")[0]
    assert "#### 🌱 Agentic Payments 🔥🔥🔥" in part                             # hot topics marked in the cards
    signals = part.split("### Mögliche Trendsignale – zur Diskussion im Team (1)")[1].split("### Entwicklungen")[0]
    known = part.split("### Entwicklungen in bestehenden Radartrends (2)")[1]
    assert "_🌱 Neue Themen ohne Bezug zu bestehenden Radartrends." in signals
    assert "#### 🌱 Agentic Payments" in signals and "Quantum Sensing" not in signals
    assert "#### 🌿 Quantum Sensing" in known and "🌿 Teiltrend eines Radartrends · 🌳 Obertrend" in known
    assert "- **Was ist passiert:** Pilot [\\[1\\]](https://good.example/w)." in signals      # [99] dropped
    assert "- **Warum wichtig:** Wichtig." in signals
    assert "- **Bezug zum Trend:** Neues Signal (kein Bezug zu bestehenden Radartrends)" in signals
    assert "- **Bezug zum Trend:** Teiltrend von Quantencomputing (QC)" in known              # ZZ dropped
    assert "- **Umsetzungsstand:** Pilot – Pilot [\\[1\\]](https://good.example/w)." in signals
    assert "- **Branchen-Relevanz:** 🏦 Finanzmärkte hoch · Zentralbanken mittel" in signals
    assert "- **Vertiefen:** Wer haftet, wenn der Agent zahlt?" in signals and signals.count("- **Vertiefen:**") == 1
    assert "#### Quantencomputing (QC)" in known and "- **Bezug zum Trend:** Entwicklung in Quantencomputing (QC)" in known
    assert part.count("#### ") == 3
    assert "Weitere bemerkenswerte Funde" not in part        # the hot publication [3] has section 3
    # 3: every publication once and folded, most important first (the new edition)
    pubs = md.split("## 3. Neue Veröffentlichungen aus dem Quellenportfolio (2)")[1].split("## 4.")[0]
    assert "<summary>🔥🔥🔥 🌱 [3] Radar \\[2026\\] \\*new\\* — Example, 05.11.2026</summary>" in pubs   # hot
    assert "<summary>🌿 [2] Finding 2 — Example, 06.11.2026</summary>" in pubs
    assert pubs.index("[3] Radar") < pubs.index("[2] Finding 2") and "Web candidate" not in pubs
    assert "- **Quelle:** Example, 05.11.2026" in pubs and "- **Warum interessant:** Wichtig." in pubs
    assert "- **Art:** 🔁 Neue Ausgabe/Version einer bestehenden Publikation" in pubs and "- **Worum es geht:** " in pubs
    assert "- **Bezug zum Trend:** 🌱 Neues Signal (kein Bezug zu bestehenden Radartrends)" in pubs
    assert "- **Branchen-Relevanz:** 🏦 Finanzmärkte gering · Zentralbanken hoch" in pubs
    legend = ("_Zum Aufklappen auf eine Veröffentlichung klicken. Bezug zum Trend: 🌱 neues Signal, kein Bezug zu "
              "bestehenden Radartrends (mögliches Trendsignal) · 🌿 Teiltrend eines Radartrends · 🌳 Obertrend, "
              "verbindet mehrere Radartrends · 🔥🔥🔥 Hot Publikation, Prompt für Perplexity unter 4._")
    assert md.count(legend) == 1 and pubs.index(legend) < pubs.index("<details>")   # once, at the top
    assert "🔗 [Zur Publikation](https://example.org/" in pubs and "⚠️ Herstellerangabe" in pubs
    assert "#### [" not in pubs and "- **Vertiefen:**" not in pubs
    # 4: the prompts of the hot topics (Deep Dive / Trend News / Blog) and hot publications (Deep Dive / Lesetipp)
    prompts = md.split("## 4. Prompts für Perplexity")[1].split("## 5.")[0]
    topics = prompts.split("### Hot Topics (3)")[1].split("### Hot Publikationen")[0]
    assert topics.count("<summary>Prompt für Perplexity: ") == 3 and "[ ] Blogbeitrag" in topics
    assert "<summary>Prompt für Perplexity: Agentic Payments</summary>" in topics
    assert "Leitfrage für den Deep Dive: Wer haftet" in topics
    publications = prompts.split("### Hot Publikationen (1)")[1]
    assert publications.count("<summary>Prompt für Perplexity: ") == 1 and "```text" in publications
    assert "<summary>Prompt für Perplexity: [3] Radar \\[2026\\] \\*new\\*</summary>" in publications
    assert "[ ] Lesetipp" in publications and "Publikation: Radar [2026] *new*" in publications
    # 5, 6
    assert "| AgentPay | Neuer Begriff. | [\\[1\\]](https://good.example/w) |" in md and "Hype" not in md
    assert "<summary>3 nummerierte Quellen anzeigen</summary>" in md
    assert "1. [Web candidate](https://good.example/w) – Example, 07.11.2026" in md
    assert "3. [Radar \\[2026\\] \\*new\\*](https://example.org/1) – Example, 05.11.2026" in md
    for gone in ("Wichtigste Technologieentwicklungen", "Mögliche Trendsignale (zu prüfen)", "## 7.", "Empfehlung:",
                 "Offene Fragen", "**Hypothese:**", "Kurzüberblick", "Beobachten", "Zur Kenntnis"):
        assert gone not in md
    # admin content only in the folded appendix: search log and the coverage of the portfolio's sources
    main = main_part(md)
    assert "Suchprotokoll" not in main and "tokenised gold" not in main and "| Nr. | Quelle |" not in main
    assert "Methodische Grenzen" not in main and "gemini-" not in main
    appendix = md.split("Technischer Anhang")[1]
    assert "<summary>Technischer Anhang (Methode, Abdeckung, Protokoll)</summary>" in md
    assert "„tokenised gold“" in appendix and "#### Scanabdeckung" in appendix
    cover = appendix.split("#### Scanabdeckung")[1].split("#### Prüfung je Quelle")[0]
    assert "- **Erreichbar:** " in cover and "nicht geprüft oder nicht erreichbar: " in cover and "4 Stanford HAI" in cover
    assert "- **Auffällig lange nichts Neues** (Quelle evtl. inaktiv): " in cover
    assert "| 4 | Stanford HAI – AI Index | Kern | quartalsweise | Watched page (Seite) | 1 (0) | 0 | 0 | ❌ nicht erreichbar: error: Timeout |" in appendix
    assert "| 10 | heise online | Kern | monatlich | Feed (Feed) | 1 (1) | 4 | 2 | ✅ geprüft |" in appendix
    assert "1 Funde konnten noch nicht eingeordnet werden" in appendix
    assert rep.counts == {"rows": 5, "relevant": 3, "waiting": 1, "scans": 1, "signals": 1, "publications": 2,
                          "updates": 1, "deepen": 1, "hot_topics": 3, "hot_publications": 1, "hot": 4}


def test_without_gemini_every_finding_and_the_publication_prompts_stay(data):
    settings, store = data
    rep = weekly(settings, store, Writer(fail=GeminiUnavailable("Quota reached (HTTP 429)")))
    md = rep.markdown
    assert rep.synthesis_problem.startswith("Quota") and "Nicht verfügbar" in md
    pubs = md.split("## 3. Neue Veröffentlichungen aus dem Quellenportfolio")[1].split("## 4.")[0]
    assert pubs.index("Radar \\[2026\\]") < pubs.index("Finding 2")          # the new edition first
    prompts = md.split("## 4. Prompts für Perplexity")[1].split("## 5.")[0]
    assert "### Hot Topics\n\n_Nicht verfügbar" in prompts                     # needs Gemini's topics
    assert "### Hot Publikationen (1)" in prompts and "[ ] Lesetipp" in prompts   # built without Gemini
    assert "Web candidate" in md.split("## 6. Quellenverzeichnis")[1]


def test_no_relevant_content_is_stated_explicitly(data):
    settings, store = data
    md = weekly(settings, store, start=date(2026, 11, 20), end=date(2026, 11, 30)).markdown
    assert "**Im Zeitraum keine relevanten Entwicklungen gefunden.**" in md
    assert "_Im Zeitraum keine neuen relevanten Veröffentlichungen in den Quellen des Portfolios._" in md
    assert "_Im Zeitraum keine Veröffentlichung mit 🔥🔥🔥._" in md


def test_scanning_is_no_report_of_its_own_any_more(data):
    settings, store = data
    with pytest.raises(ValueError, match="Teil des wöchentlichen Berichts"):
        build_report(settings, store, "scanning", date(2026, 11, 1), date(2026, 11, 30), analyzer=Writer(), now=NOW)


def test_finding_list_has_every_finding_of_the_week(data):
    settings, store = data
    rows = list(csv.reader(io.StringIO(weekly(settings, store).csv), delimiter=";"))
    assert rows[0][:4] == ["Nr.", "Beziehung", "Trends", "Bezeichnung"]
    titles = {r[5]: r for r in rows[1:]}
    assert set(titles) == {"Web candidate", "Radar [2026] *new*", "Finding 2", "Noise", "Still waiting"}
    assert titles["Noise"][1] == "nicht relevant" and titles["Still waiting"][-1] == "noch nicht eingeordnet"
    assert titles["Web candidate"][0] == "1" and titles["Finding 2"][0] == "2" and titles["Radar [2026] *new*"][0] == "3"


def test_clean_refs_drops_unknown_numbers():
    assert clean_refs("A [1, 7] b [9].", {1, 2}) == "A [1] b."
    assert clean_refs({"refs": [1, 9], "x": ["see [2][9]"]}, {1, 2}) == {"refs": [1], "x": ["see [2]"]}


def test_saving_replaces_and_email_attaches_report_and_list(data):
    settings, store = data
    rep = weekly(settings, store)
    md_path, csv_path = save_report(rep, settings.reports_dir)
    save_report(replace(rep, markdown="second"), settings.reports_dir)
    assert open(md_path, encoding="utf-8").read() == "second"            # one final version per Stichtag
    assert open(csv_path, "rb").read().startswith(b"\xef\xbb\xbf")
    location = email_report(settings, rep, when=NOW)
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    assert msg["Subject"] == ("TrendScan: Technology Trend Scouting – Wochenbericht 30.11.2026 – 3 relevante Funde, "
                              "2 neue Veröffentlichungen aus dem Quellenportfolio, 4 Hot Topics/Publikationen")
    names = [a.get_filename() for a in msg.iter_attachments()]
    assert names == ["Trend_Scouting_2026-11-30.html", "Fundliste_Trend_Scouting_2026-11-30.csv"]
    assert "Kurz: Agentic Payments" in msg.get_body(("plain",)).get_content()
    page = next(msg.iter_attachments()).get_content()
    assert page.startswith("<!doctype html>") and "<h1>Technology Trend Scouting – Wochenbericht – Stichtag 30.11.2026</h1>" in page
    assert '<p class="glance"><strong>Auf einen Blick:</strong>' in page and "<details" in page
    body = msg.get_body(("html",)).get_content()
    assert "Kurz: Agentic Payments" in body and "Trend_Scouting_2026-11-30.html" in body
    assert "TrendScan öffnen" not in body                     # localhost: colleagues could not open it
    assert ">Hot Topics und Publikationen 🔥🔥🔥</div>" in body
    assert ">neue Veröffentlichungen aus dem Quellenportfolio</div>" in body
    assert "Prompt für Perplexity" not in body and "Prompt" not in msg.get_body(("plain",)).get_content()  # not in email


def test_the_email_also_attaches_a_pdf_that_every_mail_preview_shows(data):
    settings, store = data
    rep = weekly(settings, store)
    printed = []
    location = email_report(settings, rep, when=NOW, to_pdf=lambda page: printed.append(page) or b"%PDF-1.7 test")
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    files = {a.get_filename(): a for a in msg.iter_attachments()}
    assert list(files) == ["Trend_Scouting_2026-11-30.pdf", "Trend_Scouting_2026-11-30.html",
                           "Fundliste_Trend_Scouting_2026-11-30.csv"]
    pdf = files["Trend_Scouting_2026-11-30.pdf"]
    assert pdf.get_content_type() == "application/pdf" and pdf.get_content() == b"%PDF-1.7 test"
    assert printed[0] == files["Trend_Scouting_2026-11-30.html"].get_content()      # the same report
    plain, body = msg.get_body(("plain",)).get_content(), msg.get_body(("html",)).get_content()
    assert "Anhang Trend_Scouting_2026-11-30.pdf" in plain and "zuerst herunterladen" in plain
    assert "<b>Trend_Scouting_2026-11-30.pdf</b>" in body and "zuerst herunterladen" in body
    # no browser on this computer: no PDF, no PDF hint, the email still goes out
    location = email_report(settings, rep, when=NOW, to_pdf=lambda page: None)
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    assert [a.get_filename() for a in msg.iter_attachments()][0].endswith(".html")
    assert ".pdf" not in msg.get_body(("html",)).get_content()


def test_for_bank_mail_filters_only_the_pdf_is_attached(data):
    from trendscan.config import attachments
    settings, store = data
    rep = weekly(settings, store)
    bank = replace(settings, email_attach=("pdf",))
    location = email_report(bank, rep, when=NOW, to_pdf=lambda page: b"%PDF-1.7 test")
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    assert [a.get_filename() for a in msg.iter_attachments()] == ["Trend_Scouting_2026-11-30.pdf"]
    plain, body = msg.get_body(("plain",)).get_content(), msg.get_body(("html",)).get_content()
    assert ".html" not in plain and ".csv" not in plain and "Trend_Scouting_2026-11-30.html" not in body
    assert "Fundliste" not in body and "<b>Trend_Scouting_2026-11-30.pdf</b>" in body
    # no browser: no attachment at all, and the email says where the report is
    location = email_report(bank, rep, when=NOW, to_pdf=lambda page: None)
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    assert list(msg.iter_attachments()) == []
    assert "im Bereich „Report“" in msg.get_body(("plain",)).get_content()
    assert "im Bereich „Report“" in msg.get_body(("html",)).get_content()
    assert attachments("") == ("pdf", "html", "csv") and attachments(" CSV , pdf") == ("pdf", "csv")
    with pytest.raises(ValueError, match="xlsx"):
        attachments("pdf,xlsx")


def test_pdf_opens_every_folded_section_and_needs_no_browser_to_fail_softly(monkeypatch):
    from trendscan import pdf
    page = ('<head></head><details><summary>[1] Titel</summary><div class="fold"><p>Text</p></div></details>'
            '<details class="appendix"><summary>Anhang</summary><h4>Methode</h4></details>')
    out = pdf.for_print(page)
    assert "<details" not in out and "<summary" not in out              # nothing left to click open
    assert '<section class="card"><h3>[1] Titel</h3><div class="fold"><p>Text</p></div></section>' in out
    assert '<section class="appendix"><h2>Anhang</h2><h4>Methode</h4></section>' in out   # headings: bookmarks
    assert "section.card" in out.split("</head>")[0]
    monkeypatch.setattr(pdf, "find_browser", lambda: None)
    assert real_html_to_pdf("<p>x</p>") is None           # the real converter (conftest stubs pdf.html_to_pdf)


def test_app_button_only_for_an_address_colleagues_can_reach():
    from trendscan.html_report import shared_app_url
    assert shared_app_url("http://localhost:8501") is None and shared_app_url("http://127.0.0.1:8501/") is None
    assert shared_app_url("https://trendscan.intranet.example/") == "https://trendscan.intranet.example/"


def test_html_report_escapes_feed_text_and_keeps_only_web_links():
    from trendscan.html_report import report_html
    md = ("# Technology Trend Scouting – Stichtag 24.11.2026\n\n_Zeitraum 18.11.2026 – 24.11.2026_\n\n"
          "## 1. Executive Summary\n\nNeu: <script>alert(1)</script> siehe [\\[3\\]](https://example.org/a)"
          " und [x](javascript:alert(1)).\n\n<details>\n<summary>2 Quellen anzeigen</summary>\n\n- **A**\n\n</details>\n")
    page = report_html(md, "scouting")
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
    assert 'class="cite" href="https://example.org/a"' in page and "javascript:" not in page
    assert "<summary>2 Quellen anzeigen</summary>" in page and "<strong>A</strong>" in page
    assert "#0f7b6c" in page                                  # Trend Scouting colour


def test_scouting_run_collects_checks_itself_and_reports(env, monkeypatch):
    settings, store = env
    queries = []
    orig = discovery.bing_news
    monkeypatch.setattr(discovery, "bing_news", lambda q, *a: (queries.append(q), orig(q, *a))[1])
    writer = Writer(missed=["tokenised gold"])
    rep, (md_path, _), sent = run_function(settings, store, "scouting", "manual", sleep=lambda s: None,
                                           analyzer=writer, now=datetime.now().astimezone())
    assert queries[-1] == "tokenised gold" and queries.count("tokenised gold") == 1
    runs = store.recent_runs(5)
    assert len(runs) == 2 and runs[1]["report"]["modes"] == ["scanning", "scouting"]   # both kinds of sources
    assert runs[0]["report"]["modes"] == ["scouting"] and runs[0]["report"]["queries_only"]   # the self-check
    assert md_path.endswith(f"Trend_Scouting_{date.today().isoformat()}.md") and sent.endswith(".html")
    assert "„tokenised gold“" in rep.markdown


def test_cli_report_command_writes_files(data, monkeypatch, capsys):
    settings, store = data
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("trendscan.report.GeminiAnalyzer", lambda *a, **k: Writer())
    assert cli.main(["report", "--from", "2026-11-01", "--to", "2026-11-30"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "3 relevant of 5 findings, 2 portfolio publications" in out and "Trend_Scouting_2026-11-30.md" in out
    assert cli.main(["scouting", "--from", "2026-12-01", "--to", "2026-11-01"]) == cli.EXIT_ERROR
    # the monthly Quellenscanning is part of the weekly report: the old command (and schedule) ends quietly
    assert cli.main(["scanning", "--scheduled", "--if-due"]) == cli.EXIT_OK
    assert "Teil des wöchentlichen Berichts" in capsys.readouterr().out


def test_watched_publication_counts_by_the_day_it_was_found():
    r = {"channel": "watch", "published": "2025-04-01T00:00:00+00:00", "first_seen": "2026-11-18T10:00:00+00:00"}
    assert in_period(r, date(2026, 11, 1), date(2026, 11, 30))
    assert not in_period(r | {"channel": "source"}, date(2026, 11, 1), date(2026, 11, 30))


# ---------- automatic collection and catch-up after the Mac was off ----------

from datetime import timedelta, timezone  # noqa: E402

from trendscan.report import last_due, needs_collection, report_due, wants_self_check  # noqa: E402
from trendscan.pdf import html_to_pdf as real_html_to_pdf  # noqa: E402  (imported before conftest stubs it)


def record_collection(store, finished: datetime, modes=("scanning", "scouting"), queries_only=False):
    run = store.start_run("scheduled")
    store.finish_run(run, "ok", asdict(RadarReport(modes=list(modes), queries_only=queries_only)))
    with store._conn() as c:
        c.execute("UPDATE scan_runs SET finished_at=? WHERE run_id=?",
                  (finished.astimezone(timezone.utc).isoformat(), run))


def test_collect_before_a_report_only_when_needed(env):
    settings, store = env
    now = datetime(2026, 11, 27, 12, 0).astimezone()          # a Friday, 12:00
    assert needs_collection(store, "scouting", now.date(), now)[0]                     # never collected
    record_collection(store, now - timedelta(hours=3))                                  # the 09:00 run
    needed, why = needs_collection(store, "scouting", now.date(), now)
    assert not needed and "3.0 h" in why
    assert needs_collection(store, "scouting", now.date(), now + timedelta(hours=4))[0]  # 7 h later
    assert not needs_collection(store, "scouting", date(2026, 11, 20), now + timedelta(days=3))[0]  # past period


def test_self_check_runs_do_not_count_as_a_collection(env):
    settings, store = env
    now = datetime(2026, 11, 27, 12, 0).astimezone()
    record_collection(store, now - timedelta(hours=30))
    record_collection(store, now - timedelta(hours=1), modes=("scouting",), queries_only=True)
    assert needs_collection(store, "scouting", now.date(), now)[0]


def test_self_check_only_for_recent_scouting_periods():
    today = date(2026, 11, 27)
    assert wants_self_check("scouting", today, today) and wants_self_check("scouting", date(2026, 11, 21), today)
    assert not wants_self_check("scouting", date(2026, 11, 1), today)
    assert not wants_self_check("scanning", today, today)


def test_last_scheduled_time():
    fri = {"time": "12:00", "weekday": 5}
    assert last_due("scouting", fri, datetime(2026, 11, 27, 13, 0).astimezone()).date() == date(2026, 11, 27)
    assert last_due("scouting", fri, datetime(2026, 11, 27, 11, 0).astimezone()).date() == date(2026, 11, 20)
    assert last_due("scanning", {"time": "12:00", "day": 1}, datetime(2026, 12, 3, 8, 0).astimezone()) is None


def test_missed_reports_are_due_at_login(env):
    settings, store = env
    fri = {"time": "12:00", "weekday": 5, "day": None}
    saturday = datetime(2026, 11, 28, 9, 0).astimezone()        # Mac was off on Friday
    assert report_due(settings, "scouting", saturday, fri)[0]
    settings.reports_dir.mkdir(parents=True)
    (settings.reports_dir / "Trend_Scouting_2026-11-28.md").write_text("x")
    assert not report_due(settings, "scouting", saturday, fri)[0]
    (settings.reports_dir / "Trend_Scouting_2026-11-27.md").unlink(missing_ok=True)
    nextfri = datetime(2026, 12, 4, 13, 0).astimezone()
    assert report_due(settings, "scouting", nextfri, fri)[0]                   # an older report is not enough
    (settings.reports_dir / "Trend_Scouting_2026-12-04.md").write_text("x")     # Stichtag = day it was written
    assert not report_due(settings, "scouting", nextfri, fri)[0]


def test_a_report_runs_from_the_day_after_the_last_report_up_to_today(env):
    from trendscan.report import period_problem, report_period
    settings, store = env
    today = date(2026, 12, 1)
    assert report_period(settings, store, "scouting", today) == (date(2026, 11, 25), today)   # nothing collected yet
    first = datetime(2026, 11, 21, 9, 0).astimezone()
    record_collection(store, first)
    with store._conn() as c:
        c.execute("UPDATE scan_runs SET started_at=?", (first.astimezone(timezone.utc).isoformat(),))
    assert report_period(settings, store, "scouting", today) == (date(2026, 11, 21), today)  # from the start
    settings.reports_dir.mkdir(parents=True)
    (settings.reports_dir / "Trend_Scouting_2026-10-31.md").write_text("x")       # before collecting: no gap
    assert report_period(settings, store, "scouting", today) == (date(2026, 11, 21), today)
    (settings.reports_dir / "Trend_Scouting_2026-11-25.md").write_text("x")
    (settings.reports_dir / "Quellenscanning_2026-11-28.md").write_text("x")      # an old monthly report: ignored
    assert report_period(settings, store, "scouting", today) == (date(2026, 11, 26), today)
    (settings.reports_dir / "Trend_Scouting_2026-12-01.md").write_text("x")       # today's: written again
    assert report_period(settings, store, "scouting", today) == (date(2026, 11, 26), today)
    assert "erst seit 21.11.2026" in period_problem(store, date(2026, 10, 1), date(2026, 10, 31))
    assert period_problem(store, date(2026, 11, 1), date(2026, 11, 30)) == ""     # starts at 21.11 in the report
    with pytest.raises(ValueError, match="erst seit"):
        run_function(settings, store, "scouting", "manual", start=date(2026, 10, 1), end=date(2026, 10, 31),
                     send=False, analyzer=Writer(), collect="never")
    with pytest.raises(ValueError, match="Teil des wöchentlichen Berichts"):
        run_function(settings, store, "scanning", "manual", send=False, analyzer=Writer(), collect="never")


def test_report_run_skips_collection_after_a_recent_one(env, monkeypatch):
    settings, store = env
    record_collection(store, datetime.now().astimezone() - timedelta(hours=2))
    rep, _, _ = run_function(settings, store, "scouting", "manual", send=False, analyzer=Writer(),
                             now=datetime.now().astimezone(), start=date.today() - timedelta(days=6), end=date.today())
    assert rep.collected.startswith("keine neue Sammlung nötig") and len(store.recent_runs(10)) == 1


def test_login_catch_up_collects_only_when_the_last_collection_is_old(env, monkeypatch):
    settings, store = env
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "setup_logging", lambda *a: None)
    calls = []
    monkeypatch.setattr(cli, "run_and_record", lambda *a, **k: calls.append(1) or RadarReport())
    record_collection(store, datetime.now().astimezone() - timedelta(hours=2))
    assert cli.main(["scan", "--scheduled", "--if-older-than", "12"]) == cli.EXIT_OK and calls == []
    record_collection(store, datetime.now().astimezone() - timedelta(hours=20))
    with store._conn() as c:
        c.execute("DELETE FROM scan_runs WHERE run_id = 1")
    assert cli.main(["scan", "--scheduled", "--if-older-than", "12"]) == cli.EXIT_OK and calls == [1]


def test_times_before_the_job_was_set_up_are_not_missed(env):
    settings, store = env
    fri = {"time": "12:00", "weekday": 5, "day": None,
           "installed": datetime(2026, 11, 21, 2, 0).astimezone().isoformat()}
    due, why = report_due(settings, "scouting", datetime(2026, 11, 21, 3, 0).astimezone(), fri)
    assert not due and "before the job was set up" in why                  # Fri 20 Nov: before installing
    assert report_due(settings, "scouting", datetime(2026, 11, 28, 8, 0).astimezone(), fri)[0]   # 27 Nov missed


from trendscan.report import list_reports, organize_reports, search_reports  # noqa: E402


def test_reports_are_saved_in_year_folders_and_old_ones_moved(data, tmp_path):
    settings, store = data
    md_path, csv_path = save_report(weekly(settings, store), settings.reports_dir)
    assert md_path.endswith("2026/Trend_Scouting_2026-11-30.md") and csv_path.endswith(
        "2026/Fundliste_Trend_Scouting_2026-11-30.csv")
    old = settings.reports_dir / "Trend_Scouting_2025-12-05.md"
    old.write_text("x")
    (settings.reports_dir / "Fundliste_Trend_Scouting_2025-12-05.csv").write_text("y")
    assert [p.name for p in list_reports(settings.reports_dir)] == ["Trend_Scouting_2026-11-30.md",
                                                                    "Trend_Scouting_2025-12-05.md"]
    moved = organize_reports(settings.reports_dir)
    assert {p.relative_to(settings.reports_dir).as_posix() for p in moved} == {
        "2025/Trend_Scouting_2025-12-05.md", "2025/Fundliste_Trend_Scouting_2025-12-05.csv"}
    assert not old.exists()


def test_search_reports_returns_matching_lines(tmp_path):
    folder = tmp_path / "2026"
    folder.mkdir()
    (folder / "Trend_Scouting_2026-11-20.md").write_text(
        "# R\n- **[3]** [Tokenisation pilot](https://x.example/a) · Finextra\nother\nTOKENISATION again [4] [7].\n")
    (folder / "Quellenscanning_2026-11-30.md").write_text("Tokenisation in scanning\n")
    [hit] = search_reports(tmp_path, "scouting", "tokenisation")
    assert hit.count == 2 and hit.snippets[0] == "Tokenisation pilot · Finextra"
    assert search_reports(tmp_path, "scouting", "t") == []                   # too short


def test_scouting_without_signals_lists_only_developments(data):
    settings, store = data

    class W(Writer):
        def generate(self, prompt, schema):
            syn = super().generate(prompt, schema)
            if schema is ScoutingSynthesis:
                syn.topics = [t for t in syn.topics if t.relation == "existing"]
            return syn
    rep = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=W(), now=NOW)
    part = rep.markdown.split("## 2. Trends und Entwicklungen")[1].split("## 3.")[0]
    assert "### Mögliche Trendsignale – zur Diskussion im Team (0)" in part
    assert "_Im Zeitraum kein völlig neues Trendsignal, das als neuer Trendkandidat gelten könnte._" in part
    assert "### Entwicklungen in bestehenden Radartrends (1)" in part
    assert "🌱 neues Signal" not in part                                    # no legend without signals
    assert rep.counts["signals"] == 0 and rep.counts["deepen"] == 0
    assert ("## 1. Executive Summary\n\n**Diese Woche:** keine neuen Trendsignale; Schwerpunkt ist die "
            "Weiterentwicklung bestehender Trends (1 Entwicklung in bestehenden Radartrends).") in rep.markdown


def test_delete_report_removes_report_and_finding_list_only(tmp_path):
    from trendscan.report import delete_report
    folder = tmp_path / "reports" / "2026"
    folder.mkdir(parents=True)
    md = folder / "Quellenscanning_2026-11-30.md"
    csv = folder / "Fundliste_Quellenscanning_2026-11-30.csv"
    other = folder / "Trend_Scouting_2026-11-27.md"
    for f in (md, csv, other):
        f.write_text("x", encoding="utf-8")
    assert delete_report(md, tmp_path / "reports") == [md.resolve(), csv.resolve()]
    assert not md.exists() and not csv.exists() and other.exists()
    outside = tmp_path / "Quellenscanning_2026-11-30.md"
    outside.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        delete_report(outside, tmp_path / "reports")        # never outside the reports folder
    with pytest.raises(ValueError):
        delete_report(folder / "notes.md", tmp_path / "reports")


def test_old_findings_are_pruned_but_watched_links_and_recent_findings_stay(env):
    from trendscan.__main__ import prune_old_findings
    settings, store = env
    old = add(store, 1, "2024-01-10T00:00:00+00:00", f("existing"))
    new = add(store, 2, "2026-11-20T00:00:00+00:00", f("existing"))
    store.add_watch_links("neurips", ["https://papers.nips.cc/paper_files/paper/2023"])
    old_run, new_run = store.start_run("scheduled"), store.start_run("scheduled")
    with store._conn() as c:
        c.execute("UPDATE items SET first_seen='2024-01-10T00:00:00+00:00' WHERE item_id=?", (old.item_id,))
        c.execute("UPDATE scan_runs SET started_at='2024-01-10T09:00:00+00:00' WHERE run_id=?", (old_run,))
    preview = store.prune("2024-11-21T00:00:00+00:00", dry_run=True)
    assert (preview["items"], preview["radar"], preview["scan_runs"]) == (1, 1, 1)
    assert store.item_by_url(old.url)                                    # dry run deletes nothing
    assert prune_old_findings(replace(settings, keep_findings_days=0), store) == {}   # 0 = keep forever
    counts = prune_old_findings(replace(settings, keep_findings_days=730), store)
    assert (counts["items"], counts["radar"], counts["scan_runs"]) == (1, 1, 1)
    assert not store.item_by_url(old.url) and store.item_by_url(new.url)
    assert [r["item_id"] for r in store.radar_inbox()] == [new.item_id]
    assert store.watch_seen("neurips") == {"https://papers.nips.cc/paper_files/paper/2023"}   # baseline kept
    assert [r["run_id"] for r in store.recent_runs(10)] == [new_run]


def test_old_source_scanning_reports_are_still_found(env, tmp_path):
    from trendscan.report import list_reports, search_reports, delete_report
    folder = tmp_path / "2026"
    folder.mkdir()
    (folder / "Source_Scanning_2026-10-31.md").write_text("# Source Scanning\nTokenisierung", encoding="utf-8")
    (folder / "Quellenscanning_2026-11-30.md").write_text("# Quellenscanning\nTokenisierung", encoding="utf-8")
    assert [p.name for p in list_reports(tmp_path)] == ["Quellenscanning_2026-11-30.md", "Source_Scanning_2026-10-31.md"]
    assert len(search_reports(tmp_path, "scanning", "tokenisierung")) == 2
    assert search_reports(tmp_path, "scouting", "tokenisierung") == []
    delete_report(folder / "Source_Scanning_2026-10-31.md", tmp_path)
    assert [p.name for p in list_reports(tmp_path)] == ["Quellenscanning_2026-11-30.md"]


def test_trend_ids_are_recognised_in_any_usual_form():
    from trendscan.report import resolve_trend_ids
    trends = [{"id": "AIA", "name": "KI-Agenten"}, {"id": "PQC", "name": "Post Quantum Kryptographie"}]
    assert resolve_trend_ids(["aia", "Post Quantum Kryptographie", "AIA KI-Agenten", "ZZ", "Quantum"], trends) \
        == ["AIA", "PQC"]


def test_a_report_never_starts_before_the_first_collection(data):
    import sqlite3
    settings, store = data
    with sqlite3.connect(settings.db_path) as c:              # the first collection was on 6 November
        c.execute("UPDATE scan_runs SET started_at = '2026-11-06T08:00:00+00:00', "
                  "finished_at = '2026-11-06T08:10:00+00:00'")
    rep = weekly(settings, store)
    assert "_Zeitraum 06.11.2026 – 30.11.2026 (TrendScan sammelt seit 06.11.2026) · " in rep.markdown
    assert "Radar \\[2026\\]" not in rep.markdown          # published 5 November: only the feed's backlog
    assert rep.start == date(2026, 11, 6) and rep.filename == "Trend_Scouting_2026-11-30"   # email shows the real period
    early = weekly(settings, store, end=date(2026, 11, 5))
    assert "sammelt seit" not in early.markdown             # a period entirely before: left as it is


class Overloaded(Writer):
    """Gemini overloaded (HTTP 503) for the first `bad` report syntheses, then fine."""

    def __init__(self, bad, error="Gemini service error (HTTP 503), usually a temporary overload."):
        super().__init__()
        self.bad, self.error, self.syntheses = bad, error, 0

    def generate(self, prompt, schema):
        if schema is ScoutingSynthesis:
            self.syntheses += 1
            if self.syntheses <= self.bad:
                raise GeminiUnavailable(self.error, transient=True)
        return super().generate(prompt, schema)


def scheduled_report(data, writer, trigger="scheduled"):
    settings, store = data
    waits = []
    rep, paths, sent = run_function(settings, store, "scouting", trigger, analyzer=writer, sleep=waits.append,
                                    collect="never", now=NOW, start=date(2026, 11, 1), end=date(2026, 11, 30))
    return rep, waits, sent


def test_a_scheduled_report_waits_for_an_overloaded_gemini_before_it_is_sent(data):
    rep, waits, sent = scheduled_report(data, Overloaded(bad=1))
    assert waits == [30 * 60]                                  # one retry after 30 minutes was enough
    assert rep.retries == 1 and not rep.gemini_temporary and rep.synthesis_problem == ""
    assert "Nicht verfügbar" not in rep.markdown.split("## 2.")[0] and sent


def test_after_two_retries_the_report_is_sent_anyway(data):
    rep, waits, sent = scheduled_report(data, Overloaded(bad=5))
    assert waits == [30 * 60, 60 * 60] and rep.retries == 2          # 30, then 60 minutes, then send
    assert rep.gemini_temporary and "overload" in rep.synthesis_problem and sent


def test_a_manual_report_or_an_exhausted_quota_never_waits(data):
    _, waits, _ = scheduled_report(data, Overloaded(bad=1), trigger="manual")
    assert waits == []                                         # the app must not hang for 90 minutes
    quota = Overloaded(bad=5, error="Free-tier quota or rate limit reached (HTTP 429). Try again later.")
    rep, waits, _ = scheduled_report(data, quota)
    assert waits == [] and not rep.gemini_temporary            # waiting does not help against a quota


def test_an_older_publication_newly_listed_on_a_watched_page_shows_its_own_date():
    """The period counts the day of discovery; readers see the publication date and when it was found."""
    from trendscan.report import finding_date, shown_date, source_line
    r = {"channel": "watch", "published": "2026-05-12", "first_seen": "2026-11-28T06:00:00+00:00",
         "publisher": "Bank of England", "source_name": "BoE", "found_via": ""}
    assert finding_date(r)[:10] == "2026-11-28" and shown_date(r) == "2026-05-12"
    assert source_line(r) == "Bank of England, 12.05.2026 · neu entdeckt am 28.11.2026"
    same = dict(r, channel="source", published="2026-11-28T09:00")
    assert source_line(same) == "Bank of England, 28.11.2026"                       # no note when it is fresh


def test_the_pdf_has_no_hint_to_click_open():
    from trendscan import pdf
    page = "<head></head><p><em>Zum Aufklappen auf eine Veröffentlichung klicken. Bezug zum Trend: 🌱 neu.</em></p>"
    assert pdf.for_print(page).endswith("<p><em>Bezug zum Trend: 🌱 neu.</em></p>")
