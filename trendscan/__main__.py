"""Command line for TrendScan.

    python -m trendscan scan [--scheduled]       collect for both functions now (the daily run; no email)
    python -m trendscan scouting [--from D --to D] [--no-email] [--scheduled]
                                                 the weekly report (Trend Scouting + Quellenscanning): collect,
                                                 self-check, write Trend_Scouting_<Stichtag>.md, email it
                                                 (default period: from the day after the last report up to today)
    python -m trendscan scanning                 only says that the Quellenscanning is part of the weekly report
    python -m trendscan schedule install --time 07:00 [--weekdays]
    python -m trendscan schedule status
    python -m trendscan schedule remove
    python -m trendscan history                  last scans and their results
    python -m trendscan digest [--preview]       email digest of what is new (test mode: saved to a file)
    python -m trendscan report [--from 2026-11-01] [--to 2026-11-30] [--all-a]
                                                 the weekly report from what was collected (.md) and finding list (.csv)
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from logging.handlers import RotatingFileHandler

from . import schedule
from .config import load_profiles, load_settings, load_trends  # noqa: F401  (load_trends: report command)
from .digest import DigestConfigError, run_digest
from .radar import RadarReport
from .runs import ScanBusy, run_and_record
from .storage import Store

log = logging.getLogger("trendscan")

EXIT_OK, EXIT_ERROR, EXIT_BUSY = 0, 1, 75     # 75 = "temporary failure, try again later"


class RedactSecret(logging.Filter):
    """Replace secrets with *** in every log line, in case a library echoes one in an error."""

    def __init__(self, *secrets: str | None):
        super().__init__()
        self.secrets = [s for s in secrets if s]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        hits = [s for s in self.secrets if s in message]
        for secret in hits:
            message = message.replace(secret, "***")
        if hits:
            record.msg, record.args = message, None
        return True


def setup_logging(*secrets: str | None) -> None:
    schedule.LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    file_handler = RotatingFileHandler(schedule.LOG_DIR / "scan.log", maxBytes=1_000_000,
                                       backupCount=3, encoding="utf-8")
    console = logging.StreamHandler(sys.stdout)
    for handler in (file_handler, console):
        handler.setFormatter(fmt)
        handler.addFilter(RedactSecret(*secrets))
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def cmd_scan(args) -> int:
    settings = load_settings()
    setup_logging(settings.gemini_api_key, settings.smtp_password)
    trigger = "scheduled" if args.scheduled else "manual"
    store = Store(settings.db_path)
    if args.if_older_than is not None and settings.pipeline == "radar":
        from .report import collection_age_h
        ages = [collection_age_h(store, m) for m in ("scanning", "scouting")]
        if all(a is not None and a < args.if_older_than for a in ages):
            log.info("Last collection %.1f h ago (< %g h): nothing to catch up.", max(ages), args.if_older_than)
            return EXIT_OK
    log.info("%s scan started (model %s, API key %s)", trigger.capitalize(), settings.gemini_model,
             "set" if settings.gemini_configured else "NOT set - analyses stay pending")
    try:
        r = run_and_record(settings, store, trigger, progress=log.info)
    except ScanBusy:
        log.warning("Another scan is already running. Nothing to do.")
        return EXIT_BUSY
    except Exception:
        log.exception("Scan failed")
        return EXIT_ERROR
    if isinstance(r, RadarReport):
        log.info("Scan finished: fetched=%d new=%d new_publications=%d web_dropped=%d duplicates=%d "
                 "gemini_calls=%d classified=%d reused=%d pending=%d failed=%d", r.fetched, r.new,
                 r.watch_new, r.web_dropped, r.duplicates, r.gemini_calls, r.classified, r.cache_hits,
                 r.pending, r.failed)
    else:
        log.info("Scan finished: fetched=%d new=%d pdfs_read=%d gemini_calls=%d reused=%d pending=%d "
                 "failed=%d new_versions=%d", r.fetched, r.new, r.docs_fetched, r.gemini_calls,
                 r.cache_hits, r.pending, r.failed, r.versions_added)
    for name, err in r.source_errors.items():
        log.warning("Source unavailable: %s - %s", name, err)
    if r.gemini_second_chances:
        log.info("Gemini had %d short outage(s); waited a minute and continued.", r.gemini_second_chances)
    if r.gemini_stopped:
        log.warning("Gemini paused: %s", r.gemini_stopped)
    if args.scheduled and settings.pipeline != "radar":
        make_digest(settings, store)      # evidence pipeline only; the radar pipeline emails reports instead
    if settings.pipeline == "radar":
        prune_old_findings(settings, store)
    return EXIT_OK


def prune_old_findings(settings, store: Store, days: int | None = None, dry_run: bool = False) -> dict[str, int]:
    """Findings older than `keep_findings_days` are deleted; the reports and their finding lists keep them."""
    days = settings.keep_findings_days if days is None else days
    if days <= 0:
        return {}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    try:
        counts = store.prune(cutoff, dry_run=dry_run)
    except Exception:
        log.exception("Deleting old findings failed")      # never fails the collection itself
        return {}
    if counts.get("items") or counts.get("scan_runs"):
        log.info("%s findings and %d scan logs older than %d days (found before %s)%s.",
                 counts.get("items", 0), counts.get("scan_runs", 0), days, cutoff[:10],
                 " would be deleted" if dry_run else " deleted; reports keep them")
    return counts


def cmd_prune(args) -> int:
    settings = load_settings()
    setup_logging(settings.gemini_api_key, settings.smtp_password)
    days = args.days if args.days is not None else settings.keep_findings_days
    if days <= 0:
        print("Keeping findings forever (TRENDSCAN_KEEP_FINDINGS_DAYS=0). Nothing to do.")
        return EXIT_OK
    counts = prune_old_findings(settings, Store(settings.db_path), days, args.dry_run)
    if not (counts.get("items") or counts.get("scan_runs")):
        print(f"No findings older than {days} days.")
    return EXIT_OK


def _period(args) -> tuple[date | None, date | None]:
    start = date.fromisoformat(args.start) if args.start else None
    end = date.fromisoformat(args.to) if args.to else None
    if start and end and start > end:
        raise ValueError("--from is after --to")
    return start, end


def cmd_function(args) -> int:
    """The weekly report: collect, write the report, save and email it. "scanning" only says that the
    Quellenscanning is part of the weekly report since 30.11.2026 (an old monthly schedule ends quietly)."""
    from .report import SCANNING_MERGED
    from .runs import run_function
    settings = load_settings()
    setup_logging(settings.gemini_api_key, settings.smtp_password)
    if args.command == "scanning":
        log.info(SCANNING_MERGED)
        print(SCANNING_MERGED)
        return EXIT_OK
    try:
        start, end = _period(args)
    except ValueError as exc:
        print(f"Error: {exc} (dates look like 2026-11-30)")
        return EXIT_ERROR
    trigger = "scheduled" if args.scheduled else "manual"
    if args.if_due:
        from .report import report_due
        due, why = report_due(settings, args.command)
        if not due:
            log.info("%s: nothing due (%s).", args.command, why)
            return EXIT_OK
        log.info("%s due: %s", args.command, why)
    log.info("%s %s started", trigger.capitalize(), args.command)
    try:
        report, (md_path, csv_path), sent = run_function(settings, Store(settings.db_path), args.command, trigger,
                                                         start, end, progress=log.info, send=not args.no_email,
                                                         collect=args.collect)
    except ScanBusy:
        log.warning("Another scan is already running. Try again later.")
        return EXIT_BUSY
    except ValueError as exc:                     # period before the start of collecting
        log.error("%s: %s", args.command, exc)
        return EXIT_ERROR
    except Exception:
        log.exception("%s failed", args.command)
        return EXIT_ERROR
    c = report.counts
    log.info("Report %s – %s: %d relevant of %d findings, %d trend signals, %d updates, %d waiting. %s",
             report.start, report.end, c["relevant"], c["rows"], c["signals"], c["updates"], c["waiting"], md_path)
    if report.synthesis_problem:
        log.warning("Gemini synthesis missing (%s); create the report again later.", report.synthesis_problem)
    if sent:
        log.info("Report %s: %s", "saved as email (test mode)" if settings.email_mode == "test" else "sent to", sent)
    return EXIT_OK


def make_digest(settings, store, preview: bool = False) -> bool:
    if settings.pipeline == "radar":
        log.info("The digest belongs to the evidence pipeline; trend scouting emails its reports "
                 "(python -m trendscan scanning / scouting).")
        return True
    _, profiles = load_profiles(settings.profiles_file)
    try:
        digest, location = run_digest(settings, store, profiles, preview=preview)
    except DigestConfigError as exc:
        log.error("Digest not sent: %s", exc)
        return False
    except Exception:
        log.exception("Digest failed")
        return False
    if location is None:
        log.info("Digest: nothing new to report.")
    elif preview:
        log.info("Digest preview (%d entries, nothing remembered as reported): %s", len(digest.entries), location)
    elif settings.email_mode == "test":
        log.info("Digest saved (test mode, not sent; %d entries): %s", len(digest.entries), location)
    else:
        log.info("Digest sent to %s (%d entries)", location, len(digest.entries))
    return True


def cmd_digest(args) -> int:
    settings = load_settings()
    setup_logging(settings.gemini_api_key, settings.smtp_password)
    return EXIT_OK if make_digest(settings, Store(settings.db_path), preview=args.preview) else EXIT_ERROR


def cmd_schedule(args) -> int:
    if args.action == "setup":                  # both jobs with the team's default times
        for job in schedule.remove_retired():
            print(f"Removed the retired schedule: {job}")
        for job, d in schedule.DEFAULTS.items():
            try:
                schedule.install(d["hour"], d["minute"], job=job, weekday=d.get("weekday"), day=d.get("day"))
            except (ValueError, RuntimeError) as exc:
                print(f"Error: {exc}")
                return EXIT_ERROR
            print(f"{schedule.JOBS[job]['title']}: {schedule.describe(job, schedule.status(job))}")
        return EXIT_OK
    if args.job != "collect" and args.action == "install":
        d = schedule.DEFAULTS[args.job]
        hour, minute = schedule.parse_time(args.time)
        schedule.install(hour, minute, job=args.job, weekday=d.get("weekday"), day=d.get("day"))
        print(f"{schedule.JOBS[args.job]['title']}: {schedule.describe(args.job, schedule.status(args.job))}")
        return EXIT_OK
    if args.action == "status":
        for job in schedule.JOBS:
            print(f"{schedule.JOBS[job]['title']:18} {schedule.describe(job, schedule.status(job))}")
        return EXIT_OK
    if args.action == "remove" and args.job != "collect":
        print("Removed." if schedule.remove(args.job) else "Was not installed.")
        return EXIT_OK
    if args.action == "install":
        try:
            hour, minute = schedule.parse_time(args.time)
            path = schedule.install(hour, minute, args.weekdays)
        except (ValueError, RuntimeError) as exc:
            print(f"Error: {exc}")
            return EXIT_ERROR
        days = "Monday to Friday" if args.weekdays else "every day"
        print(f"Scheduled scan installed: {days} at {hour:02d}:{minute:02d} (local time).\n"
              f"Schedule file: {path}\nLog: {schedule.LOG_DIR / 'scan.log'}")
    elif args.action == "remove":
        print("Scheduled scan removed." if schedule.remove() else "No scheduled scan was installed.")
    else:
        st = schedule.status()
        if st is None:
            print("No scheduled scan installed." if schedule.supported()
                  else "Automatic scheduling is only implemented for macOS. See README.")
        else:
            days = "Monday to Friday" if st["weekdays_only"] else "every day"
            print(f"Scheduled scan: {days} at {st['time']} · "
                  f"{'active' if st['loaded'] else 'installed but NOT loaded'}\n{st['path']}")
    return EXIT_OK


def cmd_report(args) -> int:
    """Write the report of a function from what was already collected (no new collection)."""
    from .report import build_report, email_report, period_problem, report_period, save_report
    settings = load_settings()
    try:
        start, end = _period(args)
    except ValueError as exc:
        print(f"Error: {exc} (dates look like 2026-11-30)")
        return EXIT_ERROR
    store = Store(settings.db_path)
    d_start, d_end = report_period(settings, store, args.mode)
    start, end = start or d_start, end or d_end
    if problem := period_problem(store, start, end):
        print(f"Error: {problem}")
        return EXIT_ERROR
    report = build_report(settings, store, args.mode, start, end)
    md_path, csv_path = save_report(report, settings.reports_dir)
    c = report.counts
    print(f"{report.start:%d.%m.%Y} – {report.end:%d.%m.%Y}: {c['relevant']} relevant of {c['rows']} findings, "
          f"{c['publications']} portfolio publications, {c['signals']} trend signals, {c['waiting']} waiting, "
          f"{c['scans']} scans.\n"
          f"Report:       {md_path}\nFinding list: {csv_path}")
    if report.synthesis_problem:
        print(f"Note: Gemini synthesis missing ({report.synthesis_problem}).")
    if args.email:
        print(f"Email: {email_report(settings, report)}")
    return EXIT_OK


def cmd_history(args) -> int:
    store = Store(load_settings().db_path)
    runs = store.recent_runs(args.limit)
    if not runs:
        print("No scans recorded yet.")
    for run in runs:
        r = run["report"] or {}
        numbers = (f"new={r.get('new', 0)} pdfs={r.get('docs_fetched', 0)} "
                   f"gemini={r.get('gemini_calls', 0)} pending={r.get('pending', 0)}") if r else ""
        started = datetime.fromisoformat(run["started_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
        print(f"#{run['run_id']:<4} {started}  {run['trigger']:<9} {run['status']:<11} "
              f"{numbers}{run['error'] or ''}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m trendscan", description="TrendScan command line")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="run one scan now")
    p.add_argument("--scheduled", action="store_true",
                   help="unattended run: longer PDF time limits, recorded as 'scheduled'")
    p.add_argument("--if-older-than", type=float, metavar="HOURS",
                   help="only if the last collection is older than this (catch-up at login)")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("schedule", help="manage the scheduled runs (macOS)")
    p.add_argument("action", choices=["setup", "install", "remove", "status"],
                   help="setup = both jobs: daily collection 09:00, weekly report Friday 12:00")
    p.add_argument("--job", choices=list(schedule.JOBS), default="collect")
    p.add_argument("--time", default="07:00", help="local time, e.g. 07:00 (default)")
    p.add_argument("--weekdays", action="store_true", help="Monday to Friday only")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("prune", help="delete findings older than TRENDSCAN_KEEP_FINDINGS_DAYS (default 730); "
                                     "reports keep them. Also done after every collection")
    p.add_argument("--days", type=int, help="override the age limit for this run")
    p.add_argument("--dry-run", action="store_true", help="only show what would be deleted")
    p.set_defaults(func=cmd_prune)

    p = sub.add_parser("history", help="show the last scans")
    p.add_argument("--limit", type=int, default=10)
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("digest", help="email digest of what is new since the last digest")
    p.add_argument("--preview", action="store_true",
                   help="write data/digests/preview.html only; nothing is remembered as reported")
    p.set_defaults(func=cmd_digest)

    for name, what in (("scanning", "no longer a report of its own: part of the weekly report (scouting)"),
                       ("scouting", "the weekly report (default period: since the last report)")):
        p = sub.add_parser(name, help=f"{what}: collect, write the report, save and email it")
        p.add_argument("--from", dest="start", help="first day, e.g. 2026-11-01")
        p.add_argument("--to", help="last day = Stichtag, e.g. 2026-11-30")
        p.add_argument("--no-email", action="store_true", help="save the report only")
        p.add_argument("--scheduled", action="store_true", help="recorded as a scheduled run")
        p.add_argument("--collect", choices=["auto", "always", "never"], default="auto",
                       help="collect before the report: auto = only if the period ends today and the last "
                            "collection is older than 6 hours (default)")
        p.add_argument("--if-due", action="store_true",
                       help="only if the last scheduled report is missing (catch-up at login)")
        p.set_defaults(func=cmd_function)

    p = sub.add_parser("report", help="write a report from what was already collected (no new collection)")
    p.add_argument("--mode", choices=["scouting"], default="scouting")
    p.add_argument("--from", dest="start", help="first day, e.g. 2026-11-01")
    p.add_argument("--to", help="last day = Stichtag, e.g. 2026-11-30")
    p.add_argument("--email", action="store_true", help="also email it")
    p.set_defaults(func=cmd_report)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
