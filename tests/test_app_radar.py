"""The app (app.py) for the two functions: switch, tabs, cards, email link, reports tab. Headless test.

Run:  .venv/bin/python -m pytest tests/test_app_radar.py -v
"""

from __future__ import annotations

from datetime import date, timedelta
from datetime import time as dt_time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from test_radar import env  # noqa: F401  (fixture)
from test_report import Writer, add, f

pytestmark = pytest.mark.radar
APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture
def app_env(env, monkeypatch):
    settings, store = env
    for key, value in (("TRENDSCAN_DB_PATH", settings.db_path), ("TRENDSCAN_TRENDS_FILE", settings.trends_file)):
        monkeypatch.setenv(key, str(value))
    import trendscan.config as config
    real = config.load_settings
    monkeypatch.setattr(config, "load_settings", lambda: settings)
    day = (date.today() - timedelta(days=1)).isoformat() + "T09:00:00+00:00"
    add(store, 1, day, f("new_trend", (), novelty=3), title="Candidate one")
    add(store, 2, day, f("existing", relevance_central_banks="hoch", is_update=True), title="Update two")
    add(store, 3, day, f("none"), title="Noise three")
    add(store, 4, day, f("subtrend", areas=["dlt"]), source_id="web", channel="web", title="Web sub four",
        url="https://good.example/4")
    yield settings, store
    monkeypatch.setattr(config, "load_settings", real)


def titles(at):
    return [m.value for m in at.markdown if m.value.startswith("#### ")]


def tab(at, prefix):
    return next(t for t in at.tabs if t.label.startswith(prefix))


def tab_text(t) -> str:
    return " ".join(m.value for m in t.markdown) + " " + " ".join(c.value for c in t.caption)


