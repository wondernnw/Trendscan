"""TrendScan — app for the two functions. Run with:  streamlit run app.py

A reader: reports arrive on schedule (sidebar → Schedules); the app shows the latest report of the
selected function, older reports, and the findings collected since.
  Quellenscanning  reports, radars, journals of the source portfolio, monthly report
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
from trendscan.config import load_settings, load_trends, load_web_search
from trendscan.radar import (AREAS, MATURITY, MODE_NAMES, RELATIONS, SIGNALS, SOURCE_TYPES, RadarReport, belongs_to,
                             relation_text)
from trendscan.html_report import report_html
from trendscan.report import (FILE_PREFIX, PREFIXES, default_period, delete_report, finding_date, in_period, list_reports, load_sources_all,
                              needs_collection, search_reports, wants_self_check)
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
BADGE = {"new_trend": "🌱", "subtrend": "🌿", "supertrend": "🌳", "related": "🔗", "existing": "📊", "none": "⚪",
         None: "⏳"}


def local_time(iso: str | None) -> str:
    """Stored timestamps are UTC; show them in the computer's local time."""
    return datetime.fromisoformat(iso).astimezone().strftime("%d %b %Y, %H:%M") if iso else "–"


JOB_PURPOSE = {
    "collect": "Collects new findings for both functions and classifies them. No report, no email. "
               "Also at login, if the last collection is more than 6 hours old.",
    "scouting": "Writes the Trend Scouting report for the last 7 days and emails it. "
                "Also at login, if this week's report is missing (Mac was off).",
    "scanning": "Writes the Quellenscanning report for the previous month and emails it. "
                "Also at login, if that report is missing (Mac was off).",
}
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
            elif job == "scanning":
                day = st.number_input("Day of the month", min_value=1, max_value=28, step=1, key=f"day_{job}",
                                      value=int(sched["day"]) if sched and sched.get("day") else d["day"])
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


def saved_reports(mode: str) -> list[Path]:
    return [p for p in list_reports(settings.reports_dir) if p.name.startswith(PREFIXES[mode])]


def forget_delete() -> None:
    st.session_state.pop("delete_target", None)


@st.dialog("Delete report", on_dismiss=forget_delete)
def confirm_delete(path: Path, mode: str) -> None:
    st.markdown(f"Delete the **{MODE_NAMES[mode]}** report of **Stichtag {stichtag(path):%d.%m.%Y}**?")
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
    reports = saved_reports(mode)
    if msg := st.session_state.pop("delete_msg", None):
        st.success(msg)
    if not reports:
        st.caption("No saved reports.")
        return
    options = [str(p_) for p_ in reports]
    shown = st.session_state.get(f"pick_{mode}")
    pick = st.selectbox("Report to delete", options, index=options.index(shown) if shown in options else 0,
                        format_func=lambda n: f"Stichtag {stichtag(Path(n)):%d.%m.%Y}", key=f"del_pick_{mode}")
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
    d_start, d_end = default_period(mode, today_)
    with st.expander("Create a report for a special period"):
        st.caption("Regular reports are created and emailed on schedule. Use this for a special period, "
                   "or to repeat a report that failed.")
        c1, c2 = st.columns(2)
        picked = c1.date_input("Period (end date = Stichtag)", value=(d_start, d_end), max_value=today_,
                               format="DD.MM.YYYY", key=f"period_{mode}")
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
            f"1. **Collect** ({when('collect')}): TrendScan checks the selected sources of both functions and, "
            "for Trend Scouting, searches the web (Bing News). New findings are stored. No email.\n"
            "2. **Classify**: Gemini sorts each new finding: area, relation to the trend radar, maturity, relevance "
            "for financial markets and central banks. Only public texts and the trend names and short "
            "descriptions go to Gemini.\n"
            f"3. **Report**: Trend Scouting covers the last 7 days ({when('scouting')}); Quellenscanning covers "
            f"the previous month ({when('scanning')}). Both are emailed.\n"
            "4. **You**: read the report, filter the findings below, or create a report for a special period. "
            "Whether a topic becomes a radar trend is the team's decision.")
        st.caption("The Mac must be on. A missed run is caught up when it wakes up or at the next login.")


