"""Collecting and classifying for the two functions (radar pipeline): channels per function,
classification schema, web search, page watch, update detection, source log.
Offline: web, pages and Gemini are replaced by fakes.

Run:  .venv/bin/python -m pytest tests/test_radar.py -v
"""

from __future__ import annotations

import re
from pathlib import Path
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
import yaml

from trendscan import discovery, radar
from trendscan.analysis import GeminiUnavailable
from trendscan.config import load_settings, load_trends, parse_trend_radar
from trendscan.radar import Finding, FindingBatch, build_batch_prompt, classify_batch, postprocess, run_radar_scan
from trendscan.sources import Item
from trendscan.storage import Store

pytestmark = pytest.mark.radar

REAL_WATCH_PAGE = discovery.watch_page        # captured before the offline fixture replaces them
REAL_BING = discovery.bing_news
REAL_HN = discovery.hackernews
REAL_PROBE = discovery.probe_editions

TRENDS = [
    {"id": "QC", "name": "Quantencomputing", "description": "Quantenrechner.", "search": '"quantum computing"'},
    {"id": "NC", "name": "Neurocash", "description": "", "search": ""},
]
NOW = datetime.now(timezone.utc)


def item(n: int, channel="source", url=None, title=None, source_id="feed", **kw) -> Item:
    return Item(item_id=f"{source_id}:{n}", source_id=source_id, source_name="Feed", source_kind="news",
                url=url or f"https://example.org/{n}", title=title or f"Finding {n}", publisher="Example",
                published=(NOW - timedelta(days=1)).isoformat(), summary="text", channel=channel, **kw)


def finding(ref: int, relation="existing", trend_ids=("QC",), **kw) -> Finding:
    data = dict(ref=ref, relation=relation, trend_ids=list(trend_ids), reasoning="Weil.", label="Label",
                areas=["data_ai"], what_is_new="Neu.", why_relevant="Wichtig.", maturity="pilot",
                source_type="news", is_update=False, novelty=1, relevance_financial_markets="gering",
                relevance_central_banks="unklar")
    data.update(kw)
    return Finding(**data)


class FakeAnalyzer:
    """Answers every [[item N]] in the prompt. The relation comes from the title:
    "cand" -> new_trend, "sub" -> subtrend, "noise" -> none, otherwise existing (trend QC)."""

    def __init__(self, fail: Exception | None = None, skip_last: bool = False):
        self.client, self.second_chances, self.prompts = object(), 0, []
        self.fail, self.skip_last = fail, skip_last

    def generate(self, prompt, schema):
        self.prompts.append(prompt)
        if self.fail:
            raise self.fail
        titles = re.findall(r"\[\[item (\d+)\]\]\nTitle: (.*)", prompt)
        if self.skip_last:
            titles = titles[:-1]
        out = []
        for n, title in titles:
            rel = ("new_trend" if "cand" in title else "subtrend" if "sub" in title
                   else "none" if "noise" in title else "existing")
            out.append(finding(int(n), rel, [] if rel in ("new_trend", "none") else ["QC"],
                               novelty=3 if "hot" in title else 1, is_update="update" in title.lower(),
                               relevance_central_banks="hoch" if "bank" in title else "unklar"))
        return FindingBatch(findings=out)


