"""The app (app.py) for the two functions: switch, tabs, cards, email link, reports tab. Headless test.

Run:  .venv/bin/python -m pytest tests/test_app_radar.py -v
"""

from __future__ import annotations

from datetime import date, timedelta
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


def test_scanning_shows_report_area_and_three_finding_tabs(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["📚 New publications (2)", "🌱 Trend signals (1)", "🗂 All (3)"]
    assert any("No Quellenscanning report yet" in i.value for i in at.info)   # no report: explains the schedule
    assert not any("Web sub four" in t for t in titles(at))                 # belongs to Trend Scouting
    assert not [b for b in at.sidebar.button if b.label == "Collect now"]     # the schedules collect


def test_switch_to_scouting(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    assert tab(at, "🌱").label == "🌱 Trend candidates (1)"
    assert any("Web sub four" in t for t in titles(at))
    assert any("Distributed Ledger Technology (DLT) — 1" == e.label for e in at.expander)


def test_relevance_filter(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    next(m for m in at.multiselect if m.label == "Relevance hoch/mittel").select("Zentralbanken").run()
    assert tab(at, "🗂").label == "🗂 All (1)"


def test_email_link_shows_one_finding(app_env):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["item"] = "feed:2"
    at.run()
    assert len(titles(at)) == 1 and "Update two" in titles(at)[0]


def test_latest_report_is_shown_and_older_ones_can_be_picked(app_env):
    settings, store = app_env
    settings.reports_dir.mkdir(parents=True)
    for day, body in (("2026-10-31", "# Oktober-Bericht"), ("2026-11-30", "# November-Bericht")):
        (settings.reports_dir / f"Source_Scanning_{day}.md").write_text(body, encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=60).run()
    pick = next(s for s in at.selectbox if s.key == "pick_scanning")
    assert pick.value == "Source_Scanning_2026-11-30.md"                    # latest first
    assert any(m.value == "# November-Bericht" for m in at.markdown)
    pick.set_value("Source_Scanning_2026-10-31.md").run()
    assert any(m.value == "# Oktober-Bericht" for m in at.markdown)


def test_special_period_report_can_be_created(app_env, monkeypatch):
    settings, store = app_env
    monkeypatch.setattr("trendscan.report.GeminiAnalyzer", lambda *a, **k: Writer())
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not next(c for c in at.checkbox if c.key == "send_scanning").value     # exception: no email by default
    next(b for b in at.button if b.key == "create_scanning").click().run()
    assert not at.exception
    saved = list(settings.reports_dir.glob("Source_Scanning_*.md"))
    assert len(saved) == 1
    assert next(s for s in at.selectbox if s.key == "pick_scanning").value == saved[0].name   # shown right away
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
