"""Reports of the two functions (Source_Scanning_*, Trend_Scouting_*), following the team's prompt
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
from trendscan.report import (CoverageCheck, MissedTopic, ScanningSynthesis, ScoutingSynthesis, build_report,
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
        rec = {"priority": 1, "topic": "Agentic Payments", "action": "Deep Dive", "reason": "Siehe [1] [99].",
               "refs": [1, 99]}
        if schema is ScanningSynthesis:
            return ScanningSynthesis(overview="Wichtigster Fund ist X [1][99].", recommendations=[rec],
                                     signals=[{"name": "Quantum Sensing", "explanation": "Neu [2].",
                                               "relation": "Teiltrend", "trend_ids": ["QC", "ZZ"], "refs": [2]}],
                                     gaps=["Volltexte nicht geprüft."])
        if schema is ScoutingSynthesis:
            return ScoutingSynthesis(
                executive_summary="Kurz: Agentic Payments [1].", recommendations=[rec],
                developments=[{"title": "Agenten zahlen", "facts": "Pilot [1].", "assessment": "Wichtig.",
                               "maturity": "Pilot", "refs": [1]}],
                candidates=[{"name": "Agentic Payments", "explanation": "KI-Agenten zahlen.", "what_is_new": "Neu [1].",
                             "relation": "Neuer Trend", "trend_ids": [], "reasoning": "Eigenständig.",
                             "maturity": "Pilot", "evidence": "Pilot [1].", "hypothesis": "Könnte wachsen.",
                             "relevance_financial_markets": "hoch", "relevance_central_banks": "mittel",
                             "recommendation": "Trendradar-Prüfung", "refs": [1]}],
                buzzwords=[{"term": "AgentPay", "explanation": "Marketingbegriff.", "hype": True, "refs": [1]}],
                gaps=["Asien schwach abgedeckt."], open_questions=["Regulierung?"])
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
    add(store, 6, "2026-11-07T10:00:00+00:00", f("new_trend", ()), source_id="web", channel="web",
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


def scanning(settings, store, analyzer=None):
    return build_report(settings, store, "scanning", date(2026, 11, 1), date(2026, 11, 30),
                        analyzer=analyzer or Writer(), now=NOW)


def test_default_periods():
    assert default_period("scanning", date(2026, 12, 1)) == (date(2026, 11, 1), date(2026, 11, 30))
    assert default_period("scanning", date(2026, 1, 1)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert default_period("scouting", date(2026, 11, 20)) == (date(2026, 11, 14), date(2026, 11, 20))


def test_scanning_report_follows_the_template(data):
    settings, store = data
    rep = scanning(settings, store)
    md = rep.markdown
    assert rep.filename == "Source_Scanning_2026-11-30"
    heads = [l for l in md.splitlines() if l.startswith("## ")]
    assert heads == ["## 1. Kurzüberblick", "## 2. Neue Veröffentlichungen", "## 3. Neue Trendsignale",
                     "## 4. Empfehlungen", "## 5. Scanabdeckung", "## 6. Recherchelücken"]
    assert "DRAFT" not in md and "APPROVED" not in md
    assert "Web candidate" not in md and "Outside the period" not in md and "Noise" not in md   # other function / period / irrelevant
    assert "Wichtigster Fund ist X [1]." in md and "[99]" not in md                           # invalid citation removed
    assert "Radar \\[2026\\] \\*new\\*" in md and "🔁 neue Version / Aktualisierung" in md
    assert "Was ist neu (laut Quelle)" in md and "Warum interessant (Einschätzung)" in md and "⚠️ Herstellerangabe" in md
    assert "Mögliche Relevanz: Finanzmärkte gering · Zentralbanken hoch" in md
    assert "Link: https://example.org/1" in md and "05.11.2026" in md
    assert "**Quantum Sensing** (Teiltrend · QC Quantencomputing): Neu [2]." in md      # ZZ is not a radar trend
    assert "1. **Agentic Payments** – Deep Dive: Siehe [1]." in md and "[1]. [1]" not in md
    assert "### 04 · Stanford HAI – AI Index" in md                      # every source list entry has a section
    assert md.count("_Keine neuen relevanten Inhalte im Zeitraum._") >= 10
    assert "| 04 | Stanford HAI – AI Index | Watched page (Seite) | 1 (0) | 0 | 0 | ❌ nicht erreichbar: error: Timeout |" in md
    assert "| 01 | BIS Innovation Hub | – | 0 (0) | 0 | 0 | ⚪ nicht technisch angebunden |" in md
    assert "| 10 | heise online | Feed (Feed) | 1 (1) | 4 | 2 | ✅ geprüft |" in md
    assert "Volltexte nicht geprüft." in md and "1 Funde konnten noch nicht eingeordnet werden" in md
    assert rep.counts["relevant"] == 2 and rep.counts["waiting"] == 1 and rep.counts["updates"] == 1


def test_no_relevant_content_is_stated_explicitly(data):
    settings, store = data
    rep = build_report(settings, store, "scanning", date(2026, 9, 1), date(2026, 9, 30), analyzer=Writer(), now=NOW)
    assert "**Im Zeitraum wurden in den geprüften Quellen keine neuen relevanten Inhalte gefunden.**" in rep.markdown


def test_report_without_gemini_still_lists_every_finding(data):
    settings, store = data
    rep = scanning(settings, store, Writer(fail=GeminiUnavailable("Quota reached (HTTP 429)")))
    assert rep.synthesis_problem.startswith("Quota") and "Nicht verfügbar" in rep.markdown
    assert "Radar \\[2026\\]" in rep.markdown and "Finding 2" in rep.markdown


def test_scouting_report_follows_the_template(data):
    settings, store = data
    rep = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=Writer(),
                       now=NOW, self_check=[("Selbstprüfung: DLT", "tokenised gold")])
    md = rep.markdown
    assert rep.filename == "Trend_Scouting_2026-11-30"
    heads = [l for l in md.splitlines() if l.startswith("## ")]
    assert heads == ["## 1. Executive Summary", "## 2. Wichtigste Technologieentwicklungen",
                     "## 3. Neue Trendkandidaten und Teiltrends", "## 4. Neue Buzzwords und Technologien",
                     "## 5. Empfehlungen", "## 6. Quellenverzeichnis", "## 7. Recherchelücken und offene Fragen",
                     "## Anhang: Suchprotokoll"]
    assert "Finding 2" not in md and "Web candidate" in md                 # scouting findings only
    assert "1. Web candidate. Example, 07.11.2026. https://good.example/w" in md
    assert "- **Verhältnis zum Trendradar:** Neuer Trend · kein direkter Radarbezug – Eigenständig." in md
    assert "- **Relevanz:** Finanzmärkte hoch · Zentralbanken mittel" in md and "- **Hypothese:** Könnte wachsen." in md
    assert "| AgentPay | Marketingbegriff. | ⚠️ ja | [1] |" in md
    assert "Offene Frage: Regulierung?" in md and "„tokenised gold“" in md


def test_finding_list_has_every_finding_of_the_function(data):
    settings, store = data
    rows = list(csv.reader(io.StringIO(scanning(settings, store).csv), delimiter=";"))
    assert rows[0][:4] == ["Nr.", "Beziehung", "Trends", "Bezeichnung"]
    titles = {r[5]: r for r in rows[1:]}
    assert set(titles) == {"Radar [2026] *new*", "Finding 2", "Noise", "Still waiting"}
    assert titles["Noise"][1] == "nicht relevant" and titles["Still waiting"][-1] == "noch nicht eingeordnet"
    assert titles["Finding 2"][0] == "1" and titles["Radar [2026] *new*"][0] == "2"   # same source: newest first


def test_clean_refs_drops_unknown_numbers():
    assert clean_refs("A [1, 7] b [9].", {1, 2}) == "A [1] b."
    assert clean_refs({"refs": [1, 9], "x": ["see [2][9]"]}, {1, 2}) == {"refs": [1], "x": ["see [2]"]}


def test_saving_replaces_and_email_attaches_report_and_list(data):
    settings, store = data
    rep = scanning(settings, store)
    md_path, csv_path = save_report(rep, settings.reports_dir)
    save_report(replace(rep, markdown="second"), settings.reports_dir)
    assert open(md_path, encoding="utf-8").read() == "second"            # one final version per Stichtag
    assert open(csv_path, "rb").read().startswith(b"\xef\xbb\xbf")
    location = email_report(settings, rep, when=NOW)
    msg = email.message_from_bytes(open(location.replace(".html", ".eml"), "rb").read(), policy=policy.default)
    assert msg["Subject"].startswith("TrendScan: Source Scanning 30.11.2026 – 2 relevante Funde")
    names = [a.get_filename() for a in msg.iter_attachments()]
    assert names == ["Source_Scanning_2026-11-30.md", "Fundliste_Source_Scanning_2026-11-30.csv"]
    assert "Wichtigster Fund ist X" in msg.get_body(("plain",)).get_content()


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
    assert len(runs) == 2 and all(r["report"]["modes"] == ["scouting"] for r in runs)
    assert md_path.endswith(f"Trend_Scouting_{date.today().isoformat()}.md") and sent.endswith(".html")
    assert "„tokenised gold“" in rep.markdown


def test_cli_report_command_writes_files(data, monkeypatch, capsys):
    settings, store = data
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr("trendscan.report.GeminiAnalyzer", lambda *a, **k: Writer())
    assert cli.main(["report", "--mode", "scanning", "--from", "2026-11-01", "--to", "2026-11-30"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "2 relevant of 4 findings" in out and "Source_Scanning_2026-11-30.md" in out
    assert cli.main(["scanning", "--from", "2026-12-01", "--to", "2026-11-01"]) == cli.EXIT_ERROR


def test_watched_publication_counts_by_the_day_it_was_found():
    r = {"channel": "watch", "published": "2025-04-01T00:00:00+00:00", "first_seen": "2026-11-18T10:00:00+00:00"}
    assert in_period(r, date(2026, 11, 1), date(2026, 11, 30))
    assert not in_period(r | {"channel": "source"}, date(2026, 11, 1), date(2026, 11, 30))