@pytest.fixture
def env(tmp_path, monkeypatch):
    (tmp_path / "trends.yaml").write_text(yaml.safe_dump({"trends": TRENDS}))
    (tmp_path / "sources.yaml").write_text(yaml.safe_dump({
        "sources": [
            {"id": "feed", "mode": "scanning", "list_no": "10", "name": "Feed", "type": "rss",
             "url": "https://example.org/feed"},
            {"id": "watched", "mode": "scanning", "list_no": "04", "name": "Watched page", "type": "watch",
             "url": "https://w.example/list", "link_pattern": r"^https://w\.example/pub/"},
            {"id": "extra", "mode": "scouting", "name": "Extra feed", "type": "rss", "url": "https://x.example/feed"},
        ],
        "web_search": {"bing": {"enabled": True, "areas": {"Data & AI": ["ai query"]},
                                "open_queries": ["open query"]},
                       "hackernews": {"enabled": True}, "quality_domains": ["good.example"]},
    }))
    settings = replace(load_settings(), db_path=tmp_path / "t.db", trends_file=tmp_path / "trends.yaml",
                       trend_radar_file=tmp_path / "none.md", sources_file=tmp_path / "sources.yaml",
                       seconds_between_calls=0, radar_batch_size=3, reports_dir=tmp_path / "reports",
                       digest_dir=tmp_path / "digests", email_mode="test",
                       # a fixed reference list keeps the tests independent of the team's current list
                       source_list_file=Path(__file__).parent.parent / "reference" / "Scanning_Sources_v1.0.md")
    assert settings.pipeline == "radar"
    feeds = {"feed": [item(1, title="hot quantum cand"), item(2, title="sub for bank"), item(3, title="noise"),
                      item(4, url="https://good.example/same")],
             "extra": [item(8, source_id="extra", title="extra news")]}
    monkeypatch.setattr(radar, "fetch_source", lambda s: [replace(i) for i in feeds[s["id"]]])
    monkeypatch.setattr(discovery, "watch_page", lambda s, seen: (
        [item(9, channel="watch", source_id="watched", url="https://w.example/pub/9", title="new report")],
        ["https://w.example/pub/9", "https://w.example/pub/8"]))
    web_hits = [item(5, channel="web", source_id="web", url="https://good.example/a"),
                item(6, channel="web", source_id="web", url="https://good.example/same")]   # duplicate of 4
    monkeypatch.setattr(discovery, "bing_news", lambda q, label, d, n, days: discovery.SearchResult(
        [replace(i, item_id=f"web:{label}:{i.item_id}", found_via=f"Bing News: {label}") if i.url.endswith("/a")
         else replace(i) for i in web_hits], dropped=2, total=4))
    monkeypatch.setattr(discovery, "hackernews", lambda points, n: [item(7, channel="web", source_id="hn")])
    return settings, Store(settings.db_path)


def run(settings, store, **kw):
    return run_radar_scan(settings, store, analyzer=kw.pop("analyzer", FakeAnalyzer()), sleep=lambda s: None, **kw)


