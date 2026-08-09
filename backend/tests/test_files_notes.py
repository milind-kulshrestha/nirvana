"""Unified notes data model — research folds into views (#222, epic #217).

Covers the additive ``View`` schema (``tags``/``conviction``/``artifacts``), the
``research_to_view`` compose, dual-read of legacy ``research/*.md`` as composed
notes, migrate-on-write (a ``save_view`` supersedes a same-slug ``.md``), and
``search_views`` (substring query over title+subjects+tags, exact subject/tag
membership filters, AND'd). The existing ``test_files_views.py`` /
``test_files_research.py`` stay untouched as the "handlers unchanged" regression.
"""

from __future__ import annotations

import json

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp dir and reset BOTH kind caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import research, views

    for mod in (research, views):
        mod._cache.clear()
        mod._cache_loaded = False
        mod._cache_fingerprint = (0.0, 0)

    yield tmp_path


def _note(**overrides):
    """A minimal valid view *note* (a view with no workflow)."""
    spec = {
        "schema_version": 1,
        "title": "AI Datacenter Capex",
        "subjects": ["NVDA", "AI infra"],
        "tags": ["capex", "semis"],
        "conviction": "high",
        "blocks": [{"kind": "markdown", "content": "## Thesis\nBuildout."}],
    }
    spec.update(overrides)
    return spec


def _save_research(slug="nvda", *, body="## Thesis\nAccelerated computing.\n", **meta):
    """Persist a legacy research doc via the real loader and return it."""
    from app.lib.files import research

    full = {
        "symbol": "NVDA",
        "name": "NVIDIA Corp.",
        "conviction": "high",
        "tags": ["semis", "ai"],
        "metrics": [{"label": "Gross Margin", "value": "74%", "trend": "up"}],
        "artifacts": [{"name": "c.png", "render_hint": "image"}],
    }
    full.update(meta)
    return research.save_research(slug, full, body)


# ---------------------------------------------------------------------------
# AC1 — View schema extension: tags / conviction / artifacts (optional)
# ---------------------------------------------------------------------------


def test_view_round_trips_tags_conviction_artifacts():
    from app.lib.files import views

    saved = views.save_view(
        "ai-capex", _note(artifacts=[{"name": "chart.png", "render_hint": "image"}])
    )

    assert saved.tags == ["capex", "semis"]
    assert saved.conviction == "high"
    assert saved.artifacts == [{"name": "chart.png", "render_hint": "image"}]

    d = saved.to_dict()
    assert d["tags"] == ["capex", "semis"]
    assert d["conviction"] == "high"
    assert d["artifacts"][0]["name"] == "chart.png"

    got = views.get_view("ai-capex")
    assert got.tags == ["capex", "semis"] and got.conviction == "high"


def test_view_new_fields_optional():
    from app.lib.files import views

    spec = _note()
    for k in ("tags", "conviction", "artifacts"):
        spec.pop(k, None)

    saved = views.save_view("bare", spec)

    assert saved.tags == []
    assert saved.conviction is None
    assert saved.artifacts == []
    assert saved.to_dict()["tags"] == []


def test_view_summary_carries_new_fields_but_not_blocks():
    from app.lib.files import views

    s = views.save_view("ai-capex", _note()).summary()

    assert "blocks" not in s
    assert s["tags"] == ["capex", "semis"]
    assert s["conviction"] == "high"


def test_view_rejects_bad_conviction():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="conviction"):
        views.save_view("v", _note(conviction="yolo"))


def test_view_rejects_non_list_tags():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="tags"):
        views.save_view("v", _note(tags="capex"))


def test_view_rejects_malformed_artifacts():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="artifacts"):
        views.save_view("v", _note(artifacts=[{"render_hint": "image"}]))  # no name


# ---------------------------------------------------------------------------
# AC2 — a theme note (no symbol) saves and loads
# ---------------------------------------------------------------------------


