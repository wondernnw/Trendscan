"""TrendScan — app for the two functions. Run with:  streamlit run app.py

A reader: reports arrive on schedule (sidebar → Schedules); the app shows the latest report of the
selected function, older reports, and the findings collected since.
  (since 30.11.2026 one weekly report: Trend Scouting and the new publications of the source portfolio)
  Trend Scouting   news portals of the source portfolio + free web search in five areas, weekly report

This file only renders. All logic lives in the `trendscan` package.
(The earlier evidence inbox is still available: TRENDSCAN_PIPELINE=evidence streamlit run app_evidence.py)
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path

import streamlit as st

from trendscan import schedule
from trendscan.config import load_settings, load_trends, load_web_search, quality_sites
from trendscan.radar import AREAS, RadarReport, mode_of, trend_label
from trendscan.html_report import report_html
from trendscan.publish import SECTION, publication_section
from trendscan.report import (FILE_PREFIX, PREFIXES, classification_rows, collection_start, default_period, delete_report,
                              evidence_rows, finding_date, in_period, list_reports, load_sources_all, needs_collection,
                              report_period, search_reports, wants_self_check)
from trendscan.runs import ScanBusy, report_from_dict, run_function
from trendscan.storage import Store

st.set_page_config(page_title="TrendScan", page_icon="🔭", layout="wide")

settings = load_settings()
store = Store(settings.db_path)
trends_version, trends = load_trends(settings.trends_file, settings.trend_radar_file)
trend_names = {t["id"]: t["name"] for t in trends}
all_sources = load_sources_all(settings)
sources_by_id = {s["id"]: s for s in all_sources}
web = load_web_search(settings.sources_file)

PERIODS = {"Last 7 days": 7, "Last 30 days": 30, "Previous month": "month", "Last 90 days": 90, "All": None,
           "Custom range": "custom"}
MAX_CARDS = 150        # per list; narrow the filters to see others


def local_time(iso: str | None) -> str:
    """Stored timestamps are UTC; show them in the computer's local time."""
    return datetime.fromisoformat(iso).astimezone().strftime("%d %b %Y, %H:%M") if iso else "–"


JOB_PURPOSE = {
    "collect": "Collects new findings for both functions and classifies them. No report, no email. "
               "Also at login, if the last collection is more than 6 hours old.",
    "scouting": "Writes the weekly report (trends and developments, new publications of the source portfolio) "
                "and emails it. Also at login, if this week's report is missing (Mac was off).",
}
WEEKLY = "weekly report"
OLD_SCANNING = PREFIXES["scanning"]          # monthly Quellenscanning reports until 30.11.2026: still readable


def report_mode(p: Path) -> str:
    return "scanning" if p.name.startswith(OLD_SCANNING) else "scouting"


def report_label(p: Path) -> str:
    return f"Stichtag {stichtag(p):%d.%m.%Y}" + (" · Quellenscanning (monthly, old)" if report_mode(p) == "scanning" else "")


def in_reports(r: dict) -> bool:
    """Findings of switched-off sources leave reports and app; everything else is in the weekly report."""
    return mode_of(r, sources_by_id) != "off"
WEEKDAY_ORDER = [1, 2, 3, 4, 5, 6, 0]          # launchd: 0 = Sunday … 6 = Saturday