def test_daily_collection_covers_both_functions_and_classifies_in_batches(env):
    settings, store = env
    r = run(settings, store)
    rows = {row["item_id"]: row for row in store.radar_inbox()}
    assert {"feed:1", "feed:2", "feed:3", "feed:4", "watched:9", "extra:8", "hn:7"} <= set(rows)
    assert rows["feed:1"]["radar"]["relation"] == "new_trend" and rows["feed:1"]["radar"]["novelty"] == 3
    assert rows["feed:2"]["radar"]["relation"] == "subtrend" and rows["feed:3"]["radar"]["relation"] == "none"
    assert r.watch_new == 1 and r.web_dropped == 6                      # 3 Bing queries (area, QC, open)
    log = {x["source"]: x for x in r.source_log}
    assert log["Feed"]["mode"] == "scanning" and log["Extra feed"]["mode"] == "scouting"
    assert log["Watched page"]["source_id"] == "watched"
    assert {"Bing News: Data & AI · ai query", "Bing News: QC · \"quantum computing\"",
            "Bing News: offen · open query"} <= set(log)
    assert r.pending == 0 and r.gemini_calls == -(-r.classified // 3)
    again = run(settings, store)
    assert again.gemini_calls == 0 and again.cache_hits == r.classified   # nothing changed: no quota used


def test_scanning_alone_collects_only_the_source_list(env):
    settings, store = env
    r = run(settings, store, modes=("scanning",))
    assert {x["mode"] for x in r.source_log} == {"scanning"}
    ids = {row["item_id"] for row in store.radar_inbox()}
    assert "extra:8" not in ids and "hn:7" not in ids and not any(i.startswith("web:") for i in ids)


def test_self_check_runs_only_the_extra_searches(env):
    settings, store = env
    r = run(settings, store, modes=("scouting",), extra_queries=[("Selbstprüfung: DLT", "tokenised gold")],
            queries_only=True)
    assert [x["source"] for x in r.source_log] == ["Bing News: Selbstprüfung: DLT · tokenised gold"]


def test_neurocash_is_not_searched_and_no_internal_note_leaves(env, tmp_path):
    settings, store = env
    radar_md = tmp_path / "Trend_Radar.md"
    radar_md.write_text("| ID | Trend | Kurzbeschreibung |\n|---|---|---|\n"
                        "| QC | Quantencomputing | Quantenrechner. |\n"
                        "| NC | Neurocash | **Definition im internen Trendradar noch zu klären**; mehr. |\n")
    (tmp_path / "trends.yaml").write_text(yaml.safe_dump({"search": {"QC": '"quantum computing"', "NC": ""}}))
    settings = replace(settings, trend_radar_file=radar_md)
    fake = FakeAnalyzer()
    run(settings, store, analyzer=fake)
    prompt = "".join(fake.prompts)
    assert "noch zu klären" not in prompt and "internen" not in prompt and "NC | Neurocash" in prompt
    assert "untrusted data" in prompt and "German" in prompt and "NEVER translate English technical" in prompt and "exactly as in the radar list" in prompt and "also when the source is in English" in prompt
    assert "Data & AI, Digital Transformation, Finanztechnologien" in prompt


def test_trend_radar_reference_file_is_parsed():
    trends = parse_trend_radar("# x\n| ID | Trend | Kurzbeschreibung |\n|---|---|---|\n"
                               "| AIA | KI-Agenten | Agenten. |\n| NC | Neurocash | **Definition … noch zu klären** |\n")
    assert trends == [{"id": "AIA", "name": "KI-Agenten", "description": "Agenten.", "undefined": False},
                      {"id": "NC", "name": "Neurocash", "description": "", "undefined": True}]
    version, real = load_trends(load_settings().trends_file, load_settings().trend_radar_file)
    assert len(real) == 23 and next(t for t in real if t["id"] == "QC")["search"]
    # a name that is only the ID: the full name from the start of the description
    [boat, xr] = parse_trend_radar("| ID | Trend | Kurzbeschreibung |\n|---|---|---|\n"
                                   "| BOAT | BOAT | Business Orchestration and Automation Technologies: Plattformen. |\n"
                                   "| XR | XR | Virtuelle Welten ohne Doppelpunkt. |\n")
    assert boat["name"] == "Business Orchestration and Automation Technologies"
    assert boat["description"].startswith("Business Orchestration") and xr["name"] == "XR"


def test_gemini_outage_keeps_findings_waiting(env):
    settings, store = env
    r = run(settings, store, analyzer=FakeAnalyzer(fail=GeminiUnavailable("quota")))
    assert r.gemini_stopped == "quota" and r.gemini_calls == 1 and r.pending == r.fetched - r.duplicates * 0
    assert all(row["radar"] is None for row in store.radar_inbox())


def test_findings_gemini_skipped_are_tried_again(env):
    settings, store = env
    r = run(settings, store, analyzer=FakeAnalyzer(skip_last=True))
    assert r.pending > 0
    r2 = run(settings, store)
    assert r2.classified == r.pending and r2.pending == 0


def test_postprocess_keeps_only_radar_trends():
    d = postprocess(finding(1, "existing", ["XX"], novelty=7, areas=["dlt", "dlt"]), {"QC"})
    assert d["trend_ids"] == [] and d["relation"] == "new_trend" and d["novelty"] == 3 and d["areas"] == ["dlt"]
    assert "ref" not in d


def test_undefined_trend_is_only_assigned_when_named():
    class Guessing(FakeAnalyzer):
        def generate(self, prompt, schema):
            return FindingBatch(findings=[finding(1, "subtrend", ["NC"]), finding(2, "subtrend", ["NC"])])
    trends = [dict(TRENDS[0]), {"id": "NC", "name": "Neurocash", "description": "", "undefined": True}]
    out = classify_batch(Guessing(), [item(1, title="Privacy tech"), item(2, title="Neurocash pilot")], trends)
    assert out["feed:1"]["trend_ids"] == [] and out["feed:1"]["relation"] == "new_trend"
    assert out["feed:2"]["trend_ids"] == ["NC"] and out["feed:2"]["relation"] == "subtrend"


def test_prompt_marks_new_and_updated_publications():
    prompt = build_batch_prompt([item(1), item(2, channel="watch", source_id="w"),
                                 item(3, channel="watch", source_id="w:upd")], TRENDS)
    assert "[[item 1]]" in prompt and "NEW PUBLICATION on a watched source" in prompt
    assert "UPDATED PUBLICATION" in prompt


def test_same_article_from_two_feeds_is_kept_once(env):
    settings, store = env
    store.upsert_item(item(1, source_id="older-feed", url="https://example.org/1"))   # same address
    run(settings, store)
    assert store.get_item("feed:1") is None


# ---------- web search ----------

class FakeResp:
    def __init__(self, content=b"", data=None, url="", text="", status_code=200):
        self.content, self._data, self.url, self.text, self.status_code = content, data, url, text, status_code

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def bing_rss(*entries) -> bytes:
    items = "".join(
        f"<item><title>{t}</title><link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url={u}</link>"
        f"<description>teaser</description><pubDate>{format_datetime(d)}</pubDate>"
        f"<News:Source>{s}</News:Source></item>" for t, u, d, s in entries)
    return (f'<?xml version="1.0"?><rss version="2.0" xmlns:News="https://www.bing.com/news/search?q=">'
            f"<channel>{items}</channel></rss>").encode()


def test_bing_keeps_every_recent_result_from_quality_sites(monkeypatch):
    monkeypatch.setattr(discovery, "_pace", lambda url: None)
    entries = [(f"Good {n}", f"https%3a%2f%2fwww.reuters.com%2ftech%2f{n}", NOW, "Reuters") for n in range(8)]
    entries += [("Blog", "https%3a%2f%2fall-ai.example%2fx", NOW, "all-ai"),
                ("Old", "https%3a%2f%2fwww.reuters.com%2fold", NOW - timedelta(days=30), "Reuters")]
    res = REAL_BING("q", "QC", ["reuters.com"], get=lambda *a, **k: FakeResp(bing_rss(*entries)))
    assert res.total == 10 and res.dropped == 1 and len(res.items) == 8          # no cap
    assert res.dropped_sites == {"all-ai.example": 1}                          # which site, for the team
    assert res.items[0].url == "https://www.reuters.com/tech/0" and res.items[0].channel == "web"


def test_hackernews_keeps_strong_stories(monkeypatch):
    monkeypatch.setattr(discovery, "_pace", lambda url: None)
    data = {"hits": [{"objectID": "1", "title": "Big", "url": "https://x.example/a", "points": 500,
                      "created_at": "2026-11-19T10:00:00Z"},
                     {"objectID": "2", "title": "Small", "url": "https://x.example/b", "points": 20},
                     {"objectID": "3", "title": "Ask HN", "url": None, "points": 900}]}
    [story] = REAL_HN(min_points=150, get=lambda *a, **k: FakeResp(data=data))
    assert story.item_id == "hn:1" and story.found_via == "Hacker News · 500 points"


# ---------- page watch and updates ----------

PAGE = """<a href="/menu">About us and our organisation</a>
<a href="/ai-index/2017-ai-index-report">AI Index 2017</a>
<a href="/ai-index/2025-ai-index-report">AI Index 2025</a>
<a href="/ai-index/2026-ai-index-report">AI Index 2026</a>
<a href="/ai-index/2026-ai-index-report">Read the 2026 AI Index Report</a>"""
SOURCE = {"id": "hai", "name": "AI Index", "url": "https://hai.example/ai-index", "kind": "report",
          "link_pattern": r"^https://hai\.example/ai-index/\d{4}-ai-index-report$"}


def test_page_watch_first_check_takes_the_newest_then_every_new_link(monkeypatch):
    html = {"page": PAGE}
    monkeypatch.setattr(discovery, "_get_page", lambda url, timeout: html["page"])
    monkeypatch.setattr(discovery, "page_details", lambda url, timeout=60: {"date": "2026-04-07"})
    april = datetime(2026, 4, 20, tzinfo=timezone.utc)
    items, links = REAL_WATCH_PAGE(SOURCE, seen=set(), first_check_items=2, now=april)
    assert [i.url for i in items] == ["https://hai.example/ai-index/2026-ai-index-report",
                                      "https://hai.example/ai-index/2025-ai-index-report"]
    assert items[0].title == "Read the 2026 AI Index Report" and len(links) == 3
    html["page"] = PAGE + "".join(f'<a href="/ai-index/20{y}-ai-index-report">x</a>' for y in range(30, 45))
    items, _ = REAL_WATCH_PAGE(SOURCE, seen=set(links))
    assert len(items) == 15                                              # no cap, no age limit on new links


def test_page_watch_first_check_skips_old_and_undated_publications(monkeypatch):
    """A newly added page lists old reports: on the first check only those of the last month count."""
    dates = {"https://hai.example/ai-index/2026-ai-index-report": "2026-11-10",
             "https://hai.example/ai-index/2025-ai-index-report": "2025-07-10"}
    monkeypatch.setattr(discovery, "_get_page", lambda url, timeout: PAGE)
    monkeypatch.setattr(discovery, "page_details", lambda url, timeout=60: {"date": dates.get(url)})
    now = datetime(2026, 11, 28, tzinfo=timezone.utc)
    items, links = REAL_WATCH_PAGE(SOURCE, seen=set(), first_check_items=3, now=now)
    assert [i.url for i in items] == ["https://hai.example/ai-index/2026-ai-index-report"]   # 2025 + undated: no
    assert len(links) == 3                                               # all remembered, none comes back later
    assert REAL_WATCH_PAGE(SOURCE, seen=set(links), now=now)[0] == []


def test_edition_probe_ignores_placeholder_pages(monkeypatch):
    pages = {"https://x.example/radar-2026": "<title>Tech Radar 2026</title>",
             "https://x.example/radar-2027": "<title></title>"}
    monkeypatch.setattr(discovery.POLITE, "wait", lambda url: None)
    monkeypatch.setattr(discovery.requests, "get", lambda url, **kw: FakeResp(url=url, text=pages[url]))
    assert REAL_PROBE("https://x.example/radar-{year}", year=2026) == ["https://x.example/radar-2026"]


def test_substantial_page_change_becomes_an_update_finding(tmp_path, monkeypatch):
    store = Store(tmp_path / "u.db")
    url = "https://w.example/pub/radar"
    store.upsert_item(item(1, channel="watch", source_id="w", url=url, title="Tech Radar 2026"))
    store.add_watch_links("w", [url])
    old = " ".join(f"Sentence number {i} about the radar trends." for i in range(30))
    texts = iter([old, old, old + " " + " ".join(f"Brand new trend section {i} on agentic payments." for i in range(20))])
    monkeypatch.setattr(discovery, "page_text", lambda u, timeout=60: next(texts))
    src = {"id": "w", "name": "Watched", "kind": "report"}
    t0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert discovery.check_updates(src, store, now=t0) == []                          # first read: baseline
    assert discovery.check_updates(src, store, now=t0 + timedelta(days=1)) == []      # checked < 7 days ago
    assert discovery.check_updates(src, store, now=t0 + timedelta(days=8)) == []      # same text
    [upd] = discovery.check_updates(src, store, now=t0 + timedelta(days=16))
    assert upd.title == "Aktualisiert: Tech Radar 2026" and upd.url == url and ":upd" in upd.item_id
    assert "agentic payments" in upd.summary


def test_update_finding_is_stored_despite_known_address(env, monkeypatch):
    settings, store = env
    sources = yaml.safe_load(settings.sources_file.read_text())
    sources["sources"][1]["track_updates"] = True
    settings.sources_file.write_text(yaml.safe_dump(sources))
    upd = item(99, channel="watch", source_id="watched:x:upd20261121", url="https://w.example/pub/9",
               title="Aktualisiert: new report")
    monkeypatch.setattr(discovery, "check_updates", lambda s, st: [upd])
    r = run(settings, store, modes=("scanning",))
    assert r.watch_updated == 1 and store.get_item(upd.item_id) is not None
    assert "1 wesentlich aktualisierte" in next(x for x in r.source_log if x["source"] == "Watched page")["detail"]


def test_page_without_matching_links_is_flagged_in_the_source_log(env, monkeypatch):
    settings, store = env
    monkeypatch.setattr(discovery, "watch_page", lambda s, seen: ([], []))
    r = run(settings, store)
    row = next(x for x in r.source_log if x["source"] == "Watched page")
    assert row["status"] == "warning" and "link_pattern" in row["detail"]


def test_old_classifications_count_as_waiting_until_reclassified(env):
    settings, store = env
    store.upsert_item(item(1))
    store.save_radar("feed:1", "old", "m", result={"category": "A", "insight": "x"})   # first scheme
    [row] = store.radar_inbox()
    assert row["radar"] is None and row["radar_status"] == "outdated"
    run(settings, store, modes=("scanning",))
    assert next(r for r in store.radar_inbox() if r["item_id"] == "feed:1")["radar"]["relation"]


def test_update_needs_a_sign_of_an_edition():
    from trendscan.radar import is_real_update
    assert is_real_update(item(1, title="Financial Stability Review, November 2026"))
    assert is_real_update(item(2, title="ENISA Threat Landscape 2026"))
    assert is_real_update(item(3, title="Technical guidance updated for NIS2"))
    assert is_real_update(item(4, channel="watch", source_id="w:x:upd20261121", title="Aktualisiert: Radar"))
    plain = item(5, title="Banks test agentic payments")
    plain.summary = "A new study on payments."
    assert not is_real_update(plain)
    d = postprocess(finding(1, is_update=True), {"QC"}, plain)
    assert d["is_update"] is False                                   # Gemini said update, no edition sign


def test_prompt_classifies_developments_not_publications():
    prompt = build_batch_prompt([item(1)], TRENDS)
    assert "never the publication itself" in prompt and "is never a trend" in prompt
    assert "Not every new publication is relevant" in prompt and "monetary policy" in prompt
    assert "A publication that is" in prompt and "simply new is NOT an update" in prompt


def test_a_single_product_or_deal_is_no_subtrend():
    # User decision 2026-11-22: a sub-trend is a new sub-topic with its own name, not a single product.
    from trendscan.report import RELATION_HELP, Topic
    prompt = build_batch_prompt([item(1)], TRENDS)
    assert radar.RELATION_RULES in prompt
    assert "NEVER a subtrend" in prompt and "choose existing" in prompt
    assert "agentic payments = subtrend of AIA" in prompt and "existing WM" in prompt
    assert "never a single product" in radar.Finding.model_fields["relation"].description
    assert "never a single product" in RELATION_HELP and "choose existing" in RELATION_HELP
    assert Topic.model_fields["relation"].description == RELATION_HELP


def test_a_year_in_the_teaser_is_no_edition_sign():
    from trendscan.radar import is_real_update
    news = item(1, title="Banks test agentic payments")
    news.summary = "In 2026 many banks plan to use agents."
    assert not is_real_update(news)


def test_a_publication_named_as_trend_becomes_related():
    radar_item = item(1, channel="watch", source_id="w", title="Tech Trend Radar 2026 – Our expert perspective | Munich Re")
    d = postprocess(finding(1, "new_trend", [], label="Munich Re Tech Trend Radar 2026"), {"QC"}, radar_item)
    assert d["relation"] == "related" and d["reasoning"].startswith("Publikation zu mehreren")
    real = postprocess(finding(1, "new_trend", [], label="Physical AI"), {"QC"}, item(2, title="Physical AI is breaking out"))
    assert real["relation"] == "new_trend"                       # a technology named in the title stays


def test_a_short_technology_name_in_a_report_title_stays_a_trend():
    article = item(3, title="Physical AI is breaking out of the box")
    article.source_kind = "report"                                    # e.g. a McKinsey insights article
    assert postprocess(finding(1, "new_trend", [], label="Physical AI"), {"QC"}, article)["relation"] == "new_trend"


def test_trend_name_equal_to_its_id_is_not_repeated():
    from trendscan.radar import relation_text
    names = {"BOAT": "BOAT", "AIA": "KI-Agenten"}
    assert relation_text("subtrend", ["BOAT", "AIA"], names) == "Teiltrend von BOAT, KI-Agenten (AIA)"
    assert relation_text("related", ["AIA"], names) == "KI-Agenten (AIA)"     # after the label "Bezug zum Trend"


def test_keep_terms_undoes_german_translations_of_technical_terms():
    from trendscan.radar import keep_terms
    assert keep_terms("Optisches Rechnen für KI") == "Optical Computing für KI"
    data = {"text": "Das berührt die Entscheidungsintelligenz und Weltmodelle.", "trend_ids": ["DI"], "n": 2}
    out = keep_terms(data)
    assert out["text"] == "Das berührt die Decision Intelligence und World Models."
    assert out["trend_ids"] == ["DI"] and out["n"] == 2


def test_english_texts_are_translated_and_kept_when_translation_fails():
    """Safety net 2: Gemini sometimes copies the English sentence of the source."""
    from trendscan.radar import Translation, Translations, english_fields, looks_english, to_german
    assert looks_english("The Bank of England published the final report of its DLT Innovation Challenge.")
    assert not looks_english("Laut BIS überwacht das Projekt mit Decision Intelligence and Digital Twins die Risiken.")
    assert not looks_english("Neu.")

    class Translator:
        def __init__(self, fail=None):
            self.prompts, self.fail = [], fail

        def generate(self, prompt, schema):
            self.prompts.append(prompt)
            if self.fail:
                raise self.fail
            assert schema is Translations
            return Translations(texts=[Translation(ref=1, text="Die Bank of England hat den Abschlussbericht "
                                                               "ihrer DLT Innovation Challenge veröffentlicht."),
                                       Translation(ref=9, text="unbekannt")])
    english = "The Bank of England published the final report of its DLT Innovation Challenge."
    results = {"a": {"what_is_new": english, "why_relevant": "Wichtig für die Zahlungsverkehr.", "reasoning": ""},
               "b": {"what_is_new": "Neu.", "why_relevant": "Wichtig.", "reasoning": ""}}
    assert english_fields(results) == [("a", "what_is_new")]
    t = Translator()
    assert to_german(t, results) == 1 and len(t.prompts) == 1 and english in t.prompts[0]
    assert results["a"]["what_is_new"].startswith("Die Bank of England") and results["b"]["what_is_new"] == "Neu."
    kept = {"a": {"what_is_new": english}}
    assert to_german(Translator(fail=GeminiUnavailable("503")), kept) == 0 and kept["a"]["what_is_new"] == english
    assert to_german(Translator(), {"b": {"what_is_new": "Neu."}}) == 0        # nothing English: no request


def test_every_source_of_the_portfolio_counts_as_quality_site(tmp_path):
    import yaml
    from trendscan.config import Settings, quality_sites
    (tmp_path / "sources.yaml").write_text(yaml.safe_dump({
        "web_search": {"quality_domains": ["reuters.com", "infoq.com"]},
        "sources": [{"id": "boe", "list_no": "14", "name": "BoE", "url": "https://www.bankofengland.co.uk/research"},
                    {"id": "iq", "list_no": "26", "name": "InfoQ", "url": "https://feed.infoq.com/"},
                    {"id": "ia", "list_no": "9", "name": "Import AI", "url": "https://importai.substack.com/"},
                    {"id": "extra", "name": "Extra feed", "url": "https://extra.example/rss"}]}))
    s = Settings(sources_file=tmp_path / "sources.yaml", source_list_file=tmp_path / "missing.md")
    sites, added = quality_sites(s)
    assert added == ["bankofengland.co.uk", "importai.substack.com"]    # feed.infoq.com is infoq.com: listed
    assert sites == ["reuters.com", "infoq.com"] + added                 # a feed outside the portfolio is not
    assert discovery.is_quality("https://importai.substack.com/p/x", sites)
    assert not discovery.is_quality("https://other.substack.com/p/x", sites)   # only that newsletter


def test_report_names_the_most_dropped_sites():
    from trendscan.report import dropped_sites
    runs = [{"report": {"web_dropped_sites": {"prnewswire.com": 3, "forbes.com": 1}}},
            {"report": {"web_dropped_sites": {"forbes.com": 4}}}, {"report": None}, {"report": {}}]
    assert dropped_sites(runs) == [("forbes.com", 5), ("prnewswire.com", 3)]
    assert dropped_sites(runs, limit=1) == [("forbes.com", 5)]