def test_theme_note_without_symbol_saves_and_loads():
    from app.lib.files import views

    views.save_view(
        "ai-infra",
        _note(title="AI Infra", subjects=["AI infra"], tags=[], conviction=None),
    )

    got = views.get_view("ai-infra")
    assert got is not None and got.title == "AI Infra"
    assert got.subjects == ["AI infra"]


# ---------------------------------------------------------------------------
# AC3/AC4 — research_to_view compose (maps fields; omits empty blocks)
# ---------------------------------------------------------------------------


def test_research_to_view_maps_all_fields():
    from app.lib.files import views

    v = views.research_to_view(_save_research())

    assert v["title"] == "NVIDIA Corp."
    assert v["subjects"] == ["NVDA"]
    assert v["slug"] == "nvda"
    assert v["conviction"] == "high"
    assert v["tags"] == ["semis", "ai"]
    assert v["artifacts"] == [{"name": "c.png", "render_hint": "image"}]

    kinds = [b["kind"] for b in v["blocks"]]
    assert kinds == ["markdown", "metric_grid"]
    md = next(b for b in v["blocks"] if b["kind"] == "markdown")
    assert "Accelerated computing" in md["content"]
    grid = next(b for b in v["blocks"] if b["kind"] == "metric_grid")
    assert grid["items"][0]["label"] == "Gross Margin"

    # the composed dict must itself be a valid view payload
    views._validate_payload("nvda", v)


def test_research_to_view_falls_back_to_symbol_for_title():
    from app.lib.files import views

    v = views.research_to_view(_save_research(name=None))
    assert v["title"] == "NVDA"


def test_research_to_view_omits_empty_markdown_and_metric_grid():
    from app.lib.files import views

    v = views.research_to_view(_save_research(name="Bare", body="", metrics=[]))

    assert v["blocks"] == []
    views._validate_payload("nvda", v)  # empty blocks list is valid


# ---------------------------------------------------------------------------
# AC5 — dual-read legacy research/*.md as composed notes; .json wins collision
# ---------------------------------------------------------------------------


def test_legacy_research_md_surfaces_as_view_note():
    from app.lib.files import views

    _save_research(name="NVIDIA", conviction="high", tags=["semis"])

    got = views.get_view("nvda")
    assert got is not None
    assert got.title == "NVIDIA"
    assert got.subjects == ["NVDA"]
    assert got.conviction == "high"
    assert got.tags == ["semis"]
    assert "nvda" in {v.slug for v in views.list_views()}


def test_dual_read_json_wins_on_slug_collision():
    from app.lib.files import views
    from app.lib.files.base import kind_root

    # Both files present on disk simultaneously (bypass save_view's migrate).
    (kind_root("research") / "nvda.md").write_text(
        "---\nsymbol: NVDA\nname: LEGACY\n---\n## X\nold.\n"
    )
    (kind_root("views") / "nvda.json").write_text(
        json.dumps(_note(title="CANONICAL JSON", subjects=["NVDA"]))
    )
    views._cache_loaded = False

    assert views.get_view("nvda").title == "CANONICAL JSON"


# ---------------------------------------------------------------------------
# AC6 — migrate-on-write: save_view supersedes a same-slug research/<slug>.md
# ---------------------------------------------------------------------------


def test_save_view_supersedes_legacy_md():
    from app.lib.files import research, views
    from app.lib.files.base import kind_root

    md = kind_root("research") / "nvda.md"
    md.write_text("---\nsymbol: NVDA\nname: LEGACY\n---\n## X\nold.\n")

    views.save_view("nvda", _note(title="New", subjects=["NVDA"]))

    assert not md.exists(), "migrate-on-write must drop the legacy .md"
    assert research.get_research("nvda") is None


def test_save_view_without_legacy_md_is_noop_on_research():
    from app.lib.files import views

    views.save_view("fresh", _note(subjects=["AAPL"]))
    assert views.get_view("fresh") is not None


