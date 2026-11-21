"""TrendScan — app for the two functions. Run with:  streamlit run app.py

A reader: reports arrive on schedule (sidebar → Schedules); the app shows the latest report of the
selected function, older reports, and the findings collected since.
  Quellenscanning  the selected sources (reference/Scanning_Sources_v1.0.md), monthly report
  Trend Scouting   free web search in the five technology areas, weekly report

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
from trendscan.radar import AREAS, MATURITY, MODE_NAMES, RELATIONS, SIGNALS, SOURCE_TYPES, RadarReport, mode_of
from trendscan.report import (FILE_PREFIX, default_period, finding_date, in_period, list_reports, load_sources_all,
                              needs_collection, wants_self_check)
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
               "Also at login, if the last collection is more than 12 hours old.",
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
    return [p for p in list_reports(settings.reports_dir) if p.name.startswith(FILE_PREFIX[mode])]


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
        target = settings.reports_dir / f"{FILE_PREFIX[mode]}_{r_end.isoformat()}.md"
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
                    st.session_state[f"report_{mode}"] = Path(md_path).name     # show the new report
                    st.rerun()
                except ScanBusy:
                    status.update(label="Another scan is running; try again in a few minutes", state="error")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("🔭 TrendScan")
    mode = st.radio("Function", ["scanning", "scouting"], format_func=lambda m: MODE_NAMES[m], horizontal=True)
    st.caption("Selected sources: new publications, versions and updates." if mode == "scanning" else
               "Free web search in Data & AI, Digital Transformation, Finanztechnologien, DLT and Cybersecurity.")

    render_schedules()

    st.divider()
    st.markdown(f"**Gemini model:** `{settings.gemini_model}`  \n**API key:** "
                + ("✅ set" if settings.gemini_configured else "❌ not set — findings stay unclassified"))
    mail = ("test mode (saved, not sent)" if settings.email_mode == "test"
            else f"to {', '.join(settings.email_to) or '⚠️ no recipient set'}")
    st.caption(f"📧 Reports by email: {mail}")
    with st.expander(f"Trend radar ({len(trends)})"):
        for t in trends:
            st.markdown(f"- **{t['id']}** · {t['name']}" + (" · _not defined yet_" if t.get("undefined") else ""))
        st.caption("Reference: reference/Trend_Radar.md (read only). Search terms: config/trends.yaml.")
    with st.expander("Sources" if mode == "scanning" else "Search setup"):
        if mode == "scanning":
            for s in [s for s in all_sources if s.get("mode") == "scanning" and s.get("enabled", True)]:
                st.markdown(f"- {s.get('list_no', '–')} · [{s['name']}]({s['url']})")
            st.caption("Reference: reference/Scanning_Sources_v1.0.md. Technical setup: config/sources.yaml.")
        else:
            bing = web.get("bing") or {}
            st.markdown(f"**Bing News**, last {bing.get('days', 7)} days, {len(web.get('quality_domains') or [])} "
                        "quality sites:  \n" + "".join(f"- {a}: {len(q)} queries\n" for a, q in (bing.get("areas") or {}).items())
                        + f"- radar trends: {sum(1 for t in trends if t.get('search'))} queries\n"
                        + f"- open: {len(bing.get('open_queries', []))} queries")
            st.markdown("**Feeds:** " + ", ".join(s["name"] for s in all_sources
                                                  if s.get("mode") == "scouting" and s.get("enabled", True))
                        + "  \n**Hacker News** top stories")


if settings.pipeline != "radar":
    st.info("TRENDSCAN_PIPELINE is set to 'evidence'. Open the evidence inbox with `streamlit run app_evidence.py`.")
    st.stop()

st.header(f"{'📚' if mode == 'scanning' else '🧭'} {MODE_NAMES[mode]}")
runs = store.recent_runs(20)
running = next((r for r in runs if r["status"] == "running"), None)
if running:
    st.info(f"A {running['trigger']} run has been going since {local_time(running['started_at'])}. "
            "Reload the page later to see its results.")
last = next((r for r in runs if r["status"] != "running" and r["report"] and "source_log" in r["report"]), None)
last_report = report_from_dict(last["report"]) if last else None
if isinstance(last_report, RadarReport) and last_report.gemini_stopped:
    st.warning(f"Gemini paused in the last run: {last_report.gemini_stopped} Waiting findings are classified next time.")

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
        chips = [f"**{RELATIONS[f['relation']]}**"]
        if f["trend_ids"]:
            chips.append(", ".join(f"`{t}` {trend_names.get(t, '')}" for t in f["trend_ids"]))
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
    names = [p.name for p in saved]
    wanted = st.session_state.pop(f"report_{mode}", None)
    choice = st.selectbox("Report", names, index=names.index(wanted) if wanted in names else 0, key=f"pick_{mode}",
                          format_func=lambda n: f"Stichtag {stichtag(Path(n)):%d.%m.%Y}"
                                                + (" · latest" if n == names[0] else ""))
    path = settings.reports_dir / choice
    text = path.read_text(encoding="utf-8")
    csv_file = path.with_name(f"Fundliste_{path.stem}.csv")
    d1, d2, d3 = st.columns([1, 1, 2])
    d1.download_button("⬇️ Report (.md)", text, file_name=path.name, mime="text/markdown", key=f"dl_{mode}",
                       width="stretch")
    if csv_file.exists():
        d2.download_button("⬇️ Finding list (.csv)", csv_file.read_bytes(), file_name=csv_file.name,
                           mime="text/csv", key=f"dlc_{mode}", width="stretch")
    d3.caption(f"File: `{path}`")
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

rows = [r for r in store.radar_inbox() if mode_of(r, sources_by_id) == mode]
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
    tabs = st.tabs([f"📚 New publications ({len(relevant)})", f"🌱 Trend signals ({len(signals)})",
                    f"🗂 All ({len(shown)})"])
    with tabs[0]:
        st.caption("Relevant new publications, grouped by source; 🔁 marks new versions and updates.")
        groups: dict[str, list[dict]] = {}
        for r in sorted(relevant, key=lambda r: str(sources_by_id.get(r["source_id"], {}).get("list_no", "99"))):
            s_ = sources_by_id.get(r["source_id"], {})
            groups.setdefault(f"{s_.get('list_no', '–')} · {s_.get('name', r['source_name'])}", []).append(r)
        if not groups:
            st.caption("No relevant new publications in this period.")
        for name, items in groups.items():
            with st.expander(f"{name} — {len(items)}"):
                render_list(items, "")
    with tabs[1]:
        st.caption("New trends (🌱), subtrends (🌿) and supertrends (🌳) found in the selected sources.")
        render_list(signals, "No new trend signals in this period.")
    with tabs[2]:
        render_all("scanning")
else:
    tabs = st.tabs([f"🌱 Trend candidates ({len(signals)})", "🧭 By area", f"🗂 All ({len(shown)})"])
    with tabs[0]:
        st.caption("New trends (🌱), subtrends (🌿) and supertrends (🌳), most novel first.")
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
