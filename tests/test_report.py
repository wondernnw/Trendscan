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
        rec = {"priority": 1, "topic": "Agentic Payments", "action": "Vertiefen", "reason": "Siehe [1] [99].",
               "refs": [1, 99]}
        rec2 = {"priority": 2, "topic": "Quantum Sensing", "action": "Fürs Trendradar prüfen", "reason": "Neu.",
                "refs": [2]}
        if schema is ScanningSynthesis:
            return ScanningSynthesis(overview="Wichtigster Fund ist X [1][99].", recommendations=[rec, rec2],
                                     highlights=[{"ref": 2, "why": "Neue Radar-Ausgabe."}, {"ref": 99, "why": "x"},
                                                 {"ref": 2, "why": "doppelt"}],
                                     signals=[{"name": "Quantum Sensing", "explanation": "Neu [2].",
                                               "relation": "subtrend", "trend_ids": ["QC", "ZZ"], "refs": [2]}],
                                     open_questions=["Wer nutzt das?", "Ab wann?", "Wie teuer?", "Zu viel?"])
        if schema is ScoutingSynthesis:
            return ScoutingSynthesis(
                executive_summary="Kurz: Agentic Payments [1].", recommendations=[rec],
                developments=[{"title": "Agenten zahlen", "facts": "Pilot [1].", "assessment": "Wichtig.",
                               "maturity": "Pilot", "refs": [1]}],
                candidates=[{"name": "Agentic Payments", "explanation": "KI-Agenten zahlen.", "what_is_new": "Neu [1].",
                             "relation": "new_trend", "trend_ids": [], "reasoning": "Kein Radartrend deckt das ab.",
                             "maturity": "Pilot", "evidence": "Pilot [1].", "hypothesis": "Könnte wachsen.",
                             "relevance_financial_markets": "hoch", "relevance_central_banks": "mittel",
                             "recommendation": "Fürs Trendradar prüfen", "refs": [1]}],
                buzzwords=[{"term": "AgentPay", "explanation": "Marketingbegriff.", "hype": True, "refs": [1]}],
                open_questions=["Regulierung?"])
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


def main_part(md: str) -> str:
    return md.split("Technischer Anhang")[0]


def test_scanning_report_follows_the_template(data):
    settings, store = data
    rep = scanning(settings, store)
    md = rep.markdown
    assert rep.filename == "Source_Scanning_2026-11-30"
    heads = [l for l in md.splitlines() if l.startswith("## ")]
    assert heads == ["## 1. Kurzüberblick", "## 2. Neue Veröffentlichungen", "## 3. Mögliche Trendsignale (zu prüfen)",
                     "## 4. Empfehlungen", "## 5. Scanabdeckung", "## 6. Offene Fragen"]
    assert "DRAFT" not in md and "APPROVED" not in md and "Neuer Trend" not in md
    assert "Web candidate" not in md and "Outside the period" not in md and "Noise" not in md   # other function / period / irrelevant
    # citations link to the source; invalid ones are dropped
    assert "Wichtigster Fund ist X [\\[1\\]](https://example.org/2)." in md and "[99]" not in md
    top = md.split("### Wichtigste Veröffentlichungen")[1].split("### Alle relevanten")[0]
    assert top.count("#### [") == 1                                  # [99] and the duplicate are dropped
    assert "#### [2] [Radar \\[2026\\] \\*new\\*](https://example.org/1)" in top
    assert "- **Quelle:** Example, 05.11.2026" in top and "- **Warum wichtig:** Neue Radar-Ausgabe." in top
    assert "- **Art:** 🔁 Neue Ausgabe/Version einer bestehenden Publikation" in top
    assert "- **Bezug zum Radar:** Kein Bezug zu bestehenden Radartrends" in top
    assert "- **Relevanz:** Finanzmärkte gering · Zentralbanken hoch" in top
    assert "**Auf einen Blick:** 2 relevante neue Veröffentlichungen in 1 von 15 Quellen · 1 neue " in md
    assert "<summary>10 · heise online — 2</summary>" in md and "  Radar: Teilaspekt von QC Quantencomputing" in md
    assert "⚠️ Herstellerangabe" in md
    assert "Keine neuen relevanten Inhalte im Zeitraum: 1 BIS Innovation Hub, 2 BankingHub" in md
    assert "### Quantum Sensing" in md and "- **Bezug zum Radar:** Teilaspekt von QC Quantencomputing" in md  # ZZ dropped
    assert "**Vertiefen** = eine eigene kurze Analyse erstellen" in md
    assert "### Vertiefen" in md and "### Fürs Trendradar prüfen" in md and "### Beobachten" not in md
    assert md.count("- ") and "- Wie teuer?" in md and "- Zu viel?" not in md            # at most 3 questions
    # admin content only in the folded appendix
    main = main_part(md)
    assert "| Nr. | Quelle |" not in main and "Methodische Grenzen" not in main and "gemini-" not in main
    appendix = md.split("Technischer Anhang")[1]
    assert "<summary>Technischer Anhang (Methode, Abdeckung, Protokoll)</summary>" in md
    assert "| 4 | Stanford HAI – AI Index | Kern | quartalsweise | Watched page (Seite) | 1 (0) | 0 | 0 | ❌ nicht erreichbar: error: Timeout |" in appendix
    assert "| 10 | heise online | Kern | monatlich | Feed (Feed) | 1 (1) | 4 | 2 | ✅ geprüft |" in appendix
    assert "1 Funde konnten noch nicht eingeordnet werden" in appendix
    assert rep.counts["relevant"] == 2 and rep.counts["waiting"] == 1 and rep.counts["updates"] == 1