def render_schedules() -> None:
    """The three scheduled jobs: status, on/off switch, settings, save changes."""
    with st.expander("⏰ Schedules"):
        if not schedule.supported():
            st.caption("Setting schedules here works on macOS only. See the README for Windows/Linux.")
            return
        st.caption("Local time. The Mac must be on; after sleep, a missed run starts when it wakes up.")
        for job, meta in schedule.JOBS.items():
            sched = schedule.status(job)
            d = schedule.DEFAULTS[job]
            st.markdown(f"**{meta['title']}** — " + (f"✅ On · {schedule.describe(job, sched)}" if sched else "⭕ Off"))
            st.caption(JOB_PURPOSE[job])
            hour, minute = schedule.parse_time(sched["time"]) if sched else (d["hour"], d["minute"])
            weekday = day = None
            weekdays_only = False
            if job == "scouting":
                current = sched["weekday"] if sched and sched.get("weekday") is not None else d["weekday"]
                weekday = st.selectbox("Weekday", WEEKDAY_ORDER, index=WEEKDAY_ORDER.index(current % 7),
                                       format_func=schedule.WEEKDAY_NAMES.get, key=f"weekday_{job}")
            else:
                weekdays_only = st.checkbox("Monday to Friday only", key=f"weekdays_{job}",
                                            value=bool(sched and sched["weekdays_only"]))
            when = st.time_input("Time", value=dt_time(hour, minute), step=900, key=f"time_{job}")
            active = st.toggle("Active", value=bool(sched), key=f"on_{job}")
            changed = bool(sched) and (f"{when:%H:%M}" != sched["time"] or weekdays_only != sched["weekdays_only"]
                                       or (weekday is not None and weekday != (sched.get("weekday") or 0) % 7)
                                       or (day is not None and day != sched.get("day")))
            try:
                if active and (not sched or (changed and st.button("Save changes", key=f"save_{job}",
                                                                   type="primary", width="stretch"))):
                    schedule.install(when.hour, when.minute, weekdays_only, job=job, weekday=weekday, day=day)
                    st.session_state["schedule_msg"] = (f"✅ {meta['title']} is on: "
                                                        f"{schedule.describe(job, schedule.status(job))}.")
                    st.rerun()
                if not active and sched:
                    schedule.remove(job)
                    st.session_state["schedule_msg"] = f"⭕ {meta['title']} is off."
                    st.rerun()
            except (ValueError, RuntimeError) as exc:
                st.warning(f"⚠️ Could not change the schedule: {exc}")
            if changed:
                st.caption("You changed the settings: click **Save changes** to apply them.")
            st.divider()
        if msg := st.session_state.pop("schedule_msg", None):
            st.success(msg)


def saved_reports(mode: str | None = None) -> list[Path]:
    """Reports of this function, newest first; None: all, also the older Quellenscanning reports."""
    return [p for p in list_reports(settings.reports_dir) if mode is None or p.name.startswith(PREFIXES[mode])]


def forget_delete() -> None:
    st.session_state.pop("delete_target", None)


@st.dialog("Delete report", on_dismiss=forget_delete)
def confirm_delete(path: Path, mode: str) -> None:
    st.markdown(f"Delete the report of **{report_label(path)}**?")
    st.caption("The report and its finding list are deleted. The findings stay in TrendScan: the report can be "
               "created again for the same period (the summary is then written anew).")
    c1, c2 = st.columns(2)
    if c1.button("Delete", type="primary", icon=":material/delete:", width="stretch", key="delete_yes"):
        delete_report(path, settings.reports_dir)
        forget_delete()
        st.session_state.pop(f"pick_{mode}", None)
        st.session_state["delete_msg"] = f"Report of Stichtag {stichtag(path):%d.%m.%Y} deleted."
        st.rerun()
    if c2.button("Cancel", width="stretch", key="delete_no"):
        forget_delete()
        st.rerun()


def render_delete_report(mode: str) -> None:
    """Admin: delete a saved report of the selected function (with confirmation)."""
    st.markdown("**Delete a report**")
    reports = saved_reports()
    if msg := st.session_state.pop("delete_msg", None):
        st.success(msg)
    if not reports:
        st.caption("No saved reports.")
        return
    options = [str(p_) for p_ in reports]
    shown = st.session_state.get(f"pick_{mode}")
    pick = st.selectbox("Report to delete", options, index=options.index(shown) if shown in options else 0,
                        format_func=lambda n: report_label(Path(n)), key=f"del_pick_{mode}")
    st.button("Delete…", icon=":material/delete:", key=f"del_{mode}",
              on_click=lambda: st.session_state.update(delete_target=(st.session_state[f"del_pick_{mode}"], mode)))


FOLD = re.compile(r"<details>\s*<summary>(.*?)</summary>(.*?)</details>", re.S)


def render_report_text(text: str) -> None:
    """Report Markdown; folded <details> sections become expanders (no raw HTML is rendered)."""
    pos = 0
    for m in FOLD.finditer(text):
        if text[pos:m.start()].strip():
            st.markdown(text[pos:m.start()])
        with st.expander(m.group(1).strip()):
            st.markdown(m.group(2))
        pos = m.end()
    if text[pos:].strip():
        st.markdown(text[pos:])


def stichtag(p: Path) -> date:
    return date.fromisoformat(p.stem.rsplit("_", 1)[-1])