def render_status(mode: str) -> None:
    """Has today's collection run, what did it bring, when comes the next report?"""
    runs = store.recent_runs(30)
    running = next((r for r in runs if r["status"] == "running"), None)
    full = [r for r in runs if r["status"] == "ok" and r["report"] and "source_log" in r["report"]
            and not r["report"].get("queries_only") and mode in r["report"].get("modes", [mode])]
    last = full[0] if full else None
    failed = next((r for r in runs if r["status"] in ("error", "interrupted")), None)
    if failed and last and failed["run_id"] < last["run_id"]:
        failed = None                                    # an older failure, fixed by a later run
    on = schedule.supported()
    collect_next = schedule.next_run(schedule.status("collect")) if on else None
    report_next = schedule.next_run(schedule.status(mode)) if on else None
    reports = saved_reports(mode)

    c1, c2, c3 = st.columns(3)
    with c1.container(border=True, height="stretch"):
        if running:
            st.metric("Daily collection", "🔄 Running now")
            st.caption(f"Started {day_time(datetime.fromisoformat(running['started_at']))}. "
                       "Reload the page later to see its results.")
        elif last:
            done = datetime.fromisoformat(last["finished_at"]).astimezone()
            st.metric("Daily collection", "✅ Done today" if done.date() == date.today() else "⏳ Not yet today")
            began = datetime.fromisoformat(last["started_at"]).astimezone()
            span = day_time(began) + (f"–{done:%H:%M}" if done.date() == began.date() and done - began > timedelta(minutes=30)
                                      else "")
            st.caption(f"Last: {span}  \nNext: {day_time(collect_next) if collect_next else 'automatic run off'}")
            if done - began > timedelta(hours=1):
                st.caption("⚠️ Took long: the Mac was probably asleep. Keep it on power and awake at that time.")
        else:
            st.metric("Daily collection", "⏳ None yet")
            st.caption(f"Next: {day_time(collect_next) if collect_next else 'automatic run off'}")
    with c2.container(border=True, height="stretch"):
        rep = last["report"] if last else {}
        st.metric("New findings (last collection)", rep.get("new", "–") if last else "–")
        if last:
            notes = [f"{rep.get('classified', 0)} classified by Gemini"]
            if rep.get("pending"):
                notes.append(f"⏳ {rep['pending']} waiting for Gemini")
            if rep.get("source_errors"):
                notes.append(f"⚠️ {len(rep['source_errors'])} source(s) or searches not reachable")
            st.caption("  \n".join(notes))
    with c3.container(border=True, height="stretch"):
        st.metric(f"Next {MODE_NAMES[mode]} report", day_time(report_next) if report_next else "Off")
        st.caption(f"Latest: Stichtag {stichtag(reports[0]):%d.%m.%Y}" if reports else "No report yet")

    if failed:
        st.warning(f"The run of {day_time(datetime.fromisoformat(failed['started_at']))} did not finish "
                   f"({failed['status']}): {failed['error'] or 'no details'}. The next run tries again.")
    if last and last["report"].get("gemini_stopped"):
        st.warning(f"Gemini paused in the last collection: {last['report']['gemini_stopped']} "
                   "Waiting findings are classified next time.")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("🔭 TrendScan")
    mode = st.radio("Function", ["scanning", "scouting"], format_func=lambda m: MODE_NAMES[m], horizontal=True)
    st.caption("Reports, radars, journals and institutions of the source portfolio: new publications, editions "
               "and updates." if mode == "scanning" else
               "News portals of the source portfolio and free web search in Data & AI, Digital Transformation, "
               "Finanztechnologien, DLT and Cybersecurity.")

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
        if mode == "scanning":
            st.markdown("**Selected sources** (fixed list, checked daily):  \n" + "  \n".join(
                f"{s.get('list_no', '–')} · [{s['name']}]({s['url']})"
                for s in all_sources if s.get("mode") in ("scanning", "both") and s.get("enabled", True)))
            st.caption(f"Reference: {settings.source_list_file.name} (read only). Technical setup: config/sources.yaml.")
        else:
            bing = web.get("bing") or {}
            n_queries = (sum(len(q) for q in (bing.get("areas") or {}).values())
                         + sum(1 for t in trends if t.get("search")) + len(bing.get("open_queries", [])))
            st.markdown(f"**Web search** (Bing News): {n_queries} search queries per collection, news of the last "
                        f"{bing.get('days', 7)} days, only from {len(web.get('quality_domains') or [])} quality "
                        "sites:  \n" + "".join(f"- {a}: {len(q)} queries\n" for a, q in (bing.get("areas") or {}).items())
                        + f"- radar trends: {sum(1 for t in trends if t.get('search'))} queries (one per trend)\n"
                        + f"- open: {len(bing.get('open_queries', []))} queries (topics not yet on the radar)")
            st.markdown("**Selected sources** (fixed list, checked daily) – news portals and feeds:  \n" + "  \n".join(
                f"{s.get('list_no', '+')} · [{s['name']}]({s['url']})" for s in all_sources
                if s.get("mode") in ("scouting", "both") and s.get("enabled", True)))
            if any(not s.get("list_no") and s.get("mode") in ("scouting", "both") and s.get("enabled", True)
                   for s in all_sources):
                st.caption("No. = source portfolio; + = additional feed of TrendScan.")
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