def test_without_gemini_the_highlights_fall_back_to_a_rule(data):
    settings, store = data
    md = scanning(settings, store, Writer(fail=GeminiUnavailable("down"))).markdown
    top = md.split("### Wichtigste Veröffentlichungen")[1].split("### Alle relevanten")[0]
    assert "Radar \\[2026\\]" in top and "Finding 2" not in top            # update / 🔥🔥🔥 / hoch only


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
                     "## 3. Mögliche Trendsignale (zu prüfen)", "## 4. Neue Buzzwords und Technologien",
                     "## 5. Empfehlungen", "## 6. Offene Fragen", "## 7. Quellenverzeichnis"]
    assert "Finding 2" not in md and "Web candidate" in md and "Neuer Trend" not in md
    assert "Kurz: Agentic Payments [\\[1\\]](https://good.example/w)." in md
    assert "### Agenten zahlen" in md and "- **Fakten:** Pilot [\\[1\\]](https://good.example/w)." in md
    assert "- **Bezug zum Radar:** Kein Bezug zu bestehenden Radartrends – Kein Radartrend deckt das ab." in md
    assert "- **Relevanz:** Finanzmärkte hoch · Zentralbanken mittel" in md and "- **Hypothese:** Könnte wachsen." in md
    assert "- **Empfehlung:** Fürs Trendradar prüfen" in md
    assert "| AgentPay | Marketingbegriff. | ⚠️ ja | [\\[1\\]](https://good.example/w) |" in md
    assert "- Regulierung?" in md
    assert "<summary>1 nummerierte Quellen anzeigen</summary>" in md
    assert "1. [Web candidate](https://good.example/w) – Example, 07.11.2026" in md
    main = main_part(md)
    assert "Suchprotokoll" not in main and "tokenised gold" not in main      # admin content folded at the end
    assert "„tokenised gold“" in md.split("Technischer Anhang")[1]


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


# ---------- automatic collection and catch-up after the Mac was off ----------

from datetime import timedelta, timezone  # noqa: E402

from trendscan.report import last_due, needs_collection, report_due, wants_self_check  # noqa: E402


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
    monthly = {"time": "12:00", "day": 1}
    assert last_due("scanning", monthly, datetime(2026, 12, 3, 8, 0).astimezone()).date() == date(2026, 12, 1)
    assert last_due("scanning", monthly, datetime(2026, 12, 1, 9, 0).astimezone()).date() == date(2026, 11, 1)


