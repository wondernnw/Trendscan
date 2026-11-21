"""Evidence inbox (app_evidence.py): opening one item from an email digest link (…/?item=<id>).

Run:  .venv/bin/python -m pytest tests/test_app_focus.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from trendscan.storage import Store

from test_digest import add, analysis

APP = str(Path(__file__).parent.parent / "app_evidence.py")   # the earlier evidence inbox


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    monkeypatch.setenv("TRENDSCAN_DB_PATH", str(tmp_path / "app.db"))
    store = Store(tmp_path / "app.db")
    for n in (1, 2, 3):
        add(store, n, analysis(signal=n == 1))
    return store


def titles(at):
    return [m.value for m in at.markdown if m.value.startswith("#### ")]


def test_link_from_the_email_shows_just_that_item(inbox):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["item"] = "t:2"
    at.run()
    assert not at.exception
    assert len(titles(at)) == 1 and "Item 2" in titles(at)[0]
    assert any("Showing one item from the email digest" in i.value for i in at.info)

    next(b for b in at.button if b.label == "Show the whole inbox").click()
    at.run()
    assert len(titles(at)) == 3


def test_unknown_item_falls_back_to_the_whole_inbox(inbox):
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["item"] = "gone:9"
    at.run()
    assert len(titles(at)) == 3
    assert any("not in this inbox" in w.value for w in at.warning)
