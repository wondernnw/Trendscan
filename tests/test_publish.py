"""Trend News der Woche (Trend Scouting) and Lesetipp des Monats (Quellenscanning).

Run:  .venv/bin/python -m pytest tests/test_publish.py -v
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from trendscan import publish
from trendscan.analysis import GeminiUnavailable
from trendscan.documents import Document
from trendscan.publish import (NOTE, Review, TrendNews, news_candidates, publication_section, render_news,
                               render_reviews, write_news, write_reviews)
from trendscan.report import Selection

pytestmark = pytest.mark.radar
NOW = datetime(2026, 11, 27, 12, 0).astimezone()


def row(n, publisher, novelty=1, url=None):
    return {"item_id": f"web:{n}", "title": f"Story {n}", "publisher": publisher, "source_name": "Feed",
            "url": url or f"https://news.example/{n}", "summary": f"Teaser {n}.", "published": f"2026-11-2{n % 7}T09:00",
            "first_seen": "2026-11-26T09:00", "channel": "web",
            "radar": {"novelty": novelty, "what_is_new": f"Fakt {n}."}}


def topic(title, refs, maturity="Pilot", facts=""):
    return {"title": title, "refs": list(refs), "facts": facts, "evidence": "", "maturity": maturity,
            "assessment": "Wichtig.", "relation": "existing", "trend_ids": ["AIA"]}


@pytest.fixture
def week():
    rows = [row(1, "Heise"), row(2, "Reuters", novelty=3), row(3, "Heise"), row(4, "Example"), row(5, "Example"),
            row(6, "The Verge")]
    sel = Selection("scouting", date(2026, 11, 21), date(2026, 11, 27), rows, rows, [])
    sel.refs = {r["item_id"]: n for n, r in enumerate(rows, 1)}
    syn = {"topics": [topic("Nur eine Quelle", [3]),
                      topic("Zweimal derselbe Herausgeber", [4, 5]),
                      topic("World Models", [1, 2], maturity="Forschung"),
                      topic("AI Agents im Einsatz", [1], facts="Laut [6] und [2] produktiv.",
                            maturity="produktive Anwendung")]}
    return sel, syn


class NewsWriter:
    def __init__(self, fail=None):
        self.fail, self.prompts = fail, []

    def generate(self, prompt, schema):
        self.prompts.append(prompt)
        if self.fail:
            raise self.fail
        assert schema is TrendNews
        piece = dict(headline="Agenten gehen in Produktion", teaser="Erste Banken setzen AI Agents ein.",
                     what="Zwei Anbieter melden den produktiven Einsatz.", why="Das zeigt einen Reifeschritt.",
                     context="Teil des Trends KI-Agenten; produktive Anwendung.")
        return TrendNews(pieces=[dict(piece, topic=1), dict(piece, topic=1), dict(piece, topic=9),
                                 dict(piece, topic=2, headline="World Models in der Forschung")])


def test_only_topics_with_two_different_publishers_qualify_strongest_first(week):
    sel, syn = week
    titles = [t["title"] for t, _ in news_candidates(syn, sel)]
    # citations in the facts count as sources too; same publisher twice is one source
    assert titles == ["AI Agents im Einsatz", "World Models"]      # 3 publishers before 2
    _, rows = news_candidates(syn, sel)[0]
    assert {r["publisher"] for r in rows} == {"Heise", "Reuters", "The Verge"}


def test_trend_news_are_written_once_per_topic_with_sources_from_the_findings(week):
    sel, syn = week
    writer = NewsWriter()
    pieces, problem = write_news(writer, syn, sel)
    assert problem == "" and [p["headline"] for p in pieces] == ["Agenten gehen in Produktion",
                                                                 "World Models in der Forschung"]
    prompt = writer.prompts[0]
    assert "[[topic T1]] AI Agents im Einsatz" in prompt and "[[topic T2]] World Models" in prompt
    assert "Nur eine Quelle" not in prompt and "Never copy sentences" in prompt and "laut Hersteller" in prompt
    md = "\n".join(render_news(pieces, problem, syn, NOW))
    assert md.startswith("## 3. Trend News der Woche") and NOTE in md
    assert "### Agenten gehen in Produktion" in md and "_Erste Banken setzen AI Agents ein._" in md
    assert "[Reuters, 22.11.2026](https://news.example/2)" in md and "Stand: 27.11.2026_" in md


def test_at_most_five_sources_different_publishers_first():
    rows = [row(1, "InfoQ"), row(2, "InfoQ"), row(3, "InfoQ"), row(4, "Heise"), row(5, "Heise"),
            row(6, "Reuters"), row(7, "The Verge"), row(8, "Wired")]
    line = publish._sources_line(rows)
    shown = [p.split(",")[0].strip("[") for p in line.split(" · ")[:5]]
    assert shown == ["InfoQ", "Heise", "Reuters", "The Verge", "Wired"]
    assert line.endswith("+ 3 weitere (siehe Quellenverzeichnis)")
    assert "weitere" not in publish._sources_line(rows[:5])


def test_without_a_qualifying_topic_or_without_gemini_the_section_says_so(week):
    sel, syn = week
    alone = {"topics": syn["topics"][:2]}
    assert write_news(NewsWriter(), alone, sel) == ([], "")
    assert "keine Trend News" in "\n".join(render_news([], "", alone, NOW))
    pieces, problem = write_news(NewsWriter(fail=GeminiUnavailable("503")), syn, sel)
    assert pieces == [] and "503" in problem
    assert "Nicht verfügbar: Gemini konnte die Texte nicht schreiben" in "\n".join(render_news(pieces, problem, syn, NOW))


class ReviewWriter:
    def __init__(self):
        self.prompts = []

    def generate(self, prompt, schema):
        self.prompts.append(prompt)
        assert schema is Review
        return Review(about="Ein Radar zu Agentic AI.", key_points=["Eins.", "Zwei.", "Drei.", "Vier."],
                      new="Neu ist Kapitel 3.", context="Betrifft KI-Agenten.", limits="Beratersicht.",
                      audience="Für das Trendteam.")


def test_lesetipp_is_written_from_the_full_text_and_never_from_a_teaser():
    readable, blocked = row(1, "McKinsey"), row(2, "WEF")
    texts = {"web:1": Document("ok", pages=["Seite eins.", "Seite zwei."])}
    fetch = lambda item: texts.get(item.item_id, Document("blocked", "robots.txt"))
    writer = ReviewWriter()
    reviews = write_reviews(writer, [readable, blocked], lambda i: type("I", (), {"item_id": i})(), fetch)
    assert len(writer.prompts) == 1                                     # no Gemini call without full text
    assert "FULL TEXT (first 2 pages)" in writer.prompts[0] and "[[page 1]]\nSeite eins." in writer.prompts[0]
    md = "\n".join(render_reviews(reviews, {"assessments": []}, True))
    assert md.startswith("## 3. Lesetipp des Monats") and NOTE in md
    assert "### Story 1" in md and "[Zur Publikation](https://news.example/1)" in md
    assert "**Kernaussagen:**\n\n- Eins.\n- Zwei.\n- Drei.\n" in md and "Vier." not in md    # exactly three
    assert "_Grundlage: erste 2 Seiten des Volltexts._" in md
    assert "### Story 2" in md and "Keine Review: kein Volltext lesbar (robots.txt)" in md


def test_no_lesenswert_publication_no_lesetipp():
    assert "kein Lesetipp" in "\n".join(render_reviews([], {"assessments": []}, False))


def test_the_app_download_contains_only_the_publishable_section(week):
    sel, syn = week
    pieces, _ = write_news(NewsWriter(), syn, sel)
    report = "# Bericht\n\n## 2. Trends\n\nx\n\n" + "\n".join(render_news(pieces, "", syn, NOW)) + "\n## 4. Buzzwords\n\ny\n"
    section = publication_section(report, "scouting")
    assert section.startswith("# Trend News der Woche\n") and "### Agenten gehen in Produktion" in section
    assert "Buzzwords" not in section and "## 2. Trends" not in section
    empty = "## 3. Trend News der Woche\n\n_Diese Woche kein Thema … – keine Trend News._\n"
    assert publication_section(empty, "scouting") is None and publication_section("# x", "scanning") is None
