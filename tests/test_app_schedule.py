"""Changing the three scheduled jobs from the app (headless Streamlit test; launchd is replaced by a fake).

Run:  .venv/bin/python -m pytest tests/test_app_schedule.py -v
"""

from __future__ import annotations

from datetime import time
from pathlib import Path

import plistlib
import pytest
from streamlit.testing.v1 import AppTest

from trendscan import schedule


@pytest.fixture
def fake_launchd(tmp_path, monkeypatch):
    monkeypatch.setenv("TRENDSCAN_DB_PATH", str(tmp_path / "app.db"))
    state = {"collect": {"time": "15:00", "weekdays_only": False, "weekday": None, "day": None, "loaded": True,
                         "path": "x"}, "scouting": None, "scanning": None, "calls": []}

    def install(hour, minute, weekdays_only=False, job="collect", weekday=None, day=None):
        state["calls"].append((job, hour, minute, weekday, day))
        state[job] = {"time": f"{hour:02d}:{minute:02d}", "weekdays_only": weekdays_only, "weekday": weekday,
                      "day": day, "loaded": True, "path": "x"}

    def remove(job="collect"):
        state["calls"].append(("remove", job))
        state[job] = None
        return True
    monkeypatch.setattr(schedule, "supported", lambda: True)
    monkeypatch.setattr(schedule, "status", lambda job="collect": state[job])
    monkeypatch.setattr(schedule, "install", install)
    monkeypatch.setattr(schedule, "remove", remove)
    return state


def app() -> AppTest:
    return AppTest.from_file(str(Path(__file__).parent.parent / "app.py"), default_timeout=60).run()


def text(at):
    return " ".join(m.value for m in at.sidebar.markdown)


def test_status_is_clear_and_a_switch_turns_jobs_on(fake_launchd):
    at = app()
    assert not at.exception
    assert "**Daily collection** — ✅ On · daily at 15:00" in text(at)
    assert "**Weekly report** — ⭕ Off" in text(at) and "Quellenscanning" not in text(at)   # one report since 30.11.
    next(t for t in at.sidebar.toggle if t.key == "on_scouting").set_value(True).run()
    assert fake_launchd["calls"] == [("scouting", 12, 0, 5, None)]
    assert "**Weekly report** — ✅ On · every Friday at 12:00" in text(at)
    assert any("Weekly report is on" in m.value for m in at.sidebar.success)


def test_weekday_day_and_time_can_be_changed(fake_launchd):
    at = app()
    next(t for t in at.sidebar.toggle if t.key == "on_scouting").set_value(True).run()
    next(s for s in at.sidebar.selectbox if s.key == "weekday_scouting").set_value(3).run()   # Wednesday
    next(t for t in at.sidebar.time_input if t.key == "time_scouting").set_value(time(9, 30)).run()
    assert any("Save changes" in m.value for m in at.sidebar.caption)
    next(b for b in at.sidebar.button if b.key == "save_scouting").click().run()
    assert fake_launchd["calls"][-1] == ("scouting", 9, 30, 3, None)
    assert "every Wednesday at 09:30" in text(at)

    next(c for c in at.sidebar.checkbox if c.key == "weekdays_collect").check().run()
    next(b for b in at.sidebar.button if b.key == "save_collect").click().run()
    assert fake_launchd["calls"][-1][0] == "collect"


def test_switch_turns_a_job_off(fake_launchd):
    at = app()
    next(t for t in at.sidebar.toggle if t.key == "on_collect").set_value(False).run()
    assert fake_launchd["calls"] == [("remove", "collect")]
    assert "**Daily collection** — ⭕ Off" in text(at)


def test_plists_run_the_right_command_with_the_project_python():
    for job, d in schedule.DEFAULTS.items():
        data = plistlib.loads(schedule.build_plist(d["hour"], d["minute"], job=job, weekday=d.get("weekday"),
                                                   day=d.get("day")))
        args = data["ProgramArguments"][len(schedule.CAFFEINATE):]
        assert args[0] == schedule.project_python() and args[0].endswith(".venv/bin/python")
        assert args[3:] == schedule.JOBS[job]["args"] and data["Label"] == schedule.JOBS[job]["label"]
    assert plistlib.loads(schedule.build_plist(12, 0, job="scouting", weekday=5))["StartCalendarInterval"] == \
        {"Weekday": 5, "Hour": 12, "Minute": 0}




def test_next_run_daily_weekly_monthly():
    from datetime import datetime, timezone
    now = datetime(2026, 11, 22, 10, 0, tzinfo=timezone.utc)          # Sunday 10:00
    daily = {"time": "09:00", "weekdays_only": False, "weekday": None, "day": None}
    assert schedule.next_run(daily, now) == datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
    assert schedule.next_run({**daily, "time": "11:30"}, now) == datetime(2026, 11, 22, 11, 30, tzinfo=timezone.utc)
    friday = {"time": "12:00", "weekdays_only": False, "weekday": 5, "day": None}
    assert schedule.next_run(friday, now) == datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    sunday = {**friday, "weekday": 0}
    assert schedule.next_run(sunday, now) == datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
    monthly = {"time": "12:00", "weekdays_only": False, "weekday": None, "day": 1}
    assert schedule.next_run(monthly, now) == datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    weekdays = {**daily, "weekdays_only": True}
    saturday = datetime(2026, 11, 21, 10, 0, tzinfo=timezone.utc)
    assert schedule.next_run(weekdays, saturday) == datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
    assert schedule.next_run(None, now) is None


def test_the_retired_monthly_schedule_is_removed(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(schedule, "supported", lambda: True)
    monkeypatch.setattr(schedule, "_launchctl", lambda *a: calls.append(a))
    monkeypatch.setattr(schedule.Path, "home", lambda: tmp_path)
    agents = tmp_path / "Library" / "LaunchAgents"
    agents.mkdir(parents=True)
    (agents / "local.trendscan.scanning.plist").write_bytes(b"x")
    (agents / "local.trendscan.scouting.plist").write_bytes(b"x")
    assert schedule.remove_retired() == ["scanning"] and calls[0][0] == "bootout"
    assert not (agents / "local.trendscan.scanning.plist").exists()
    assert (agents / "local.trendscan.scouting.plist").exists()           # the weekly report stays
    assert schedule.remove_retired() == [] and "scanning" not in schedule.JOBS