def render_special_report(mode: str) -> None:
    """For the exception: a report for a special period (the regular ones come on schedule)."""
    today_ = date.today()
    d_start, d_end = report_period(settings, store, mode, today_)
    began = collection_start(store)
    with st.expander("Create a report for a special period"):
        st.caption("Regular reports are created and emailed on schedule. Use this for a special period, "
                   "or to repeat a report that failed. Suggested: from the day after the last report up to today"
                   + (f"; no period before {began:%d.%m.%Y}, when TrendScan started collecting." if began else "."))
        c1, c2 = st.columns(2)
        picked = c1.date_input("Period (end date = Stichtag)", value=(d_start, d_end), min_value=began,
                               max_value=today_, format="DD.MM.YYYY", key=f"period_{mode}")
        r_start, r_end = (picked[0], picked[1]) if len(picked) == 2 else (picked[0], picked[0])
        needed, why = needs_collection(store, mode, r_end)
        c2.caption(("Collects first (" if needed else "No new collection needed (") + why + "). "
                   + ("Takes 3–8 minutes." if needed else "Takes about 1 minute.")
                   + (" Includes the self-check for missed developments." if wants_self_check(mode, r_end) else ""))
        send = c2.checkbox("Send by email", value=False, key=f"send_{mode}")
        name = f"{FILE_PREFIX[mode]}_{r_end.isoformat()}.md"
        target = next((p for p in saved_reports(mode) if p.name == name), settings.reports_dir / str(r_end.year) / name)
        ok = True
        if target.exists():
            ok = c2.checkbox(f"Replace the existing {target.name}", key=f"replace_{mode}")
        if c2.button("Create report", disabled=not ok, key=f"create_{mode}"):
            with st.status("Creating the report …", expanded=True) as status:
                try:
                    rep, (md_path, _), sent = run_function(settings, store, mode, "manual", r_start, r_end,
                                                           progress=status.write, send=send)
                    status.update(label=f"Report saved: {Path(md_path).name}", state="complete", expanded=False)
                    if rep.synthesis_problem:
                        st.warning(f"The Gemini summary is missing ({rep.synthesis_problem}). All findings are in "
                                   "the report; create it again later for the summary.")
                    if sent:
                        st.success(f"Email: {sent}")
                    st.session_state[f"report_{mode}"] = str(md_path)            # show the new report
                    st.rerun()
                except ScanBusy:
                    status.update(label="Another scan is running; try again in a few minutes", state="error")


def day_time(dt: datetime | None) -> str:
    """'today, 09:05', 'yesterday, 09:05', 'tomorrow, 09:00' or 'Fri 27 Nov, 12:00' (local time)."""
    if dt is None:
        return "–"
    dt = dt.astimezone()
    names = {0: "today", -1: "yesterday", 1: "tomorrow"}
    delta = (dt.date() - date.today()).days
    return f"{names[delta] if delta in names else f'{dt:%a %d %b}'}, {dt:%H:%M}"


def render_how_it_works() -> None:
    """Four steps, with the times of the actual schedules."""
    def when(job: str) -> str:
        sched = schedule.status(job) if schedule.supported() else None
        return schedule.describe(job, sched) if sched else "automatic run off"

    with st.expander("ℹ️ How TrendScan works"):
        st.markdown(
            f"1. **Collect** ({when('collect')}): TrendScan checks the sources of the portfolio and searches the "
            "web (Bing News). New findings are stored. No email.\n"
            "2. **Classify**: Gemini sorts each new finding: area, relation to the trend radar, maturity, relevance "
            "for financial markets and central banks. Only public texts and the trend names and short "
            "descriptions go to Gemini.\n"
            f"3. **Report** ({when('scouting')}): one weekly report with the trends and developments and the new "
            "publications of the source portfolio, from the day after the last report up to today. It is emailed.\n"
            "4. **You**: read the report, filter the findings below, or create a report for a special period. "
            "Whether a topic becomes a radar trend is the team's decision.")
        st.caption("The Mac must be on. A missed run is caught up when it wakes up or at the next login.")


STALE_RUN = timedelta(hours=24)       # a run "running" for longer than this was killed without a record


