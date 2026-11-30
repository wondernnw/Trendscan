"""Prompts for Perplexity (Hot Topics / Hot Publikationen) and the download of publishable texts of older
reports (Trend News, Lesetipp; both dropped 2026-11-28).

Run:  .venv/bin/python -m pytest tests/test_publish.py -v
"""

from __future__ import annotations

from datetime import date

import pytest

from trendscan.html_report import _body_html
from trendscan.publish import NOTE, publication_section
from trendscan.report import Selection, _prompt_section, perplexity_prompt, scanning_prompt, topic_novelty

pytestmark = pytest.mark.radar


def row(n, publisher, novelty=1, url=None):
    return {"item_id": f"web:{n}", "title": f"Story {n}", "publisher": publisher, "source_name": "Feed",
            "url": url or f"https://news.example/{n}", "summary": f"Teaser {n}.", "published": f"2026-11-2{n % 7}T09:00",
            "first_seen": "2026-11-26T09:00", "channel": "web",
            "radar": {"novelty": novelty, "what_is_new": f"Fakt {n}.", "why_relevant": f"Grund {n}.",
                      "relation": "subtrend", "trend_ids": ["AIA"], "maturity": "pilot", "source_type": "report"}}


def topic(title, refs, facts="", **kw):
    return {"title": title, "refs": list(refs), "facts": facts, "evidence": "", "maturity": "Pilot",
            "assessment": "Wichtig.", "relation": "existing", "trend_ids": ["AIA"], "deepen": "", **kw}


@pytest.fixture
def sel():
    rows = [row(1, "Heise"), row(2, "Reuters", novelty=3), row(3, "Heise"), row(6, "The Verge")]
    s = Selection("scouting", date(2026, 11, 21), date(2026, 11, 27), rows, rows, [])
    s.refs = {r["item_id"]: n for n, r in zip((1, 2, 3, 6), rows)}
    return s


def test_hot_means_three_fires_from_the_findings_of_a_topic(sel):
    assert topic_novelty(topic("Mit Reuters", [1], facts="laut [2]"), sel) == 3        # cited findings count
    assert topic_novelty(topic("Ohne", [1, 3]), sel) == 1
    assert topic_novelty(topic("Leer", []), sel) == 1


def test_hot_topic_prompt_is_finished_and_the_user_marks_the_purpose(sel):
    t = topic("Tokenisierung & Settlement", [6, 2, 1], facts="Pilot gestartet [6] [99], laut [2] produktiv.",
              assessment="Wichtig für Zentralbanken [1].", deepen="Was heißt das für TARGET [2]?")
    prompt = perplexity_prompt(t, sel, {"AIA": "KI-Agenten"})
    for box in ("[ ] Deep Dive", "[ ] Trend News", "[ ] Blogbeitrag"):
        assert box in prompt
    assert "Thema: Tokenisierung & Settlement (21.11.2026 – 27.11.2026)" in prompt
    assert "Bezug zum Trendradar: Entwicklung in KI-Agenten (AIA)" in prompt
    # the report's numbers become the prompt's own source list (newest first); unknown numbers are dropped
    assert "Bekannt: Pilot gestartet [1], laut [2] produktiv." in prompt and "[99]" not in prompt
    assert "[1] The Verge, 26.11.2026: Story 6\n    https://news.example/6" in prompt     # link on its own line
    assert "Leitfrage für den Deep Dive: Was heißt das für TARGET [2]?" in prompt
    assert "Quellen zur Orientierung – recherchiere selbst weiter" in prompt           # Perplexity researches itself
    assert "einer Zentralbank" in prompt                  # no institution named
    assert len(prompt.splitlines()) <= 25 and "REGELN" not in prompt                     # compact (user wish)


def test_hot_publication_prompt_offers_deep_dive_and_lesetipp_only(sel):
    prompt = scanning_prompt(sel.rows[1], sel, {"AIA": "KI-Agenten"})
    assert "[ ] Deep Dive" in prompt and "[ ] Lesetipp" in prompt
    assert "Trend News" not in prompt and "Blog" not in prompt            # those are for topics (scouting)
    assert "Publikation: Story 2\nHerausgeber: Reuters, 22.11.2026\nLink:\n    https://news.example/2" in prompt
    assert "Worum es geht: Fakt 2." in prompt and "Lies die folgende Publikation" in prompt
    assert "Bezug zum Trendradar: Teiltrend von KI-Agenten (AIA)" in prompt
    assert "recherchiere selbst weiter" in prompt
    assert len(prompt.splitlines()) <= 15


def test_prompts_are_listed_folded_and_shown_as_code(sel):
    md = "\n".join(_prompt_section("## 3. Hot Topics – Prompts für Perplexity",
                                   [("A & B", "Du unterstützt das Technology Trend & Innovation Management.")],
                                   "Intro.", "_Keine._"))
    assert md.startswith("## 3. Hot Topics – Prompts für Perplexity\n\n_Intro._")
    assert "<summary>Prompt für Perplexity: A & B</summary>" in md and "```text" in md
    page = _body_html(md)
    assert "<pre><code" in page and "Technology Trend &amp; Innovation Management" in page     # escaped once
    assert "_Keine._" in "\n".join(_prompt_section("## 3. X", [], "Intro.", "_Keine._"))


def test_the_app_download_contains_only_the_publishable_section_of_older_reports():
    news = "## 3. Trend News der Woche\n\n" + NOTE + "\n\n### Agenten gehen in Produktion\n\nText.\n"
    report = "# Bericht\n\n## 2. Trends\n\nx\n\n" + news + "\n## 4. Buzzwords\n\ny\n"
    section = publication_section(report, "scouting")
    assert section.startswith("# Trend News der Woche\n") and "### Agenten gehen in Produktion" in section
    assert "Buzzwords" not in section and "## 2. Trends" not in section
    empty = "## 3. Trend News der Woche\n\n_Diese Woche kein Thema … – keine Trend News._\n"
    assert publication_section(empty, "scouting") is None and publication_section("# x", "scanning") is None


def test_notable_findings_outside_every_topic_are_listed_only_hot_ones():
    from trendscan.report import _notable, notable_rest
    rows = [row(1, "Heise", novelty=2), row(2, "Reuters", novelty=3), row(3, "Heise", novelty=2),
            row(4, "Wired", novelty=1), row(5, "FT", novelty=3), row(6, "The Verge", novelty=2)]
    s = Selection("scouting", date(2026, 11, 21), date(2026, 11, 27), rows, rows, [])
    s.refs = {r["item_id"]: n for n, r in enumerate(rows, 1)}
    syn = {"executive_summary": "Wichtig ist [6].",
           "topics": [topic("A", [2], facts="laut [3]", assessment="Siehe [4].")]}
    rest = notable_rest(syn, s)
    # 🔥🔥🔥 only (1 is 🔥🔥); cited by the topic (2) is out
    assert [s.refs[r["item_id"]] for r in rest] == [5]
    md = "\n".join(_notable(rest, s, {"AIA": "KI-Agenten"}))
    assert md.startswith("### Weitere bemerkenswerte Funde (1)") and "<summary>1 Fund anzeigen</summary>" in md
    assert "- 🔥🔥🔥 [\\[5\\]](https://news.example/5) [Story 5](https://news.example/5) — FT" in md
    assert "Fakt 5. _(Teiltrend von KI-Agenten (AIA))_" in md
    assert _notable([], s, {}) == []
