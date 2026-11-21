"""Full text from web pages (no PDF) and polite fetching (robots.txt, crawl-delay). Offline tests.

Run:  .venv/bin/python -m pytest tests/test_webtext.py -v
"""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

from trendscan import documents
from trendscan import scan as scan_module
from trendscan.analysis import GeminiAnalyzer
from trendscan.config import load_settings
from trendscan.documents import (BlockedByRobots, Document, Politeness, fetch_document, paged_text,
                                 split_passages, text_fragment_link, web_document)
from trendscan.sources import Item
from trendscan.storage import Store

ARTICLE_HTML = """<html><head><title>Decoding the cyber-AI nexus</title></head><body>
<nav><a href="/">Home</a> <a href="/press">Press</a> Cookie settings</nav>
<main><article>
<h1>Decoding the cyber-AI nexus</h1>
<p><strong>The rapid evolution of artificial intelligence is reshaping the cyber-threat landscape.</strong>
This special feature explores the interplay between AI and cybersecurity for euro area banks.</p>
<h2>1 Introduction</h2>
<p>Highly capable and agentic AI systems are increasing the scale, speed and sophistication of attacks.
Defenders in banks face higher costs and depend on a few third-party providers.</p>
<h4>Chart B.1</h4>
<p>Chart B.1 shows reported cyber incidents at significant institutions between 2020 and 2026.</p>
<h2>2 Policy considerations</h2>
<p>Supervisors should improve governance of AI agents and address emerging systemic vulnerabilities.
Banks need to test their incident response against AI-enabled attack scenarios.</p>
</article></main>
<footer>© European Central Bank · Privacy statement · Legal notice</footer>
</body></html>"""


# ---------- passages ----------

def test_article_is_split_at_section_headings_and_cleaned():
    doc = web_document("https://www.ecb.europa.eu/x.html", ARTICLE_HTML)
    assert (doc.status, doc.kind, doc.pdf_url) == ("ok", "web", None)
    text = "\n".join(doc.pages)
    assert "Cookie settings" not in text and "Privacy statement" not in text   # menus and footer removed
    assert "**" not in text and "#" not in text                                 # Markdown symbols removed
    assert doc.labels[1:] == ["1 Introduction", "2 Policy considerations"]
    intro = doc.pages[1]
    assert "agentic AI systems" in intro and "Chart B.1" in intro               # chart label stays in its section


def test_long_section_is_split_at_paragraph_boundaries():
    paragraphs = [f"Paragraph {n}. " + "Central banks study artificial intelligence. " * 20 for n in range(10)]
    markdown = "## Findings\n\n" + "\n\n".join(paragraphs)
    passages, labels = split_passages(markdown, size=2000)
    assert len(passages) > 3 and set(labels) == {"Findings"}
    assert all(len(p) <= 2000 + 1000 for p in passages)
    assert all(p.split(". ")[0].startswith(("Findings", "Paragraph")) for p in passages)   # never cut mid-paragraph


def test_page_with_almost_no_article_text_is_flagged():
    doc = web_document("https://x.org/a", "<html><body><nav>Home</nav><p>Short notice.</p></body></html>")
    assert doc.status == "no_text" and "no readable article text" in doc.detail


def test_passage_markers_show_the_section_heading():
    text, sent = paged_text(["First passage.", "Second passage."], 1000, labels=["", "1 Introduction"])
    assert "[[passage 1]]" in text and "[[passage 2 | section: 1 Introduction]]" in text and sent == 2


# ---------- fetching ----------

def test_source_page_is_fetched_once_for_pdf_search_and_article_text(monkeypatch):
    calls = []

    def fake_get(url, max_bytes, timeout_s):
        calls.append(url)
        return ARTICLE_HTML.encode()
    monkeypatch.setattr(documents, "_get", fake_get)
    item = Item("ecb:1", "ecb", "ECB", "report", "https://www.ecb.europa.eu/x.html", "Decoding", "ECB")
    doc = fetch_document(item)
    assert doc.kind == "web" and doc.status == "ok"
    assert calls == ["https://www.ecb.europa.eu/x.html"]


def test_pdf_is_still_preferred_when_the_page_links_one(monkeypatch):
    html = '<html><body><p>Summary.</p><a href="https://x.org/report.pdf">PDF</a></body></html>'
    monkeypatch.setattr(documents, "_get", lambda url, max_bytes, timeout_s:
                        html.encode() if url.endswith("/report") else b"not a pdf")
    doc = fetch_document(Item("x:1", "x", "X", "report", "https://x.org/report", "R", "X"))
    assert doc.pdf_url == "https://x.org/report.pdf" and doc.kind == "pdf"   # PDF path taken