def collection_status(runs: list[dict], mode: str, now: datetime | None = None) -> tuple[str, dict | None, dict | None]:
    """Today's collection from the recorded runs: (state, last successful collection, current/failed run).
    state: "running", "failed", "completed", "not_yet" or "unavailable". Zero new findings is still completed."""
    now = (now or datetime.now().astimezone()).astimezone()
    full = [r for r in runs if r["status"] == "ok" and r["report"] and "source_log" in r["report"]
            and not r["report"].get("queries_only") and mode in r["report"].get("modes", [mode])]
    last = full[0] if full else None
    running = next((r for r in runs if r["status"] == "running"), None)
    if running:
        began = datetime.fromisoformat(running["started_at"]).astimezone()
        return ("unavailable" if now - began > STALE_RUN else "running"), last, running
    failed = next((r for r in runs if r["status"] in ("error", "interrupted")), None)
    if failed and (last is None or failed["run_id"] > last["run_id"]) \
            and datetime.fromisoformat(failed["started_at"]).astimezone().date() == now.date():
        return "failed", last, failed
    if last and datetime.fromisoformat(last["finished_at"]).astimezone().date() == now.date():
        return "completed", last, None
    return "not_yet", last, None


STATE_LABEL = {"running": "🔄 Running", "failed": "❌ Failed", "completed": "✅ Completed",
               "not_yet": "⏳ Not yet run", "unavailable": "❔ Status unavailable"}


def render_status(mode: str) -> None:
    """Has today's collection run, what did it bring, when comes the next report?"""
    try:
        runs = store.recent_runs(30)
        state, last, current = collection_status(runs, mode)
        mine = [r for r in store.radar_inbox() if in_reports(r)]
        waiting = sum(1 for r in mine if r["radar_status"] != "done")
        if last:                                         # what the last collection added for this function
            t0, t1 = (datetime.fromisoformat(last[k]) for k in ("started_at", "finished_at"))
            added = [r for r in mine if t0 <= datetime.fromisoformat(r["first_seen"]) <= t1]
    except Exception as exc:                             # damaged database, unreadable run record …
        runs, state, last, current, waiting = [], "unavailable", None, None, None
        st.caption(f"Could not read the run history: {type(exc).__name__}")
    failed = next((r for r in runs if r["status"] in ("error", "interrupted")), None)
    if failed and ((last and failed["run_id"] < last["run_id"]) or state == "failed"):
        failed = None                                    # fixed by a later run, or shown in the status box
    on = schedule.supported()
    collect_next = schedule.next_run(schedule.status("collect")) if on else None
    report_next = schedule.next_run(schedule.status(mode)) if on else None
    reports = saved_reports("scouting")

    c1, c2, c3 = st.columns(3)
    with c1.container(border=True, height="stretch"):
        st.metric("Today's collection", STATE_LABEL[state])
        lines = []
        if state == "running":
            lines.append(f"Started {day_time(datetime.fromisoformat(current['started_at']))}. "
                         "Reload the page later to see its results.")
        elif state == "failed":
            lines.append(f"Run of {day_time(datetime.fromisoformat(current['started_at']))}: {current['status']}"
                         f" – {current['error'] or 'no details'}")
        elif state == "unavailable" and current:
            lines.append(f"A run started {day_time(datetime.fromisoformat(current['started_at']))} never "
                         "reported back (probably stopped). The next run starts normally.")
        if last:
            done = datetime.fromisoformat(last["finished_at"]).astimezone()
            lines.append(f"Last successful run finished: {day_time(done)}")
        else:
            lines.append("No successful run yet")
        lines.append(f"Next: {day_time(collect_next) if collect_next else 'automatic run off'}")
        st.caption("  \n".join(lines))
        if last:
            began = datetime.fromisoformat(last["started_at"]).astimezone()
            if datetime.fromisoformat(last["finished_at"]) - began > timedelta(hours=1):
                st.caption("⚠️ Took long: the Mac was probably asleep. Keep it on power and awake at that time.")
    with c2.container(border=True, height="stretch"):
        rep = last["report"] if last else {}
        st.metric("New findings (last collection)", len(added) if last else "–")
        notes = [f"{sum(r['radar_status'] == 'done' for r in added)} of them classified by Gemini"] if last else []
        if waiting:
            notes.append(f"⏳ {waiting} waiting for Gemini (classified at the next collection)")
        errors = [e for e in rep.get("source_log", []) if e.get("status") == "error"]
        if errors:
            notes.append(f"⚠️ {len(errors)} source(s) or searches not reachable")
        if notes:
            st.caption("  \n".join(notes))
    with c3.container(border=True, height="stretch"):
        st.metric("Next weekly report", day_time(report_next) if report_next else "Off")
        st.caption(f"Latest: Stichtag {stichtag(reports[0]):%d.%m.%Y}" if reports else "No report yet")

    if failed:
        st.warning(f"The run of {day_time(datetime.fromisoformat(failed['started_at']))} did not finish "
                   f"({failed['status']}): {failed['error'] or 'no details'}. The next run tries again.")
    if waiting and last and last["report"].get("gemini_stopped"):
        st.warning(f"Gemini paused in the last collection: {last['report']['gemini_stopped']} "
                   "Waiting findings are classified next time.")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("🔭 TrendScan")
    mode = "scouting"            # one weekly report since 30.11.2026 (Trend Scouting + Quellenscanning)
    st.caption("One weekly report: trends and developments from the news portals of the source portfolio and "
               "the free web search, and the new publications of the portfolio's reports, radars, journals and "
               "institutions.")

    render_schedules()

    st.divider()
    with st.expander("⚙️ Admin"):
        st.markdown(f"**Gemini model:** `{settings.gemini_model}`  \n**API key:** "
                    + ("✅ set" if settings.gemini_configured else "❌ not set — findings stay unclassified"))
        mail = ("test mode (saved, not sent)" if settings.email_mode == "test"
                else f"to {', '.join(settings.email_to) or '⚠️ no recipient set'}")
        st.markdown(f"**Reports by email:** {mail}")
        st.markdown(f"**Trend radar ({len(trends)}):** " + ", ".join(
            t["id"] + (" (not defined yet)" if t.get("undefined") else "") for t in trends))
        st.caption("Reference: reference/Trend_Radar.md (read only). Search terms: config/trends.yaml.")
        st.markdown("**Source portfolio** (section 3: new publications), checked daily:  \n"
                    + "  \n".join(f"{s.get('list_no', '–')} · [{s['name']}]({s['url']})" for s in all_sources
                                  if s.get("mode") in ("scanning", "both") and s.get("enabled", True)))
        st.caption(f"Numbered as in {settings.source_list_file.name} (read only). Technical setup: config/sources.yaml.")
        bing = web.get("bing") or {}
        n_queries = (sum(len(q) for q in (bing.get("areas") or {}).values())
                     + sum(1 for t in trends if t.get("search")) + len(bing.get("open_queries", [])))
        sites, from_portfolio = quality_sites(settings)
        st.markdown(f"**Web search** (Bing News): {n_queries} search queries per collection, news of the last "
                    f"{bing.get('days', 7)} days, only from {len(sites)} quality sites "
                    f"({len(sites) - len(from_portfolio)} news sites + {len(from_portfolio)} sites of the source "
                    "portfolio):  \n" + "".join(f"- {a}: {len(q)} queries\n" for a, q in (bing.get("areas") or {}).items())
                    + f"- radar trends: {sum(1 for t in trends if t.get('search'))} queries (one per trend)\n"
                    + f"- open: {len(bing.get('open_queries', []))} queries (topics not yet on the radar)")
        st.divider()
        render_delete_report(mode)


