"""Tests for the research file kind (``~/.nirvana/research/<symbol-slug>.md``).

Research files are agent-authored, prose-first markdown docs — one per symbol.
Frontmatter carries symbol (required), conviction, tags, and a metrics list
whose items may hold static values or live bindings.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp directory and reset caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import research

    research._cache.clear()
    research._cache_loaded = False
    research._cache_fingerprint = (0.0, 0)

    yield tmp_path


# ---------------------------------------------------------------------------
# symbol_to_slug
# ---------------------------------------------------------------------------


def test_symbol_to_slug_lowercases():
    from app.lib.files.research import symbol_to_slug

    assert symbol_to_slug("AAPL") == "aapl"


def test_symbol_to_slug_maps_dots_to_hyphens():
    from app.lib.files.research import symbol_to_slug

    assert symbol_to_slug("BRK.B") == "brk-b"


def test_symbol_to_slug_strips_whitespace():
    from app.lib.files.research import symbol_to_slug

    assert symbol_to_slug("  msft ") == "msft"


def test_symbol_to_slug_rejects_unslugable_symbols():
    """Indices (^GSPC) and digit-leading tickers can't be slugs — clear error."""
    from app.lib.files.base import SlugError
    from app.lib.files.research import symbol_to_slug

    with pytest.raises(SlugError):
        symbol_to_slug("^GSPC")
    with pytest.raises(SlugError):
        symbol_to_slug("3M3")
    with pytest.raises(SlugError):
        symbol_to_slug("")


# ---------------------------------------------------------------------------
# save / load round-trip
# ---------------------------------------------------------------------------


META = {
    "symbol": "AAPL",
    "name": "Apple Inc.",
    "conviction": "high",
    "last_updated": "2026-06-11",
    "tags": ["mega-cap", "services-transition"],
    "metrics": [
        {"label": "Services Revenue Growth", "value": "14.2%", "trend": "up"},
        {
            "label": "Gross Margin",
            "binding": {
                "source": "fundamentals",
                "symbol": "AAPL",
                "field": "gross_margin",
            },
        },
    ],
}

BODY = "## Investment Thesis\n\nThe services flywheel compounds.\n\n## Risks\n- Multiple compression\n"


def test_save_and_get_by_symbol_round_trip():
    from app.lib.files import research

    saved = research.save_research("aapl", META, BODY)

    assert saved.symbol == "AAPL"
    assert saved.conviction == "high"
    assert saved.tags == ["mega-cap", "services-transition"]
    assert len(saved.metrics) == 2
    assert "services flywheel" in saved.body

    got = research.get_research_by_symbol("AAPL")
    assert got is not None
    assert got.slug == "aapl"
    assert got.name == "Apple Inc."


def test_get_by_symbol_handles_dotted_symbols():
    from app.lib.files import research

    research.save_research("brk-b", {"symbol": "BRK.B"}, "## Thesis\nValue.\n")

    got = research.get_research_by_symbol("BRK.B")
    assert got is not None
    assert got.slug == "brk-b"


def test_get_by_symbol_missing_returns_none():
    from app.lib.files import research

    assert research.get_research_by_symbol("ZZZZ") is None


def test_save_rejects_slug_symbol_mismatch():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="slug"):
        research.save_research("aapl", {"symbol": "MSFT"}, "body")


def test_save_requires_symbol():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="symbol"):
        research.save_research("aapl", {"name": "Apple"}, "body")


def test_save_rejects_bad_conviction():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="conviction"):
        research.save_research("aapl", {"symbol": "AAPL", "conviction": "yolo"}, "body")


def test_save_rejects_non_list_tags():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="tags"):
        research.save_research("aapl", {"symbol": "AAPL", "tags": "mega-cap"}, "b")


# ---------------------------------------------------------------------------
# metric item validation (shared schema with views' metric_grid)
# ---------------------------------------------------------------------------


def test_metric_requires_label():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="label"):
        research.save_research(
            "aapl",
            {"symbol": "AAPL", "metrics": [{"value": "14%"}]},
            "b",
        )


def test_metric_requires_value_or_binding():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="value.*binding|binding.*value"):
        research.save_research(
            "aapl",
            {"symbol": "AAPL", "metrics": [{"label": "Margin"}]},
            "b",
        )


def test_metric_rejects_bad_trend():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="trend"):
        research.save_research(
            "aapl",
            {
                "symbol": "AAPL",
                "metrics": [{"label": "M", "value": "1", "trend": "sideways"}],
            },
            "b",
        )


def test_metric_rejects_invalid_binding():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="astrology"):
        research.save_research(
            "aapl",
            {
                "symbol": "AAPL",
                "metrics": [
                    {
                        "label": "M",
                        "binding": {"source": "astrology", "symbol": "AAPL"},
                    }
                ],
            },
            "b",
        )


# ---------------------------------------------------------------------------
# raw text, list, delete, cache
# ---------------------------------------------------------------------------