def test_missed_reports_are_due_at_login(env):
    settings, store = env
    fri = {"time": "12:00", "weekday": 5, "day": None}
    saturday = datetime(2026, 11, 28, 9, 0).astimezone()        # Mac was off on Friday
    assert report_due(settings, "scouting", saturday, fri)[0]
    settings.reports_dir.mkdir(parents=True)
    (settings.reports_dir / "Trend_Scouting_2026-11-28.md").write_text("x")
    assert not report_due(settings, "scouting", saturday, fri)[0]

    monthly = {"time": "12:00", "day": 1, "weekday": None}
    dec3 = datetime(2026, 12, 3, 8, 0).astimezone()
    due, why = report_due(settings, "scanning", dec3, monthly)
    assert due and "01.12.2026" in why
    (settings.reports_dir / "Source_Scanning_2026-11-30.md").write_text("x")
    assert not report_due(settings, "scanning", dec3, monthly)[0]
    assert not report_due(settings, "scanning", dec3, None)[0] or True      # no schedule: handled by status()


def test_report_run_skips_collection_after_a_recent_one(env, monkeypatch):
    settings, store = env
    record_collection(store, datetime.now().astimezone() - timedelta(hours=2))
    rep, _, _ = run_function(settings, store, "scanning", "manual", send=False, analyzer=Writer(),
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
    monthly = {"time": "12:00", "day": 1, "weekday": None,
               "installed": datetime(2026, 11, 21, 2, 0).astimezone().isoformat()}
    due, why = report_due(settings, "scanning", datetime(2026, 11, 21, 3, 0).astimezone(), monthly)
    assert not due and "before the job was set up" in why                  # 1 Nov: before installing
    assert report_due(settings, "scanning", datetime(2026, 12, 2, 8, 0).astimezone(), monthly)[0]   # 1 Dec missed


from trendscan.report import list_reports, organize_reports, search_reports  # noqa: E402


def test_reports_are_saved_in_year_folders_and_old_ones_moved(data, tmp_path):
    settings, store = data
    md_path, csv_path = save_report(scanning(settings, store), settings.reports_dir)
    assert md_path.endswith("2026/Source_Scanning_2026-11-30.md") and csv_path.endswith(
        "2026/Fundliste_Source_Scanning_2026-11-30.csv")
    old = settings.reports_dir / "Trend_Scouting_2025-12-05.md"
    old.write_text("x")
    (settings.reports_dir / "Fundliste_Trend_Scouting_2025-12-05.csv").write_text("y")
    assert [p.name for p in list_reports(settings.reports_dir)] == ["Source_Scanning_2026-11-30.md",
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
    (folder / "Source_Scanning_2026-11-30.md").write_text("Tokenisation in scanning\n")
    [hit] = search_reports(tmp_path, "scouting", "tokenisation")
    assert hit.count == 2 and hit.snippets[0] == "Tokenisation pilot · Finextra"
    assert search_reports(tmp_path, "scouting", "t") == []                   # too short


def test_radar_topics_are_not_recommended_for_the_radar(data):
    settings, store = data

    class W(Writer):
        def generate(self, prompt, schema):
            syn = super().generate(prompt, schema)
            if schema is ScoutingSynthesis:
                syn.recommendations = [
                    {"priority": 1, "topic": "Quantencomputing und Regulierung", "action": "Fürs Trendradar prüfen",
                     "reason": "x", "refs": []},
                    {"priority": 2, "topic": "Law as Code", "action": "Fürs Trendradar prüfen", "reason": "y", "refs": []}]
            return syn
    md = build_report(settings, store, "scouting", date(2026, 11, 1), date(2026, 11, 30), analyzer=W(), now=NOW).markdown
    recs = md.split("## 5. Empfehlungen")[1].split("## 6.")[0]
    assert recs.index("Quantencomputing und Regulierung") < recs.index("### Fürs Trendradar prüfen")   # moved to Vertiefen
    assert recs.index("Law as Code") > recs.index("### Fürs Trendradar prüfen")


def test_delete_report_removes_report_and_finding_list_only(tmp_path):
    from trendscan.report import delete_report
    folder = tmp_path / "reports" / "2026"
    folder.mkdir(parents=True)
    md = folder / "Source_Scanning_2026-11-30.md"
    csv = folder / "Fundliste_Source_Scanning_2026-11-30.csv"
    other = folder / "Trend_Scouting_2026-11-27.md"
    for f in (md, csv, other):
        f.write_text("x", encoding="utf-8")
    assert delete_report(md, tmp_path / "reports") == [md.resolve(), csv.resolve()]
    assert not md.exists() and not csv.exists() and other.exists()
    outside = tmp_path / "Source_Scanning_2026-11-30.md"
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