if target := st.session_state.get("delete_target"):      # opened in Admin; kept until Delete, Cancel or close
    if Path(target[0]).exists():
        confirm_delete(Path(target[0]), target[1])
    else:
        forget_delete()

if settings.pipeline != "radar":
    st.info("TRENDSCAN_PIPELINE is set to 'evidence'. Open the evidence inbox with `streamlit run app_evidence.py`.")
    st.stop()

st.header("🧭 Weekly report")
render_status(mode)          # first: has today's collection run?
render_how_it_works()

def relation(r: dict) -> str | None:
    return r["radar"]["relation"] if r["radar_status"] == "done" and r["radar"] else None


def md(text: str) -> str:
    """Feed text is shown as plain text: neutralise Markdown/HTML control characters."""
    for ch in "\\[]*_`<>#|$":
        text = (text or "").replace(ch, "\\" + ch)
    return text


def source_link(r: dict) -> str:
    url = r["url"] if r["url"].startswith(("https://", "http://")) else None
    return f"[{md(r['title'])}]({url})" if url else md(r["title"])


def publisher(r: dict) -> str:
    return r["publisher"] or r["source_name"]


def rows_md(rows) -> str:
    return "\n".join(f"- **{label}:** {value}" for label, value in rows if value)


def render_card(r: dict) -> None:
    """The same card in every tab and in the Quellenscanning report (rows from trendscan.report):
    first the evidence (Quelle, Art, Worum es geht), then Gemini's classification, Sektoren first."""
    f = r["radar"] if relation(r) else None
    with st.container(border=True):
        st.markdown(f"#### {source_link(r)}")
        st.markdown(rows_md(evidence_rows(r)))
        st.markdown("**🤖 Gemini's classification**")
        if not f:
            st.markdown(f"⏳ Noch nicht eingeordnet ({md(r['radar_error'] or 'wartet auf Gemini')}).")
            return
        st.markdown(rows_md(classification_rows(f, trend_names)))


