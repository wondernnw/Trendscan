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


def test_scanning_tabs(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert [t.label for t in at.tabs] == ["📚 New publications (2)", "🔁 New versions & updates (1)",
                                         "🌱 Trend signals (1)", "🗂 All findings (3)", "🧾 Scan coverage",
                                         "📂 Saved reports (0)"]
    assert not any("Web sub four" in t for t in titles(at))                 # belongs to Trend Scouting


def test_switch_to_scouting(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.sidebar.radio[0].set_value("scouting").run()
    assert tab(at, "🌱").label == "🌱 Trend candidates & subtrends (1)"
    assert any("Web sub four" in t for t in titles(at))
    assert any("Distributed Ledger Technology (DLT) — 1" == e.label for e in at.expander)


def test_relevance_filter(app_env):
    at = AppTest.from_file(APP, default_timeout=60).run()
    next(m for m in at.multiselect if m.label == "Relevance hoch/mittel").select("Zentralbanken").run()
    assert tab(at, "🗂").label == "🗂 All findings (1)"


def test_email_link_shows_one_finding(app_env):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["item"] = "feed:2"
    at.run()
    assert len(titles(at)) == 1 and "Update two" in titles(at)[0]


def test_reports_tab_creates_and_lists_a_report(app_env, monkeypatch):
    settings, store = app_env
    monkeypatch.setattr("trendscan.report.GeminiAnalyzer", lambda *a, **k: Writer())
    at = AppTest.from_file(APP, default_timeout=60).run()
    next(c for c in at.checkbox if c.key == "collect_scanning").uncheck()
    next(c for c in at.checkbox if c.key == "send_scanning").uncheck()
    next(b for b in at.button if b.key == "create_scanning").click().run()
    assert not at.exception
    saved = list(settings.reports_dir.glob("Source_Scanning_*.md"))
    assert len(saved) == 1
    assert any(e.label == saved[0].name for e in at.expander)              # listed under Saved reports
    assert any(t.label == "📂 Saved reports (1)" for t in at.tabs)
    at.run()
    assert any(c.key == "replace_scanning" for c in at.checkbox)            # asks before replacing
    assert next(b for b in at.button if b.key == "create_scanning").disabled