st.header(f"{'📚' if mode == 'scanning' else '🧭'} {MODE_NAMES[mode]}")
render_how_it_works()
render_status(mode)

def relation(r: dict) -> str | None:
    return r["radar"]["relation"] if r["radar_status"] == "done" and r["radar"] else None


def md(text: str) -> str:
    """Feed text is shown as plain text: neutralise Markdown/HTML control characters."""
    for ch in "\\[]*_`<>#|$":
        text = (text or "").replace(ch, "\\" + ch)
    return text


def render_card(r: dict) -> None:
    f = r["radar"] if relation(r) else None
    with st.container(border=True):
        url = r["url"] if r["url"].startswith(("https://", "http://")) else None
        title = f"[{md(r['title'])}]({url})" if url else md(r["title"])
        st.markdown(f"#### {BADGE[relation(r)]} {title}")
        meta = [r["publisher"] or r["source_name"], finding_date(r)[:10], r["found_via"] or r["source_name"]]
        st.caption(" · ".join(md(m) for m in meta if m))
        if not f:
            st.caption(f"⏳ Waiting for classification ({md(r['radar_error'] or 'not classified yet')}).")
            if r["summary"]:
                st.write(md(r["summary"][:400]))
            return
        chips = [f"**{relation_text(f['relation'], f['trend_ids'], trend_names)}**"]
        if f["label"]:
            chips.append(f"_{md(f['label'])}_")
        chips.append("🔥" * f["novelty"])
        if f["is_update"]:
            chips.append("🔁 new version / update")
        st.markdown(" · ".join(chips))
        st.markdown(f"**Was ist neu (laut Quelle):** {md(f['what_is_new'])}")
        if f["why_relevant"]:
            st.markdown(f"**Warum interessant (Einschätzung):** {md(f['why_relevant'])}")
        notes = []
        if f["reasoning"]:
            notes.append(f"Einordnung: {md(f['reasoning'])}")
        info = [", ".join(AREAS[a] for a in f["areas"]) or None, MATURITY[f["maturity"]],
                ("⚠️ " if f["source_type"] == "vendor" else "") + SOURCE_TYPES[f["source_type"]]]
        notes.append(" · ".join(x for x in info if x))
        fm, cb = f["relevance_financial_markets"], f["relevance_central_banks"]
        if {fm, cb} & {"hoch", "mittel"}:
            notes.append(f"🏦 Finanzmärkte {fm} · Zentralbanken {cb}")
        st.caption("  \n".join(notes))


def render_list(items: list[dict], empty: str) -> None:
    if not items:
        st.caption(empty)
        return
    for r in items[:MAX_CARDS]:
        render_card(r)
    if len(items) > MAX_CARDS:
        st.caption(f"Showing the first {MAX_CARDS} of {len(items)}. Narrow the filters, or see the report.")


def strongest_first(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda r: ((r["radar"] or {}).get("novelty", 0), finding_date(r)), reverse=True)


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
saved = saved_reports(mode)
if not saved:
    sched = schedule.status(mode) if schedule.supported() else None
    if sched:
        st.info(f"No {MODE_NAMES[mode]} report yet. Schedule: {schedule.describe(mode, sched)}. The first report "
                "is created and emailed automatically then (sidebar → ⏰ Schedules).")
    else:
        st.warning(f"No {MODE_NAMES[mode]} report yet, and the automatic report is switched off. Turn it on in the "
                   "sidebar under ⏰ Schedules, or create a report below.")
