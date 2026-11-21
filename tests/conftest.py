"""Shared test setup: tests never touch the network.

Tests written for the earlier evidence pipeline run with TRENDSCAN_PIPELINE=evidence.
Tests of the trend-scouting pipeline are marked `@pytest.mark.radar` (or the whole module via
`pytestmark = pytest.mark.radar`) and run with the default, TRENDSCAN_PIPELINE=radar.
"""

import pytest

from trendscan import discovery
from trendscan import scan as scan_module


def pytest_configure(config):
    config.addinivalue_line("markers", "radar: test of the trend-scouting (radar) pipeline")


@pytest.fixture(autouse=True)
def no_network(monkeypatch, request):
    """By default no source reports a revision. Tests that need one replace these again."""
    monkeypatch.setattr(scan_module, "fetch_arxiv_latest", lambda ids, source: [])
    monkeypatch.setattr(scan_module, "pdf_signature", lambda url: None)
    monkeypatch.setenv("TRENDSCAN_PIPELINE", "radar" if request.node.get_closest_marker("radar") else "evidence")

    def offline(*args, **kwargs):
        raise AssertionError("test tried to use the network")
    for name in ("bing_news", "hackernews", "watch_page", "page_details", "probe_editions"):
        monkeypatch.setattr(discovery, name, offline)