def test_scanning_shows_report_area_and_evidence_tabs(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["🗞 Recent findings (2)", "🗂 All (3)", "📚 By source",
                                          "🔗 By radar trend (0)"]
    assert next(s for s in at.selectbox if s.label == "Period").value == "Last 7 days"   # default view
    assert any("No Quellenscanning report yet" in i.value for i in at.info)   # no report: explains the schedule
    assert not any("Web sub four" in t for t in titles(at))                 # belongs to Trend Scouting
    assert not [b for b in at.sidebar.button if b.label == "Collect now"]     # the schedules collect
    assert not [m for m in at.multiselect if m.label == "Relevance hoch/mittel"]   # filtered on ratings: gone


def test_a_product_announcement_card_shows_evidence_first_then_the_classification(app_env):
    settings, store = app_env
    day = (date.today() - timedelta(days=1)).isoformat() + "T09:00:00+00:00"
    add(store, 5, day, f("related", ("QC",), novelty=2, label="Cyberangriff auf CodeAgent", areas=["cybersecurity"],
                         what_is_new="Laut Hersteller fügt CodeAgent 2.0 einen Freigabeschritt hinzu.",
                         why_relevant="Könnte wichtig sein.", relevance_central_banks="mittel"),
        source_id="web", channel="web", title="Acme releases CodeAgent 2.0 with approval step",
        url="https://news.example/codeagent")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    assert not at.exception
    assert not any("trend signal" in t.label.lower() for t in at.tabs)      # no automated trend-signal view
    for t in (tab(at, "🗞 Recent findings"), tab(at, "🗂")):             # the same card in every tab
        md_ = [m.value for m in t.markdown]
        i = md_.index("#### [Acme releases CodeAgent 2.0 with approval step](https://news.example/codeagent)")
        evidence, head, rows = md_[i + 1], md_[i + 2], md_[i + 3]
        assert evidence.startswith(f"- **Quelle:** Example, {date.today() - timedelta(days=1):%d.%m.%Y}")
        assert "- **Worum es geht:** Laut Hersteller fügt CodeAgent 2.0" in evidence
        assert head == "**🤖 Gemini's classification**"
        labels = [line.split(":**")[0].removeprefix("- **") for line in rows.splitlines()]
        assert labels == ["Sektoren", "Bezug zum Trend", "Neuheitsgrad", "Warum interessant", "Umsetzungsstand",
                          "Quellentyp", "Branchen-Relevanz"]                 # Sektoren first
        assert "- **Sektoren:** Cybersecurity" in rows
        assert "- **Bezug zum Trend:** Quantencomputing (QC)" in rows          # name (ID), no "Bezug zu"
        assert "- **Neuheitsgrad:** 🔥🔥 bemerkenswert (2 von 3)" in rows      # explained, not just 🔥🔥
        assert "- **Branchen-Relevanz:** 🏦 Finanzmärkte gering · Zentralbanken mittel" in rows
        assert "Cyberangriff auf CodeAgent" not in " ".join(md_)            # Gemini's short label is gone


def test_evidence_across_sources_needs_two_publishers(app_env):
    from dataclasses import replace
    from test_radar import item
    settings, store = app_env
    day = (date.today() - timedelta(days=1)).isoformat() + "T09:00:00+00:00"
    other = replace(item(6, title="Second outlet on QC"), publisher="Other Outlet", published=day)
    store.upsert_item(other)
    store.save_radar(other.item_id, "k", "m", result=f("existing", ("QC",)))
    at = AppTest.from_file(APP, default_timeout=60).run()
    links = tab(at, "🔗")
    assert links.label == "🔗 By radar trend (1)"
    box = next(e for e in at.expander if "findings from 2 publishers" in e.label)
    assert "QC" in box.label
    cards = [m.value for m in box.markdown if m.value.startswith("#### ")]     # the same cards as everywhere
    assert "#### [Second outlet on QC](https://example.org/6)" in cards and any("Update two" in c for c in cards)
    assert "- **Worum es geht:**" in tab_text(box) and "**🤖 Gemini's classification**" in tab_text(box)


def test_switch_to_scouting(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    assert [t.label for t in at.tabs] == ["🗞 Recent findings (1)", "🗂 All (1)",
                                          "🔗 By radar trend (0)"]
    assert any("Web sub four" in t for t in titles(at))


def test_email_link_shows_one_finding(app_env):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["item"] = "feed:2"
    at.run()
    assert len(titles(at)) == 1 and "Update two" in titles(at)[0]


def test_latest_report_is_shown_and_older_ones_can_be_picked(app_env):
    settings, store = app_env
    settings.reports_dir.mkdir(parents=True)
    for day, body in (("2026-10-31", "# Oktober-Bericht"), ("2026-11-30", "# November-Bericht")):
        (settings.reports_dir / f"Quellenscanning_{day}.md").write_text(body, encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=60).run()
    pick = next(s for s in at.selectbox if s.key == "pick_scanning")
    assert pick.value.endswith("Quellenscanning_2026-11-30.md")             # latest first
    assert any(m.value == "# November-Bericht" for m in at.markdown)
    labels = lambda: [b.proto.label for b in at.get("download_button")]
    assert "⬇️ Report 30.11.2026 (.md)" in labels()
    pick.set_value(str(settings.reports_dir / "Quellenscanning_2026-10-31.md")).run()
    assert any(m.value == "# Oktober-Bericht" for m in at.markdown)
    assert "⬇️ Report 31.10.2026 (.md)" in labels()                       # buttons follow the selection


def test_special_period_report_can_be_created(app_env, monkeypatch):
    settings, store = app_env
    monkeypatch.setattr("trendscan.report.GeminiAnalyzer", lambda *a, **k: Writer())
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not next(c for c in at.checkbox if c.key == "send_scanning").value     # exception: no email by default
    next(b for b in at.button if b.key == "create_scanning").click().run()
    assert not at.exception
    saved = list(settings.reports_dir.rglob("Quellenscanning_*.md"))
    assert len(saved) == 1 and saved[0].parent.name == str(date.today().year)     # in the year folder
    assert next(s for s in at.selectbox if s.key == "pick_scanning").value == str(saved[0])   # shown right away
    assert any(c.key == "replace_scanning" for c in at.checkbox)            # asks before replacing
    assert next(b for b in at.button if b.key == "create_scanning").disabled


def test_folded_report_sections_become_expanders(app_env):
    settings, store = app_env
    settings.reports_dir.mkdir(parents=True)
    (settings.reports_dir / "Trend_Scouting_2026-11-20.md").write_text(
        "# Bericht\n\n## 6. Quellenverzeichnis\n\n<details>\n<summary>2 nummerierte Quellen</summary>\n\n"
        "1. Erste Quelle\n2. Zweite Quelle\n\n</details>\n\n## 7. Lücken\n", encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    exp = next(e for e in at.expander if e.label == "2 nummerierte Quellen")
    assert any("Erste Quelle" in m.value for m in exp.markdown)
    assert not any("<details>" in m.value for m in at.markdown)


def test_no_report_and_schedule_off_says_so(app_env, monkeypatch):
    from trendscan import schedule
    monkeypatch.setattr(schedule, "supported", lambda: True)
    monkeypatch.setattr(schedule, "status", lambda job="collect": None)
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert any("automatic report is switched off" in w.value for w in at.warning)
    assert not any("created and emailed automatically" in i.value for i in at.info)


def write_reports(settings, *days_and_texts):
    for day, body in days_and_texts:
        folder = settings.reports_dir / day[:4]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"Trend_Scouting_{day}.md").write_text(body, encoding="utf-8")


def test_year_then_report(app_env):
    settings, store = app_env
    write_reports(settings, ("2026-11-20", "# A"), ("2026-11-27", "# B"), ("2027-01-08", "# C"))
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    year = next(s for s in at.selectbox if s.key == "year_scouting")
    assert year.options == ["2027", "2026"] and year.value == 2027
    assert any(m.value == "# C" for m in at.markdown)
    year.set_value(2026).run()
    pick = next(s for s in at.selectbox if s.key == "pick_scanning" or s.key == "pick_scouting")
    assert pick.value.endswith("Trend_Scouting_2026-11-27.md") and len(pick.options) == 2
    assert any(m.value == "# B" for m in at.markdown)


def test_search_finds_reports_and_opens_one(app_env):
    settings, store = app_env
    write_reports(settings, ("2026-11-20", "# A\n\n- Tokenisation pilot at a bank [3]"),
                  ("2026-11-27", "# B\n\nNothing here"), ("2027-01-08", "# C\n\n- More **tokenisation** news"))
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    next(t for t in at.text_input if t.key == "search_scouting").set_value("tokenisation").run()
    assert any("2 report(s) mention" in c.value for c in at.caption)
    assert any("Stichtag 20.11.2026" in m.value and "Tokenisation pilot at a bank" in m.value for m in at.markdown)
    next(b for b in at.button if b.key.startswith("open_") and b.key.endswith("2026-11-20.md")).click().run()
    assert next(s for s in at.selectbox if s.key == "year_scouting").value == 2026
    assert any(m.value.startswith("# A") for m in at.markdown)


def test_admin_details_are_folded_in_the_sidebar(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    admin = next(e for e in at.sidebar.expander if e.label == "⚙️ Admin")
    assert any("Gemini model" in m.value for m in admin.markdown)


def test_admin_deletes_a_report_after_confirmation(app_env):
    settings, store = app_env
    write_reports(settings, ("2026-11-20", "# A"), ("2027-01-08", "# C"))
    csv = settings.reports_dir / "2027" / "Fundliste_Trend_Scouting_2027-01-08.csv"
    csv.write_text("x", encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    pick = next(s for s in at.sidebar.selectbox if s.key == "del_pick_scouting")
    assert pick.value.endswith("Trend_Scouting_2027-01-08.md")          # the report shown is preselected
    next(b for b in at.sidebar.button if b.key == "del_scouting").click().run()
    assert (settings.reports_dir / "2027" / "Trend_Scouting_2027-01-08.md").exists()   # nothing deleted yet
    next(b for b in at.button if b.key == "delete_no").click().run()                   # cancel
    assert (settings.reports_dir / "2027" / "Trend_Scouting_2027-01-08.md").exists()
    next(b for b in at.sidebar.button if b.key == "del_scouting").click().run()
    next(b for b in at.button if b.key == "delete_yes").click().run()
    assert not (settings.reports_dir / "2027" / "Trend_Scouting_2027-01-08.md").exists() and not csv.exists()
    assert any("Report of Stichtag 08.01.2027 deleted" in s.value for s in at.success)
    assert next(s for s in at.selectbox if s.key == "year_scouting").value == 2026     # last report of 2027 gone
    assert any(m.value == "# A" for m in at.markdown)


def set_times(settings, run_id, started, finished=None):
    import sqlite3
    with sqlite3.connect(settings.db_path) as c:
        c.execute("UPDATE scan_runs SET started_at=?, finished_at=? WHERE run_id=?",
                  (started.isoformat(), finished.isoformat() if finished else None, run_id))


def collect_report(new=0):
    return {"modes": ["scanning", "scouting"], "new": new, "classified": new, "pending": 0, "source_log": []}


def metrics(at):
    return {m.label: m.value for m in at.metric}


def captions(at):
    return " ".join(c.value for c in at.caption)


def test_status_bar_shows_todays_collection_and_next_runs(app_env, monkeypatch):
    from datetime import datetime
    from trendscan import schedule
    settings, store = app_env
    store.upsert_item(replace_item(7))                                   # one finding without classification
    run = store.start_run("scheduled")
    log = [{"source": "Bing News: OF", "mode": "scouting", "status": "error", "new": 0},
           {"source": "Feed", "mode": "scanning", "status": "error", "new": 0},
           {"source": "IMF", "mode": "scanning", "status": "manual", "new": 0}]     # manual is no error
    store.finish_run(run, "ok", {"modes": ["scanning", "scouting"], "new": 47, "classified": 49, "pending": 3,
                                 "source_log": log})
    now = datetime.now().astimezone()
    set_times(settings, run, now - timedelta(minutes=5), now + timedelta(minutes=5))  # all findings of the test
    monkeypatch.setattr(schedule, "supported", lambda: True)
    monkeypatch.setattr(schedule, "status", lambda job="collect": {"time": "09:00", "weekdays_only": False,
                                                                   "weekday": None, "day": None, "loaded": True})
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert at.metric[0].label == "Today's collection"                    # first thing on the page
    assert metrics(at)["Today's collection"] == "✅ Completed"
    assert metrics(at)["New findings (last collection)"] == "4"          # Quellenscanning only, not the 47 in total
    assert metrics(at)["Next Quellenscanning report"].startswith(("today", "tomorrow"))
    text = captions(at)
    assert "Last successful run finished: today" in text and "Next: " in text
    assert "3 of them classified by Gemini" in text
    assert "⏳ 1 waiting for Gemini" in text                              # counted now, not taken from the log
    assert "⚠️ 1 source(s) or searches not reachable" in text            # this function's errors only
    assert any(e.label == "ℹ️ How TrendScan works" for e in at.expander)
    at.sidebar.radio[0].set_value("scouting").run()
    assert metrics(at)["New findings (last collection)"] == "1"          # the web finding
    assert "⏳" not in captions(at) and "⚠️ 1 source(s)" in captions(at)


def replace_item(n):
    from test_radar import item
    return item(n, title=f"Unclassified {n}")


def test_status_bar_without_any_collection(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "⏳ Not yet run"
    assert "No successful run yet" in captions(at)


def test_a_run_with_zero_new_findings_is_completed(app_env):
    import sqlite3
    settings, store = app_env
    with sqlite3.connect(settings.db_path) as c:                         # all findings came in earlier
        c.execute("UPDATE items SET first_seen = '2026-11-01T09:00:00+00:00'")
    store.finish_run(store.start_run("scheduled"), "ok", collect_report(new=0))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "✅ Completed"
    assert metrics(at)["New findings (last collection)"] == "0"


def test_yesterdays_run_is_not_yet_run_today_but_its_time_is_shown(app_env):
    from datetime import datetime
    settings, store = app_env
    run = store.start_run("scheduled")
    store.finish_run(run, "ok", collect_report(new=5))
    yesterday = datetime.now().astimezone().replace(hour=9, minute=0, second=0, microsecond=0) - timedelta(days=1)
    set_times(settings, run, yesterday, yesterday + timedelta(minutes=10))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "⏳ Not yet run"
    assert "Last successful run finished: yesterday, 09:10" in captions(at)


def test_running_and_failed_runs(app_env):
    settings, store = app_env
    old = store.start_run("scheduled")
    store.finish_run(old, "ok", collect_report(new=5))
    yesterday = date.today() - timedelta(days=1)
    from datetime import datetime
    y = datetime.combine(yesterday, dt_time(9)).astimezone()
    set_times(settings, old, y, y + timedelta(minutes=10))
    store.start_run("scheduled")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "🔄 Running"
    assert "Last successful run finished: yesterday" in captions(at)

    running = store.recent_runs(1)[0]["run_id"]
    store.finish_run(running, "error", None, "ConnectionError: offline")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "❌ Failed"
    assert "ConnectionError: offline" in captions(at)
    assert "Last successful run finished: yesterday" in captions(at)


def test_a_run_that_never_reported_back_is_status_unavailable(app_env):
    from datetime import datetime
    settings, store = app_env
    run = store.start_run("scheduled")
    set_times(settings, run, datetime.now().astimezone() - timedelta(hours=30))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert metrics(at)["Today's collection"] == "❔ Status unavailable"
    assert "never reported back" in captions(at)


def test_all_filter_buttons_switch_groups_off_and_on_again(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    show = next(b for b in at.button_group if b.key == "all_scanning")
    assert show.formatted_values == ["🌱 Neues Signal (1)", "🌿 Teiltrend (0)", "🌳 Obertrend (0)", "🔗 Bezug (0)",
                                     "📊 Entwicklung (1)", "⚪ nicht relevant (1)", "⏳ wartet (0)"]
    everything = lambda: [m.value for m in tab(at, "🗂").markdown if m.value.startswith("#### ")]
    assert len(everything()) == 3
    show.unselect("none").run()                                          # switch off …
    assert len(everything()) == 2 and not any("Noise three" in t for t in everything())
    next(b for b in at.button_group if b.key == "all_scanning").select("none").run()     # … and on again
    assert len(everything()) == 3
    next(b for b in at.button_group if b.key == "all_scanning").set_value([]).run()
    assert any("Nothing selected" in c.value for c in tab(at, "🗂").caption)


def test_report_with_trend_news_offers_them_as_a_download(app_env):
    from trendscan.publish import NOTE
    settings, store = app_env
    settings.reports_dir.mkdir(parents=True)
    with_news = ("# Bericht\n\n## 3. Trend News der Woche\n\n" + NOTE + "\n\n### Agenten in Produktion\n\nText.\n\n"
                 "## 4. Neue Buzzwords und Begriffe\n")
    (settings.reports_dir / "Trend_Scouting_2026-11-27.md").write_text(with_news, encoding="utf-8")
    (settings.reports_dir / "Trend_Scouting_2026-11-20.md").write_text("# Ohne Trend News", encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    labels = lambda: [b.proto.label for b in at.get("download_button")]
    assert "⬇️ Trend News der Woche (.md)" in labels()
    next(s for s in at.selectbox if s.key == "pick_scouting").set_value(
        str(settings.reports_dir / "Trend_Scouting_2026-11-20.md")).run()
    assert not any("Trend News" in label for label in labels())          # only when the report has texts


def test_findings_start_with_the_first_collection_so_longer_periods_show_the_same(app_env):
    from datetime import datetime
    settings, store = app_env
    old_day = (date.today() - timedelta(days=20)).isoformat() + "T09:00:00+00:00"
    add(store, 8, old_day, f("existing"), title="Old feed entry")         # was still in a feed at the start
    run = store.start_run("scheduled")
    store.finish_run(run, "ok", collect_report(new=5))
    began = datetime.now().astimezone() - timedelta(days=10)
    set_times(settings, run, began, began + timedelta(minutes=10))
    at = AppTest.from_file(APP, default_timeout=60).run()
    period = lambda: next(s for s in at.selectbox if s.label == "Period")
    counts = {}
    for choice in ("Last 30 days", "Last 90 days", "All"):
        period().set_value(choice).run()
        counts[choice] = tab(at, "🗂").label
        assert not any("Old feed entry" in t for t in titles(at))
        assert f"(TrendScan started collecting on {began:%d.%m.%Y})" in captions(at)
    assert len(set(counts.values())) == 1 and counts["All"] == "🗂 All (3)"   # the same findings each time
    period().set_value("Last 7 days").run()
    assert "(TrendScan started collecting on" not in captions(at)         # 7 days begin after the start