else:
    # Search across all reports of this function; "Open" shows the report below.
    query = st.text_input("🔍 Search in all reports", key=f"search_{mode}",
                          placeholder="e.g. Tokenisation, Agent Trust, World Models")
    if query.strip():
        hits = search_reports(settings.reports_dir, mode, query)
        st.caption(f"{len(hits)} report(s) mention „{md(query.strip())}“" + (" (showing 20)" if len(hits) > 20 else ""))
        for h in hits[:20]:
            with st.container(border=True):
                c1, c2 = st.columns([5, 1])
                c1.markdown(f"**Stichtag {h.stichtag:%d.%m.%Y}** · {h.count} hit(s)  \n"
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
                          format_func=lambda n: f"Stichtag {stichtag(Path(n)):%d.%m.%Y}"
                                                + (" · latest" if n == latest else ""))
    path = Path(choice)
    text = path.read_text(encoding="utf-8")
    csv_file = path.with_name(f"Fundliste_{path.stem}.csv")
    d0, d1, d2 = st.columns(3)
    day = f"{stichtag(path):%d.%m.%Y}"
    d0.download_button(f"⬇️ Report {day} (.html)", report_html(text, mode), file_name=f"{path.stem}.html",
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
st.caption("What TrendScan collected and classified, also since the last report. Filter by period, area, "
           "relevance or text.")
today = date.today()
f1, f2, f3, f4 = st.columns([2, 2, 2, 3])
period = f1.selectbox("Period", list(PERIODS), index=0 if mode == "scouting" else 1)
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
areas = f2.multiselect("Technology area", list(AREAS), format_func=AREAS.get)
relevance = f3.multiselect("Relevance hoch/mittel", ["Finanzmärkte", "Zentralbanken"])
query = f4.text_input("Search title / text")

rows = [r for r in store.radar_inbox() if belongs_to(r, mode, sources_by_id)]
shown = []
for r in rows:
    f = r["radar"] if relation(r) else {}
    if not in_period(r, start, end):
        continue
    if areas and not set(f.get("areas", [])) & set(areas):
        continue
    if relevance and not (("Finanzmärkte" in relevance and f.get("relevance_financial_markets") in ("hoch", "mittel"))
                          or ("Zentralbanken" in relevance and f.get("relevance_central_banks") in ("hoch", "mittel"))):
        continue
    if query and query.lower() not in f"{r['title']} {r['summary'] or ''} {f.get('what_is_new', '')}".lower():
        continue
    shown.append(r)
relevant = strongest_first([r for r in shown if relation(r) not in (None, "none")])
signals = [r for r in relevant if relation(r) in SIGNALS]


def render_all(key: str) -> None:
    labels = {**RELATIONS, "waiting": "⏳ waiting"}
    keep = st.multiselect("Show", list(labels), default=list(labels), format_func=labels.get, key=f"all_{key}")
    wanted_rel = {None if k == "waiting" else k for k in keep}
    render_list(strongest_first([r for r in shown if relation(r) in wanted_rel]), "Nothing matches the filters.")


if mode == "scanning":
    tabs = st.tabs([f"📚 New publications ({len(relevant)})", f"🌱 Possible trend signals ({len(signals)})",
                    f"🗂 All ({len(shown)})"])
    with tabs[0]:
        st.caption("Relevant new publications, grouped by source; 🔁 marks new versions and updates.")
        groups: dict[str, list[dict]] = {}
        def no_key(r):
            no = str(sources_by_id.get(r["source_id"], {}).get("list_no", ""))
            return (0, int(no)) if no.isdigit() else (1, 0)
        for r in sorted(relevant, key=no_key):
            s_ = sources_by_id.get(r["source_id"], {})
            groups.setdefault(f"{s_.get('list_no', '–')} · {s_.get('name', r['source_name'])}", []).append(r)
        if not groups:
            st.caption("No relevant new publications in this period.")
        for name, items in groups.items():
            with st.expander(f"{name} — {len(items)}"):
                render_list(items, "")
    with tabs[1]:
        st.caption("Only really new topics without relation to existing radar trends (🌱). Sub-trends (🌿) and super-trends (🌳) "
                   "are under All. "
                   "Whether it belongs on the radar is the team's decision.")
        render_list(signals, "No new trend signals in this period.")
    with tabs[2]:
        render_all("scanning")
else:
    tabs = st.tabs([f"🌱 Possible trend signals ({len(signals)})", "🧭 By area", f"🗂 All ({len(shown)})"])
    with tabs[0]:
        st.caption("Only really new topics without relation to existing radar trends (🌱); sub-trends (🌿) and super-trends (🌳) "
                   "are under All; "
                   "most novel first. Whether it belongs on the radar is the team's decision.")
        render_list(signals, "No trend candidates in this period.")
    with tabs[1]:
        for key, name in AREAS.items():
            items = [r for r in relevant if key in r["radar"]["areas"]]
            with st.expander(f"{name} — {len(items)}"):
                render_list(items, "Nothing in this area.")
        other = [r for r in relevant if not r["radar"]["areas"]]
        if other:
            with st.expander(f"Other areas — {len(other)}"):
                render_list(other, "")
    with tabs[2]:
        render_all("scouting")
