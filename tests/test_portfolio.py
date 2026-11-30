"""Source portfolio: reference list format, cadence, manual sources, quiet sources, Vertiefung
sources, team additions, Hugging Face Daily Papers, Hacker News in both functions. Offline.

Run:  .venv/bin/python -m pytest tests/test_portfolio.py -v
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml

from trendscan import discovery
from trendscan.config import cadence_of, parse_source_list
from trendscan.radar import RadarReport
from trendscan.report import build_report, select, source_entries

from test_radar import env, item  # noqa: F401  (env is a fixture)
from test_radar import FakeResp
from test_report import NOW, Writer, f

pytestmark = pytest.mark.radar

PORTFOLIO = """# Quellenportfolio

| Nr. | Quelle | Nutzen und Einordnung | Zugang | Veröffentlichung | Priorität |
|---|---|---|---|---|---|
| 1 | [Daily News](https://news.example/) – inkl. Security | Nachrichten. | Kostenlos. | Mehrmals täglich. | Kern |
| 2 | [Annual Radar](https://radar.example/) | Radar. | Kostenlos. | Jährlich. | Kern |
| 3 | [Science Journal](https://journal.example/) | Papers. | Kostenlos. | Monatliche Ausgaben; fortlaufend. | Vertiefung |
| 4 | [Closed Site](https://closed.example/) | Gesperrt. | Kostenlos. | Unregelmäßig. | Vertiefung |
| 5 | [Blog](https://blog.example/) | Blog. | Kostenlos. | Laufend, ohne festen Kalender. | Kern |
"""


def test_cadence_from_free_text():
    assert cadence_of("Mehrmals täglich.") == "daily"
    assert cadence_of("Online laufend, typischerweise täglich; Magazin monatlich.") == "daily"
    assert cadence_of("Hauptbericht jährlich; ergänzende Inhalte laufend.") == "yearly"
    assert cadence_of("Halbjährlich.") == "semiannual" and cadence_of("Vierteljährlich; First Look.") == "quarterly"
    assert cadence_of("Laufend, ohne festen Kalender.") == "irregular"
    assert cadence_of("") == "irregular"


def test_portfolio_table_is_parsed():
    e = parse_source_list(PORTFOLIO)
    assert [x["list_no"] for x in e] == ["1", "2", "3", "4", "5"]
    assert e[0]["name"] == "Daily News – inkl. Security" and e[0]["url"] == "https://news.example/"
    assert (e[1]["cadence"], e[2]["priority"]) == ("yearly", "Vertiefung")


@pytest.fixture
def portfolio(env, tmp_path):
    settings, store = env
    (tmp_path / "Quellenportfolio.md").write_text(PORTFOLIO, encoding="utf-8")
    (tmp_path / "sources.yaml").write_text(yaml.safe_dump({"sources": [
        {"id": "news", "list_no": "1", "mode": "scanning", "name": "Daily News", "type": "rss", "url": "https://news.example/rss"},
        {"id": "radar", "list_no": "2", "mode": "scanning", "name": "Annual Radar", "type": "watch",
         "url": "https://radar.example/", "link_pattern": "x"},
        {"id": "journal", "list_no": "3", "mode": "scanning", "name": "Science Journal", "type": "rss", "url": "https://journal.example/rss"},
        {"id": "closed", "list_no": "4", "mode": "scanning", "name": "Closed Site", "type": "manual",
         "url": "https://closed.example/", "reason": "HTTP 403"},
        {"id": "blog", "list_no": "5", "mode": "scanning", "name": "Blog", "type": "rss", "url": "https://blog.example/rss"},
        {"id": "extra", "list_no": "26", "mode": "scanning", "name": "Team Addition", "type": "rss",
         "url": "https://extra.example/rss", "cadence": "Jährlich.", "priority": "Kern"},
        {"id": "hackernews", "list_no": "6", "mode": "both", "name": "Hacker News (Top)", "type": "hackernews",
         "url": "https://news.ycombinator.com/"},
    ]}))
    settings = replace(settings, source_list_file=tmp_path / "Quellenportfolio.md")
    day = "2026-11-10T09:00:00+00:00"
    from test_report import add
    add(store, 1, day, f("existing"), source_id="news", title="News one")
    add(store, 2, day, f("existing"), source_id="journal", title="Single paper")
    add(store, 3, day, f("existing", is_update=True), source_id="journal", title="Issue 11, 2026")
    add(store, 4, day, f("subtrend"), source_id="hackernews", channel="web", title="HN story")
    run = store.start_run("scheduled")
    log = [{"source": s, "source_id": i, "mode": "scanning", "status": "ok", "found": 3, "new": 1, "detail": "",
            "channel": "Quellenliste", "url": ""} for s, i in (("Daily News", "news"), ("Annual Radar", "radar"),
                                                               ("Science Journal", "journal"), ("Blog", "blog"),
                                                               ("Team Addition", "extra"))]
    log.append({"source": "Closed Site", "source_id": "closed", "mode": "scanning", "status": "manual", "found": 0,
                "new": 0, "detail": "HTTP 403", "channel": "Quellenliste", "url": ""})
    store.finish_run(run, "ok", asdict(RadarReport(source_log=log)))
    with store._conn() as c:
        c.execute("UPDATE scan_runs SET started_at='2026-11-10T12:00:00+00:00' WHERE run_id=?", (run,))
    return settings, store


def test_additions_join_the_reference_entries(portfolio):
    settings, store = portfolio
    entries = source_entries(settings)
    assert [e["list_no"] for e in entries] == ["1", "2", "3", "4", "5", "6", "26"]
    assert entries[-1]["addition"] and entries[-1]["cadence"] == "yearly"


def test_weekly_report_lists_publications_with_cadence_priority_and_manual_sources(portfolio):
    settings, store = portfolio
    writer = Writer()
    md = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=writer, now=NOW).markdown
    main = md.split("Technischer Anhang")[0]
    # every relevant publication is listed, single papers of Vertiefung sources too
    part = main.split("## 3. Neue Veröffentlichungen aus dem Quellenportfolio")[1].split("## 4.")[0]
    assert "Issue 11, 2026" in part and "Single paper" in part
    assert "Single paper" in writer.prompts[0] and "Issue 11, 2026" in writer.prompts[0]
    # quiet sources are no longer listed in the main part
    assert "Keine neuen relevanten Inhalte" not in main and "Keine neue Ausgabe im Zeitraum" not in main
    # manual source: reminder with link in the coverage section of the appendix
    appendix = md.split("Technischer Anhang")[1]
    assert "- **Bitte manuell prüfen** (Website sperrt automatische Zugriffe): [Closed Site](https://closed.example/)." in appendix
    assert "| 26 ¹ | Team Addition | Kern | jährlich |" in appendix and "¹ Ergänzung auf Wunsch des Teams" in appendix
    assert "| 4 | Closed Site | Vertiefung | unregelmäßig | – | 0 (0) | 0 | 0 | ✋ manuell prüfen: HTTP 403 |" in appendix


def test_a_source_quiet_far_beyond_its_cadence_is_flagged(portfolio):
    settings, store = portfolio
    with store._conn() as c:     # the daily news source last delivered something 40 days ago
        c.execute("UPDATE items SET first_seen='2026-10-20T00:00:00+00:00' WHERE source_id='news'")
    md = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=Writer(), now=NOW).markdown
    assert "- **Auffällig lange nichts Neues** (Quelle evtl. inaktiv): 1 Daily News" in md
    assert "seit 41 Tagen nichts Neues (Takt: laufend/täglich)" in md.split("Technischer Anhang")[1]


def test_hacker_news_is_in_the_weekly_report_once_as_news(portfolio):
    settings, store = portfolio
    sel = select(store, settings, "scouting", date(2026, 11, 1), date(2026, 11, 30))
    [hn] = [r for r in sel.rows if r["title"] == "HN story"]          # mode "both": once, not a publication
    assert not sel.is_publication(hn)
    assert sel.is_publication(next(r for r in sel.rows if r["title"] == "Single paper"))


def test_hugging_face_daily_papers_most_upvoted(monkeypatch):
    monkeypatch.setattr(discovery, "_pace", lambda url: None)
    data = [{"title": f"Paper {n}", "summary": "s", "publishedAt": "2026-11-19T00:00:00Z",
             "paper": {"id": f"2611.0000{n}", "upvotes": str(n * 10)}} for n in range(1, 5)]
    items = discovery.hf_daily_papers({"id": "hf", "name": "HF", "max_items": 2}, get=lambda *a, **k: FakeResp(data=data))
    assert [i.title for i in items] == ["Paper 4", "Paper 3"]
    assert items[0].url == "https://huggingface.co/papers/2611.00004" and items[0].found_via.endswith("40 Upvotes")


def test_links_resolve_against_the_page_base_address():
    html = ('<base href="https://www.bsi.bund.de/"><a href="DE/Service-Navi/Publikationen/Lagebericht/'
            'lagebericht_node.html;jsessionid=AB12">Die Lage der IT-Sicherheit in Deutschland</a>')
    links = discovery.page_links("https://www.bsi.bund.de/DE/Themen/x/lageberichte_node.html", html,
                                 r"Publikationen/Lagebericht/")
    assert links == [("https://www.bsi.bund.de/DE/Service-Navi/Publikationen/Lagebericht/lagebericht_node.html",
                      "Die Lage der IT-Sicherheit in Deutschland")]


def test_generic_link_text_gets_a_title_from_the_address():
    it = discovery.watch_item({"id": "tw", "name": "Thoughtworks Radar"},
                              "https://x.example/radar/2026/11/tr_technology_radar_vol_35_en.pdf", "English", {})
    assert it.title == "Thoughtworks Radar: Technology Radar Vol 35"


def test_new_edition_sources_are_never_dropped():
    from trendscan import radar
    from trendscan.radar import postprocess
    from test_radar import finding
    radar.EDITION_SOURCES.clear()
    radar.EDITION_SOURCES.add("neurips")
    try:
        volume = item(1, channel="watch", source_id="neurips", title="Advances in Neural Information Processing Systems 38")
        d = postprocess(finding(1, "none", []), {"QC"}, volume)
        assert d["relation"] == "related" and d["is_update"] is True and d["trend_ids"] == []
        assert "NEW EDITION of a recurring publication" in radar.build_batch_prompt([volume], [])
    finally:
        radar.EDITION_SOURCES.clear()
    from trendscan.radar import relation_text
    assert relation_text("related", [], {}) == "Bezug zu mehreren Themen (keine einzelne Trend-ID)"


def test_news_streams_are_trends_and_the_coverage_names_them(portfolio):
    settings, store = portfolio
    data = yaml.safe_load(settings.sources_file.read_text())
    for s in data["sources"]:
        if s["id"] in ("news", "blog"):
            s["mode"] = "scouting"                     # 5 Blog: news only; 1 Daily News: news + reports
    data["sources"].append({"id": "news-reports", "list_no": "1", "mode": "scanning", "name": "Daily News – Reports",
                            "type": "watch", "url": "https://news.example/reports", "link_pattern": "x"})
    settings.sources_file.write_text(yaml.safe_dump(data))
    sel = select(store, settings, "scouting", date(2026, 11, 1), date(2026, 11, 30))
    assert not sel.is_publication(next(r for r in sel.rows if r["title"] == "News one"))
    md = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=Writer(), now=NOW).markdown
    main, appendix = md.split("Technischer Anhang")
    assert "News one" not in main.split("## 3. Neue Veröffentlichungen aus dem Quellenportfolio")[1].split("## 4.")[0]
    assert "| 5 | Blog | Kern | unregelmäßig | – | 0 (0) | 0 | 0 | ↪ Nachrichtenstrom, ausgewertet in Abschnitt 2 |" in appendix


def test_findings_of_switched_off_sources_leave_reports_and_come_back():
    from trendscan.radar import belongs_to
    sources = {"old": {"id": "old", "mode": "scanning", "enabled": False}, "new": {"id": "new", "mode": "scanning"}}
    row = {"source_id": "old", "channel": "source"}
    assert not belongs_to(row, "scanning", sources) and not belongs_to(row, "scouting", sources)
    assert belongs_to({"source_id": "new", "channel": "source"}, "scanning", sources)
    sources["old"]["enabled"] = True
    assert belongs_to(row, "scanning", sources)
    assert belongs_to({"source_id": "web-bing", "channel": "web"}, "scouting", sources)   # web search: no config entry


TEAM_LIST = """# Quellenübersicht

## 1. Sektorübergreifende Quellen

| Quelle | Inhalt und Nutzen | Veröffentlichungsrhythmus | Zugang |
|---|---|---|---|
| Daily News | Nachrichten | Mehrmals täglich | Freemium |
| Annual Radar | Radar | Jährlich; ergänzende Inhalte laufend | Kostenlos |

## 2. Data & AI

| Quelle | Inhalt und Nutzen | Veröffentlichungsrhythmus | Zugang |
|---|---|---|---|
| Weekly Letter – Jane Doe | Newsletter | Wöchentlich | Kostenlos |

---

*Stand: 21.11.2026 · 3 kuratierte Quellen.*
"""


def test_the_team_list_without_numbers_is_numbered_in_list_order(tmp_path):
    from trendscan.config import load_source_list, number_sources
    path = tmp_path / "Quellenportfolio.md"
    path.write_text(TEAM_LIST, encoding="utf-8")
    title, entries = load_source_list(path)
    assert title == "Quellenportfolio (21.11.2026)"
    assert [(e["list_no"], e["name"], e["cadence"]) for e in entries] == [
        ("1", "Daily News", "daily"), ("2", "Annual Radar", "yearly"), ("3", "Weekly Letter – Jane Doe", "daily")]
    sources = [{"id": "w", "list_entry": "weekly letter - jane doe"}, {"id": "old", "list_entry": "Gone"},
               {"id": "addition", "list_no": "26"}]
    assert [s["list_no"] for s in number_sources(sources, entries)] == ["3", "", "26"]   # by name, not position


def test_every_source_of_the_team_list_is_connected_and_nothing_else():
    """reference/Quellenportfolio.md is the team's list; config/sources.yaml connects each row by its name.
    A renamed or new row without an entry (or an entry for a row that is gone) fails here."""
    from pathlib import Path
    from trendscan.config import load_source_list, number_sources
    root = Path(__file__).resolve().parents[1]
    _, entries = load_source_list(root / "reference" / "Quellenportfolio.md")
    sources = [s for s in yaml.safe_load((root / "config" / "sources.yaml").read_text())["sources"]
               if s.get("enabled", True)]
    numbered = number_sources(sources, entries)
    assert len(entries) == 22                     # only the scanning sources since 30.11.2026
    unknown = [s["id"] for s in numbered if s.get("list_entry") and not s.get("list_no")]
    assert not unknown, f"list_entry ohne Zeile in der Quellenliste: {unknown}"
    missing = [e["name"] for e in entries if not any(s.get("list_no") == e["list_no"] for s in numbered)]
    assert not missing, f"Quellen der Liste ohne technische Anbindung: {missing}"
    modes = lambda name: {s.get("mode", "scanning") for s in numbered
                          if s.get("list_entry") and s.get("list_no") == next(e["list_no"] for e in entries if e["name"] == name)}
    assert modes("Finextra") == {"scouting", "scanning"} and modes("EZB – Working Papers") == {"scanning"}
    # the news sources are no longer in the list, but still read, and their sites stay quality sites
    news = {s["id"]: s for s in sources if s.get("mode") == "scouting" and not s.get("list_entry")}
    assert {"mit-tr", "ieee-spectrum"} <= set(news)
    quality = yaml.safe_load((root / "config" / "sources.yaml").read_text())["web_search"]["quality_domains"]
    assert {"technologyreview.com", "news.ycombinator.com", "huggingface.co", "importai.substack.com",
            "deeplearning.ai", "cloudblog.withgoogle.com"} <= set(quality)