# ---------------------------------------------------------------------------
# AC7 — the views cache fingerprint spans research/ too (dual-read stays fresh)
# ---------------------------------------------------------------------------


def test_views_cache_picks_up_new_legacy_note():
    from app.lib.files import views

    assert views.get_view("nvda") is None  # warm the cache cold

    _save_research(name="NVIDIA")

    got = views.get_view("nvda")
    assert got is not None and got.title == "NVIDIA", (
        "views cache must rescan when research/ gains a file"
    )


def test_views_cache_reflects_legacy_note_deletion():
    from app.lib.files import research, views

    _save_research(name="NVIDIA")
    assert views.get_view("nvda") is not None

    research.delete_research("nvda")

    assert views.get_view("nvda") is None, "views cache must drop a removed legacy note"


# ---------------------------------------------------------------------------
# AC8 — search_views: substring query (title+subjects+tags) + exact filters, AND'd
# ---------------------------------------------------------------------------


def test_search_empty_query_returns_all_as_summaries():
    from app.lib.files import views

    views.save_view("a", _note(title="Alpha", subjects=["NVDA"], tags=["ai"]))
    views.save_view("b", _note(title="Beta", subjects=["AAPL"], tags=["consumer"]))

    results = views.search_views("")
    assert {r["slug"] for r in results} == {"a", "b"}
    assert all("blocks" not in r for r in results)


def test_search_query_is_substring_over_title_subjects_tags():
    from app.lib.files import views

    views.save_view(
        "a", _note(title="Datacenter Capex", subjects=["NVDA"], tags=["semis"])
    )
    views.save_view("b", _note(title="Consumer", subjects=["AAPL"], tags=["retail"]))

    assert {r["slug"] for r in views.search_views("capex")} == {"a"}  # title
    assert {r["slug"] for r in views.search_views("nvda")} == {"a"}  # subject (ci)
    assert {r["slug"] for r in views.search_views("SEMIS")} == {"a"}  # tag (ci)
    assert {r["slug"] for r in views.search_views("zzz")} == set()


def test_search_subjects_filter_is_exact_membership_not_substring():
    from app.lib.files import views

    views.save_view("a", _note(title="A", subjects=["AI infra"], tags=[]))
    views.save_view("b", _note(title="B", subjects=["AI"], tags=[]))

    # 'AI' must NOT match 'AI infra' — exact (case-insensitive) membership.
    assert {r["slug"] for r in views.search_views("", subjects=["AI"])} == {"b"}
    assert {r["slug"] for r in views.search_views("", subjects=["ai infra"])} == {"a"}


def test_search_tags_filter_is_exact_membership():
    from app.lib.files import views

    views.save_view("a", _note(title="A", subjects=["X"], tags=["capex"]))
    views.save_view("b", _note(title="B", subjects=["Y"], tags=["capital"]))

    assert {r["slug"] for r in views.search_views("", tags=["capex"])} == {"a"}


def test_search_conditions_are_anded():
    from app.lib.files import views

    views.save_view("a", _note(title="Capex A", subjects=["NVDA"], tags=["semis"]))
    views.save_view("b", _note(title="Capex B", subjects=["AAPL"], tags=["semis"]))

    # query matches both; the subjects filter narrows to NVDA.
    assert {r["slug"] for r in views.search_views("capex", subjects=["NVDA"])} == {"a"}


def test_search_multi_value_subjects_is_or_within_the_param():
    from app.lib.files import views

    views.save_view("a", _note(title="A", subjects=["NVDA"], tags=[]))
    views.save_view("b", _note(title="B", subjects=["AMD"], tags=[]))
    views.save_view("c", _note(title="C", subjects=["AAPL"], tags=[]))

    got = {r["slug"] for r in views.search_views("", subjects=["NVDA", "AMD"])}
    assert got == {"a", "b"}