def fake_robots(monkeypatch, status: int, text: str = ""):
    fetched = []

    def get(url, headers, timeout):
        fetched.append((url, headers["User-Agent"]))
        if status == 0:
            raise documents.requests.ConnectionError("down")
        return SimpleNamespace(status_code=status, text=text)
    monkeypatch.setattr(documents.requests, "get", get)
    return fetched


def test_robots_txt_is_read_with_our_name_and_respected(monkeypatch):
    fetched = fake_robots(monkeypatch, 200, "User-agent: *\nDisallow: /private/\n")
    polite = Politeness(clock=lambda: 0, sleep=lambda s: None)
    assert polite.allowed("https://x.org/public/a.html")
    assert not polite.allowed("https://x.org/private/a.pdf")
    assert fetched == [("https://x.org/robots.txt", documents.USER_AGENT)]   # once per site, our own name
    with pytest.raises(BlockedByRobots):
        polite.wait("https://x.org/private/a.pdf")


@pytest.mark.parametrize("status, allowed", [(404, True), (403, True), (503, False), (0, False)])
def test_missing_robots_allows_but_a_site_error_does_not(monkeypatch, status, allowed):
    fake_robots(monkeypatch, status)
    assert Politeness().allowed("https://x.org/a.html") is allowed


def test_requests_to_one_site_keep_its_crawl_delay(monkeypatch):
    fake_robots(monkeypatch, 200, "User-agent: *\nCrawl-delay: 15\n")
    now, slept = [100.0], []
    polite = Politeness(clock=lambda: now[0], sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s)))
    polite.wait("https://arxiv.org/pdf/1")
    now[0] += 2
    polite.wait("https://arxiv.org/pdf/2")          # 2 s later: wait the remaining 13 s
    polite.wait("https://other.org/a")              # another site: no wait (its robots also says 15, first visit)
    assert slept == [13.0]


def test_blocked_page_is_flagged_not_fetched(monkeypatch):
    def blocked(url, max_bytes, timeout_s):
        raise BlockedByRobots(url)
    monkeypatch.setattr(documents, "_get", blocked)
    doc = fetch_document(Item("x:1", "x", "X", "report", "https://x.org/a", "A", "X"))
    assert doc.status == "blocked" and "robots.txt" in doc.detail


def test_text_fragment_link_points_at_the_quote():
    short = text_fragment_link("https://x.org/a", "Cyber-risk is rising, fast.")
    assert short.startswith("https://x.org/a#:~:text=") and "%2D" in short and "%2C" in short
    assert unquote(short.split("=", 1)[1]) == "Cyber-risk is rising, fast."
    long = text_fragment_link("https://x.org/a", "one two three four five six seven eight nine ten")
    assert long.endswith("text=one%20two%20three%20four,seven%20eight%20nine%20ten")


# ---------- scan ----------

BASE = {
    "what_happened": "ECB article.", "assessment": "Relevant.", "trend_matches": [],
    "emerging_signal": {"is_signal": False, "signal_name": "", "why_watch": "", "evidence_needed": ""},
    "central_bank_relevance": "Cyber.", "next_step": "Read.", "evidence_gaps": [],
}


class Fake:
    def __init__(self):
        self.prompts = {"abstract": [], "fulltext": []}

    def create(self, **kwargs):
        props = kwargs["response_format"]["schema"]["properties"]
        if "evidence" in props:
            self.prompts["fulltext"].append(kwargs["input"])
            evidence = [{"claim": "Agentic AI scales attacks.", "page": 2, "locator_type": "figure",
                         "locator": "Chart B.1",
                         "quote": "Highly capable and agentic AI systems are increasing the scale, speed and "
                                  "sophistication of attacks."}]
            return SimpleNamespace(output_text=json.dumps(BASE | {"evidence": evidence}))
        self.prompts["abstract"].append(kwargs["input"])
        return SimpleNamespace(output_text=json.dumps(BASE | {"supporting_quote": "x"}))


def ecb_item(n=1, kind="report", source="ecb") -> Item:
    return Item(f"{source}:{n}", source, source.upper(), kind, f"https://www.ecb.europa.eu/{n}.html",
                f"Article {n}", "ECB", published="2026-11-16T00:00:00+00:00", summary="AI and cyber risk.")


@pytest.fixture
def env(tmp_path, monkeypatch):
    settings = replace(load_settings(), db_path=tmp_path / "t.db", seconds_between_calls=0)
    state = {"sources": [{"id": "ecb", "name": "ECB", "type": "rss", "url": "x"}], "items": [ecb_item()],
             "doc": web_document("https://www.ecb.europa.eu/1.html", ARTICLE_HTML), "fetched": []}
    monkeypatch.setattr(scan_module, "load_sources", lambda _: state["sources"])
    monkeypatch.setattr(scan_module, "fetch_source", lambda src: [i for i in state["items"] if i.source_id == src["id"]])

    def fake_fetch(item, max_mb, timeout_s):
        state["fetched"].append(item.item_id)
        return state["doc"]
    monkeypatch.setattr(scan_module, "fetch_document", fake_fetch)
    return settings, Store(settings.db_path), state