def render_list(items: list[dict], empty: str) -> None:
    if not items:
        st.caption(empty)
        return
    for r in items[:MAX_CARDS]:
        render_card(r)
    if len(items) > MAX_CARDS:
        st.caption(f"Showing the first {MAX_CARDS} of {len(items)}. Narrow the filters, or see the report.")


def newest_first(items: list[dict]) -> list[dict]:
    return sorted(items, key=finding_date, reverse=True)


# Opened from an email link (…/?item=<id>): show just that finding.
focus = st.query_params.get("item")
if focus:
    hit = next((r for r in store.radar_inbox() if r["item_id"] == focus), None)
    if hit:
        st.info("Showing one finding from an email link.")
        if st.button("Show everything"):
            st.query_params.clear()
            st.rerun()
        render_card(hit)
        st.stop()
    st.warning("The finding from the link is not in this database. Showing everything.")

# ---------------- 1. the report ----------------
st.subheader("📄 Report")
saved = saved_reports()
if not saved:
    sched = schedule.status(mode) if schedule.supported() else None
    if sched:
        st.info(f"No {WEEKLY} yet. Schedule: {schedule.describe(mode, sched)}. The first report "
                "is created and emailed automatically then (sidebar → ⏰ Schedules).")
    else:
        st.warning(f"No {WEEKLY} yet, and the automatic report is switched off. Turn it on in the "
                   "sidebar under ⏰ Schedules, or create a report below.")
else:
    # Search across all reports of this function; "Open" shows the report below.
    query = st.text_input("🔍 Search in all reports", key=f"search_{mode}",
                          placeholder="e.g. Tokenisation, Agent Trust, World Models")
    if query.strip():
        hits = search_reports(settings.reports_dir, None, query)
        st.caption(f"{len(hits)} report(s) mention „{md(query.strip())}“" + (" (showing 20)" if len(hits) > 20 else ""))
        for h in hits[:20]:
            with st.container(border=True):
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**{report_label(h.path)}** · {h.count} hit(s)  \n"
                            + "  \n".join(f"_{md(x)}_" for x in h.snippets))
                if c2.button("Open", key=f"open_{h.path}", width="stretch"):
                    st.session_state[f"report_{mode}"] = str(h.path)
                    st.rerun()

    # Choose: year, then report (newest first; the latest is preselected)
    by_year: dict[int, list[Path]] = {}
    for p_ in saved:
        by_year.setdefault(stichtag(p_).year, []).append(p_)
    years = sorted(by_year, reverse=True)
    if wanted := st.session_state.pop(f"report_{mode}", None):      # a new report, or "Open" in the search
        st.session_state[f"year_{mode}"] = stichtag(Path(wanted)).year
        st.session_state[f"pick_{mode}"] = wanted
    if st.session_state.get(f"year_{mode}") not in years:          # e.g. the last report of a year was deleted
        st.session_state[f"year_{mode}"] = years[0]
    y1, y2 = st.columns([1, 3])
    year = y1.selectbox("Year", years, key=f"year_{mode}")
    options = [str(p_) for p_ in by_year[year]]
    if st.session_state.get(f"pick_{mode}") not in options:
        st.session_state[f"pick_{mode}"] = options[0]
    latest = str(saved[0])
    choice = y2.selectbox("Report", options, key=f"pick_{mode}",
                          format_func=lambda n: report_label(Path(n)) + (" · latest" if n == latest else ""))
    path = Path(choice)
    kind = report_mode(path)                            # older Quellenscanning reports keep their look
    text = path.read_text(encoding="utf-8")
    csv_file = path.with_name(f"Fundliste_{path.stem}.csv")
    d0, d1, d2, d3 = st.columns(4)
    day = f"{stichtag(path):%d.%m.%Y}"
    publishable = publication_section(text, kind)       # Trend News / Lesetipp, when the report has texts
    if publishable:
        name = {"scouting": "Trend_News", "scanning": "Lesetipp"}[kind]
        d3.download_button(f"⬇️ {SECTION[kind]} (.md)", publishable, file_name=f"{name}_{stichtag(path)}.md",
                           mime="text/markdown", key=f"dlp_{mode}", width="stretch",
                           help="Only the text proposal for publication – check facts, dates and names first")
    d0.download_button(f"⬇️ Report {day} (.html)", report_html(text, kind), file_name=f"{path.stem}.html",
                       mime="text/html", key=f"dlh_{mode}", width="stretch",
                       help="Designed report page, opens in any browser – best for sharing")
    d1.download_button(f"⬇️ Report {day} (.md)", text, file_name=path.name, mime="text/markdown", key=f"dl_{mode}",
                       width="stretch")
    if csv_file.exists():
        d2.download_button(f"⬇️ Finding list {day} (.csv)", csv_file.read_bytes(), file_name=csv_file.name,
                           mime="text/csv", key=f"dlc_{mode}", width="stretch")
    st.caption(f"File: `{path}`")
    with st.container(height=650, border=True):
        render_report_text(text)