def test_save_text_round_trip():
    from app.lib.files import research

    text = (
        "---\n"
        "symbol: NVDA\n"
        "conviction: medium\n"
        "---\n"
        "## Thesis\nAccelerated computing.\n"
    )
    saved = research.save_research_text("nvda", text)

    assert saved.symbol == "NVDA"
    assert research.read_text("nvda") == text


def test_save_text_rejects_mismatched_symbol():
    from app.lib.files import research
    from app.lib.files.base import FrontmatterError

    text = "---\nsymbol: MSFT\n---\nbody\n"
    with pytest.raises(FrontmatterError, match="slug"):
        research.save_research_text("aapl", text)


def test_list_research_sorted_by_symbol():
    from app.lib.files import research

    research.save_research("msft", {"symbol": "MSFT"}, "b")
    research.save_research("aapl", {"symbol": "AAPL"}, "b")

    symbols = [r.symbol for r in research.list_research()]
    assert symbols == ["AAPL", "MSFT"]


def test_delete_research():
    from app.lib.files import research

    research.save_research("aapl", {"symbol": "AAPL"}, "b")

    assert research.delete_research("aapl") is True
    assert research.get_research_by_symbol("AAPL") is None
    assert research.delete_research("aapl") is False


# ---------------------------------------------------------------------------
# Per-slug cache invalidation (GH #24)
# ---------------------------------------------------------------------------


def test_save_research_does_not_force_full_rescan(monkeypatch):
    """Saving one research doc refreshes just that entry — no full rescan."""
    from app.lib.files import research

    research.save_research("aapl", {"symbol": "AAPL"}, "## Thesis\nA.\n")
    research.list_research()  # warm

    calls = {"n": 0}
    real_scan = research._scan_disk

    def counting_scan():
        calls["n"] += 1
        return real_scan()

    monkeypatch.setattr(research, "_scan_disk", counting_scan)

    research.save_research("msft", {"symbol": "MSFT"}, "## Thesis\nB.\n")
    got = research.get_research("msft")

    assert got is not None and got.symbol == "MSFT"
    assert calls["n"] == 0, "save+get of one slug must not rescan the directory"


def test_save_research_refreshes_only_the_changed_slug():
    from app.lib.files import research

    research.save_research("aapl", {"symbol": "AAPL"}, "## A\nv1\n")
    research.save_research("msft", {"symbol": "MSFT"}, "## B\nv1\n")
    research.list_research()  # warm

    research.save_research("msft", {"symbol": "MSFT", "name": "Microsoft"}, "## B\nv2\n")

    assert research.get_research("msft").name == "Microsoft"
    assert research.get_research("aapl").symbol == "AAPL"


# ---------------------------------------------------------------------------
# Attached artifacts (issue #92 — persist exec artifacts with a research doc)
# ---------------------------------------------------------------------------


def test_attach_assets_copies_bytes_and_returns_manifest(tmp_path):
    from app.lib.files import research

    src = tmp_path / "chart.png"
    src.write_bytes(b"\x89PNGdata")
    manifest = research.attach_assets("aapl", [("chart.png", src, "image")])

    assert manifest == [{"name": "chart.png", "render_hint": "image"}]
    copied = research._assets_dir("aapl") / "chart.png"
    assert copied.read_bytes() == b"\x89PNGdata"


def test_attach_assets_skips_missing_sources(tmp_path):
    from app.lib.files import research

    manifest = research.attach_assets("aapl", [("gone.png", tmp_path / "gone.png", "image")])
    assert manifest == []


def test_resolve_research_asset_returns_copied_path(tmp_path):
    from app.lib.files import research

    src = tmp_path / "out.csv"
    src.write_text("a,b\n1,2\n")
    research.attach_assets("aapl", [("out.csv", src, "table")])

    p = research.resolve_research_asset("aapl", "out.csv")
    assert p is not None and p.read_text() == "a,b\n1,2\n"


def test_resolve_missing_research_asset_is_none():
    from app.lib.files import research

    assert research.resolve_research_asset("aapl", "nope.png") is None


def test_resolve_research_asset_traversal_raises():
    from app.lib.files import research

    with pytest.raises(ValueError):
        research.resolve_research_asset("aapl", "..")


def test_save_research_records_and_exposes_artifacts():
    from app.lib.files import research

    doc = research.save_research(
        "aapl",
        {"symbol": "AAPL", "artifacts": [{"name": "c.png", "render_hint": "image"}]},
        "## Thesis\n",
    )
    assert doc.artifacts == [{"name": "c.png", "render_hint": "image"}]

    reloaded = research.get_research("aapl")
    assert reloaded.artifacts[0]["name"] == "c.png"
    # to_dict carries a fetch url for the frontend.
    d = reloaded.to_dict()
    assert d["artifacts"][0]["url"] == "/api/artifacts/research/aapl/c.png"
