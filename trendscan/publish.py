"""Publishable sections of older reports (download in the app).

Until 2026-11-28 the reports contained texts to publish internally: "Trend News der Woche" (Trend Scouting)
and "Lesetipp des Monats" (Quellenscanning). Both were dropped (user decision 2026-11-28); instead the reports
list finished prompts for Perplexity for everything with 🔥🔥🔥. Older reports still offer their texts.
"""

from __future__ import annotations

import re

NOTE = ("_Textvorschlag zur Veröffentlichung (intern) – vor der Veröffentlichung kurz prüfen: Fakten, Daten, "
        "Namen. KI-gestützt erstellt._")
SECTION = {"scouting": "Trend News der Woche", "scanning": "Lesetipp des Monats"}


def publication_section(markdown: str, mode: str) -> str | None:
    """The publishable section of a saved (older) report; None if it has no text."""
    m = re.search(rf"^## \d+\. {re.escape(SECTION[mode])}\n(.*?)(?=^## |\Z)", markdown, re.S | re.M)
    body = m.group(1) if m else ""
    has_text = NOTE in body                      # the note is only there when at least one text was written
    return f"# {SECTION[mode]}\n{body.rstrip()}\n" if has_text else None