def run(settings, store, fake):
    analyzer = GeminiAnalyzer(None, settings.gemini_model, client=SimpleNamespace(interactions=fake))
    return scan_module.run_scan(settings, store, analyzer=analyzer, sleep=lambda s: None)


def test_web_article_gets_full_text_analysis_with_checked_passage_evidence(env):
    settings, store, _ = env
    fake = Fake()
    r = run(settings, store, fake)
    assert (r.docs_fetched, r.fulltext_calls) == (1, 1) and fake.prompts["abstract"] == []
    prompt = fake.prompts["fulltext"][0]
    assert "numbered passages" in prompt and "[[passage 2 | section: 1 Introduction]]" in prompt

    result = store.get_analysis("ecb:1")["result"]
    [ev] = result["evidence"]
    assert (ev["status"], ev["page"], ev["locator_found"]) == ("verified", 2, True)   # quote and chart label
    assert result["coverage"]["unit"] == "passage"
    assert result["analysed_text"].startswith("full article text from the web page, passages 1–")
    row = store.inbox()[0]
    assert row["doc_kind"] == "web" and store.get_document("ecb:1").labels[1] == "1 Introduction"
    assert store.get_versions("ecb:1") == []          # web pages are not version-tracked

    r2 = run(settings, store, fake)                   # rescan: reuse
    assert r2.gemini_calls == 0 and len(fake.prompts["fulltext"]) == 1


def test_items_stored_as_no_pdf_are_read_once_as_web_pages(env):
    settings, store, state = env
    store.upsert_item(ecb_item())
    store.save_document("ecb:1", "https://www.ecb.europa.eu/1.html",
                        Document("no_pdf", "no PDF link found on the source page"), 1)
    store.save_analysis("ecb:1", "old-key", "m", result=BASE | {"supporting_quote": "x", "quote_verified": False,
                                                               "analysed_text": "feed abstract"})
    fake = Fake()
    r = run(settings, store, fake)
    assert state["fetched"] == ["ecb:1"] and r.fulltext_calls == 1
    assert store.get_analysis("ecb:1")["result"]["coverage"]["unit"] == "passage"

    state["doc"] = Document("no_text", "no PDF link and no readable article text on the source page")
    store.save_document("ecb:1", "https://www.ecb.europa.eu/1.html", state["doc"], 1)
    run(settings, store, fake)
    run(settings, store, fake)
    assert state["fetched"] == ["ecb:1"]              # "no_text" is a final answer: not fetched again


def test_fulltext_false_source_is_never_fetched_and_news_can_opt_in(env):
    settings, store, state = env
    state["sources"] = [{"id": "mit", "name": "MIT", "type": "rss", "url": "x", "fulltext": False},
                        {"id": "blog", "name": "Blog", "type": "rss", "url": "x", "fulltext": True}]
    state["items"] = [ecb_item(1, "news", "mit"), ecb_item(2, "news", "blog")]
    fake = Fake()
    r = run(settings, store, fake)
    assert state["fetched"] == ["blog:2"]             # MIT: feed teaser only; blog: opted in
    assert (r.fulltext_calls, len(fake.prompts["abstract"])) == (1, 1)


@pytest.mark.parametrize("locator, found", [
    ("Chart B.1", True), ("Chart A", True), ("Figure 3", True),   # exact label, or word + number
    ("Chart C", False), ("Table 9", False),                       # really not there
])
def test_figure_and_chart_labels_are_checked_against_the_text(locator, found):
    from trendscan.documents import locator_on_page
    text = "Chart A shows adoption. Chart B.1 shows incidents. Fig. 3: costs over time."
    assert locator_on_page("table" if "Table" in locator else "figure", locator, text) is found


def test_feed_and_api_requests_to_one_site_keep_three_seconds_apart(monkeypatch):
    from trendscan import sources
    monkeypatch.setattr(sources, "_last_request", {})
    slept = []
    sources._pace("https://export.arxiv.org/api/query?search_query=x", sleep=slept.append)
    sources._pace("https://export.arxiv.org/api/query?id_list=y", sleep=slept.append)   # right after
    sources._pace("https://www.bis.org/doclist/x.rss", sleep=slept.append)              # other site
    assert len(slept) == 1 and 2.5 < slept[0] <= 3