render_special_report(mode)

# ---------------- 2. the findings ----------------
st.divider()
st.subheader("🔎 Findings")
st.caption("What TrendScan collected, also since the last report. Filter by period, area or text.")
today = date.today()
f1, f2, f4 = st.columns([2, 2, 3])
period = f1.selectbox("Period", list(PERIODS), index=0)          # default: the last 7 days
choice_p = PERIODS[period]
if choice_p == "custom":
    picked = st.date_input("Start and end date", value=(today - timedelta(days=29), today), max_value=today,
                           format="DD.MM.YYYY")
    start, end = (picked[0], picked[1]) if len(picked) == 2 else (picked[0], picked[0])
elif choice_p == "month":
    start, end = default_period("scanning", today)
elif choice_p:
    start, end = today - timedelta(days=choice_p - 1), today
else:
    start, end = date(2000, 1, 1), today
areas = f2.multiselect("Sektoren", list(AREAS), format_func=AREAS.get)
query = f4.text_input("Search title / text")
# Only what TrendScan really collected: no period reaches back before the first collection. Older
# findings are just what the feeds still listed that day (user decision 2026-11-25).
if first := store.first_collection():
    began = datetime.fromisoformat(first).astimezone().date()
    if start < began:
        start = began
        st.caption(f"📅 {start:%d.%m.%Y} – {end:%d.%m.%Y} (TrendScan started collecting on {began:%d.%m.%Y})")

rows = [r for r in store.radar_inbox() if in_reports(r)]
shown = []
for r in rows:
    f = r["radar"] if relation(r) else {}
    if not in_period(r, start, end):
        continue
    if areas and not set(f.get("areas", [])) & set(areas):
        continue
    if query and query.lower() not in f"{r['title']} {r['summary'] or ''} {f.get('what_is_new', '')}".lower():
        continue
    shown.append(r)
# Relevant findings, newest first. Every card shows the evidence first and Gemini's classification below
# it as a marked hint (user decision 2026-11-25).
relevant = newest_first([r for r in shown if relation(r) not in (None, "none")])
waiting = sum(1 for r in shown if relation(r) is None)
MIN_SOURCES = 2          # a connection is shown only with evidence from at least two different publishers


def connections(items: list[dict]) -> list[tuple[str, list[dict], int]]:
    """Radar trends with findings from at least MIN_SOURCES different publishers: (trend, findings, sources)."""
    by_trend: dict[str, list[dict]] = {}
    for r in items:
        for t in r["radar"]["trend_ids"]:
            if t in trend_names:
                by_trend.setdefault(t, []).append(r)
    out = []
    for t, rs in by_trend.items():
        n = len({publisher(r).strip().lower() for r in rs})
        if n >= MIN_SOURCES:
            out.append((t, rs, n))
    return sorted(out, key=lambda x: (x[2], len(x[1])), reverse=True)


