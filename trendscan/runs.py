"""Run a scan safely from anywhere (UI button, command line, scheduler).

Two guarantees on top of `scan.run_scan`:

1. Only one scan at a time. Two scans in parallel would write the same database and double
   the Gemini request rate (→ HTTP 429). A lock file next to the database enforces this. The
   operating system releases the lock when the process ends, even after a crash, so it can
   never get stuck.
2. Every scan is recorded in the `scan_runs` table, so results of a scheduled scan are visible
   in the inbox later, and a scan that crashed or was stopped shows up as such.
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from dataclasses import asdict, fields, replace
from pathlib import Path
from typing import Callable

from .analysis import GeminiAnalyzer
from .config import Settings
from .radar import RadarReport, run_radar_scan
from .scan import ScanReport, run_scan
from .storage import Store

log = logging.getLogger("trendscan")
TRIGGERS = ("manual", "scheduled")
# A scheduled report whose Gemini parts failed because Gemini was briefly overloaded is written again
# after these pauses before it is saved and sent (user decision 2026-11-25). Manual reports never wait.
REPORT_RETRY_MINUTES = (30, 60)


class ScanBusy(Exception):
    """Another scan holds the lock."""


def lock_path(settings: Settings) -> Path:
    return settings.db_path.with_suffix(".lock")


@contextmanager
def scan_lock(path: Path):
    """Exclusive, non-blocking lock on `path`. Raises ScanBusy if another scan holds it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+")
    try:
        try:
            _lock(fh)
        except OSError:
            raise ScanBusy("Another scan is already running.") from None
        try:
            yield
        finally:
            _unlock(fh)
    finally:
        fh.close()


if os.name == "nt":   # Windows
    import msvcrt

    def _lock(fh):
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock(fh):
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
else:                 # macOS, Linux
    import fcntl

    def _lock(fh):
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fh):
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def settings_for(trigger: str, settings: Settings) -> Settings:
    """Scheduled scans run unattended: give slow PDF servers more time. Gemini caps stay the same."""
    if trigger == "scheduled":
        return replace(settings,
                       pdf_timeout_seconds=settings.scheduled_pdf_timeout_seconds,
                       max_doc_seconds_per_scan=settings.scheduled_doc_seconds_per_scan)
    return settings


def run_and_record(settings: Settings, store: Store, trigger: str,
                   analyzer: GeminiAnalyzer | None = None,
                   progress: Callable[[str], None] = lambda msg: None,
                   sleep: Callable[[float], None] = time.sleep, **radar_options) -> ScanReport | RadarReport:
    """Take the lock, run one scan, and record it. Raises ScanBusy if a scan is already running.
    settings.pipeline decides which scan: "radar" (trend scouting) or "evidence" (the earlier one)."""
    if trigger not in TRIGGERS:
        raise ValueError(f"trigger must be one of {TRIGGERS}")
    with scan_lock(lock_path(settings)):
        run_id = store.start_run(trigger)
        try:
            if settings.pipeline == "radar":     # radar_options: modes, extra_queries, queries_only
                report = run_radar_scan(settings, store, analyzer=analyzer, progress=progress, sleep=sleep,
                                        **radar_options)
            else:
                report = run_scan(settings_for(trigger, settings), store, analyzer=analyzer,
                                  progress=progress, sleep=sleep)
        except Exception as exc:
            store.finish_run(run_id, "error", None, f"{type(exc).__name__}: {exc}"[:300])
            raise
        except BaseException:          # Ctrl+C, process stopped
            store.finish_run(run_id, "interrupted", None)
            raise
        store.finish_run(run_id, "ok", asdict(report))
        return report


def report_from_dict(data: dict) -> ScanReport | RadarReport:
    """Rebuild a stored report; ignores fields that a later version of TrendScan no longer has."""
    cls = RadarReport if "source_log" in data else ScanReport
    known = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in known})


def run_function(settings: Settings, store: Store, mode: str, trigger: str, start=None, end=None,
                 analyzer: GeminiAnalyzer | None = None, progress: Callable[[str], None] = lambda msg: None,
                 sleep: Callable[[float], None] = time.sleep, send: bool = True, now=None, collect: str = "auto"):
    """One run of a function: collect if needed, (scouting) self-check with extra searches, write the
    report, save it and (send=True) email it. Returns (report, (md_path, csv_path), email_location or None).
    collect: "auto" (only if the period ends today and the last collection is older than 6 hours),
    "always" or "never". Raises ScanBusy if another scan is running."""
    from .report import (SCANNING_MERGED, build_report, coverage_check, email_report, needs_collection, period_problem,
                         report_modes, report_period, save_report, select, wants_self_check)
    if mode != "scouting":
        raise ValueError(SCANNING_MERGED)
    default_start, default_end = report_period(settings, store, mode, now.date() if now else None)
    start, end = start or default_start, end or default_end
    if problem := period_problem(store, start, end):
        raise ValueError(problem)
    needed, why = needs_collection(store, mode, end, now)
    if collect == "always" or (collect == "auto" and needed):
        progress(f"Sammeln für {mode} ({why}) …")
        run_and_record(settings, store, trigger, analyzer=analyzer, progress=progress, sleep=sleep,
                       modes=report_modes(mode))
        collected = f"neu gesammelt ({why})"
    else:
        progress(f"Keine neue Sammlung nötig ({why}).")
        collected = f"keine neue Sammlung nötig ({why})"
    synth = analyzer or GeminiAnalyzer(settings.gemini_api_key, settings.gemini_model, sleep=sleep, timeout_s=300)
    extra: list[tuple[str, str]] = []
    if wants_self_check(mode, end, now.date() if now else None):
        progress("Selbstprüfung: übersehene internationale Entwicklungen …")
        extra = coverage_check(synth, select(store, settings, mode, start, end))
        if extra:
            run_and_record(settings, store, trigger, analyzer=analyzer, progress=progress, sleep=sleep,
                           modes=("scouting",), extra_queries=extra, queries_only=True)
    progress("Bericht schreiben …")
    report = build_report(settings, store, mode, start, end, analyzer=synth, now=now, self_check=extra)
    waits = REPORT_RETRY_MINUTES if trigger == "scheduled" else ()
    for n, minutes in enumerate(waits, 1):
        if not report.gemini_temporary:
            break
        progress(f"Gemini ist vorübergehend überlastet – neuer Versuch in {minutes} Minuten …")
        log.warning("Report %s: Gemini overloaded, retry %d in %d min", mode, n, minutes)
        sleep(minutes * 60)
        report = build_report(settings, store, mode, start, end, analyzer=synth, now=now, self_check=extra)
        report.retries = n
    report.collected = collected
    paths = save_report(report, settings.reports_dir)
    location = email_report(settings, report) if send else None
    return report, paths, location