def render_recent() -> None:
    st.caption(f"The relevant findings ({period.lower()}), newest first. Each card: source, date and what it is "
               "about, with a link to the original; below, marked 🤖, Gemini's classification – a hint, the "
               "assessment is the team's. Not shown here: items Gemini rated not relevant (events, macro news, deals) – see All."
               + (f" ⏳ {waiting} more are waiting for Gemini and appear here once checked." if waiting else ""))
    render_list(relevant, "No relevant findings in this period.")


# Short labels for the filter in All, with the same symbols as on the cards
SHOW = {"new_trend": "🌱 Neues Signal", "subtrend": "🌿 Teiltrend", "supertrend": "🌳 Obertrend",
        "related": "🔗 Bezug", "existing": "📊 Entwicklung", "none": "⚪ nicht relevant", "waiting": "⏳ wartet"}


def render_all(key: str) -> None:
    st.caption("Everything collected in the period, newest first – also items rated not relevant and items not "
               "classified yet.")
    count = {k: sum(1 for r in shown if (relation(r) or "waiting") == k) for k in SHOW}
    keep = st.pills("Show", list(SHOW), selection_mode="multi", default=list(SHOW), key=f"all_{key}",
                    format_func=lambda k: f"{SHOW[k]} ({count[k]})",
                    help="Click to switch a group on or off. Same symbols as on the cards.")
    if not keep:
        st.caption("Nothing selected – click a button above to show that group.")
        return
    wanted_rel = {None if k == "waiting" else k for k in keep}
    render_list(newest_first([r for r in shown if relation(r) in wanted_rel]), "Nothing in the selected groups.")


def render_by_trend() -> None:
    links = connections(relevant)
    st.caption(f"The relevant findings grouped by the radar trend Gemini assigned – only trends with findings "
               f"from at least {MIN_SOURCES} different publishers in the period. Check the links: several outlets "
               "may report on the same announcement. New patterns outside the radar are not detected "
               "automatically; that is the team's assessment.")
    if not links:
        st.caption("No radar trend with findings from several publishers in this period.")
    for t, rs, n in links:
        with st.expander(f"{trend_label(t, trend_names)} — {len(rs)} findings from {n} publishers"):
            render_list(rs, "")


def source_group(r: dict) -> str:
    """Like the report: "portfolio" (scanning sources, section 3), "news" (news feeds, section 2) or
    "web" (Bing News and other web results without a configured source, section 2)."""
    if r["source_id"] not in sources_by_id:
        return "web"
    return "portfolio" if mode_of(r, sources_by_id) == "scanning" else "news"


def render_by_source() -> None:
    """Every relevant finding once, grouped like the report (user decision 2026-11-30): the numbered
    sources of the portfolio, the news feeds, the web search by publisher. The counts add up to the tab
    🗞 Recent findings."""
    st.caption("The relevant findings by source, grouped like the report. Together they are all relevant "
               "findings of the period.")
    parts = {"portfolio": ("Source portfolio (section 3: new publications)", {}),
             "news": ("News sources (section 2)", {}), "web": ("Web search, Bing News (section 2)", {})}
    for r in relevant:
        kind = source_group(r)
        s_ = sources_by_id.get(r["source_id"], {})
        if kind == "portfolio":
            no = str(s_.get("list_no") or "")
            key = ((0, int(no)) if no.isdigit() else (1, 0), f"{no or '–'} · {s_.get('name', r['source_name'])}")
        elif kind == "news":
            key = ((0, 0), s_.get("name", r["source_name"]))
        else:
            key = ((0, 0), publisher(r).strip() or r["source_name"])
        parts[kind][1].setdefault(key, []).append(r)
    for kind, (title, groups) in parts.items():
        st.markdown(f"**{title}** — {sum(len(v) for v in groups.values())}")
        if not groups:
            st.caption("No relevant findings in this period.")
            continue
        # portfolio: in list order; news and web search: most findings first
        order = (sorted(groups, key=lambda k: k[0]) if kind == "portfolio"
                 else sorted(groups, key=lambda k: (-len(groups[k]), k[1].lower())))
        for key in order:
            with st.expander(f"{key[1]} — {len(groups[key])}"):
                render_list(groups[key], "")


views = {f"🗞 Recent findings ({len(relevant)})": render_recent,
         f"🗂 All ({len(shown)})": lambda: render_all(mode),
         "📚 By source": render_by_source}
views[f"🔗 By radar trend ({len(connections(relevant))})"] = render_by_trend
for t, view in zip(st.tabs(list(views)), views.values()):
    with t:
        view()
