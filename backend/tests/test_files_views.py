"""Tests for the views file kind (``~/.nirvana/views/<slug>.json``).

A view is an agent-composed dashboard: a JSON spec of typed blocks where any
data slot holds either static data or a live binding. ``compute`` is reserved:
accepted on save, never executed.
"""

from __future__ import annotations

import json

import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    """Redirect ~/.nirvana to a fresh temp directory and reset caches."""
    monkeypatch.setenv("HOME", str(tmp_path))

    from app.lib.files import base

    monkeypatch.setattr(base, "NIRVANA_ROOT", tmp_path / ".nirvana")
    (tmp_path / ".nirvana").mkdir()

    from app.lib.files import views

    views._cache.clear()
    views._cache_loaded = False
    views._cache_fingerprint = (0.0, 0)

    yield tmp_path


def _view(**overrides):
    base = {
        "schema_version": 1,
        "title": "Semiconductor Margins",
        "description": "Margin comparison across semis",
        "subjects": ["NVDA", "AMD"],
        "blocks": [
            {"kind": "markdown", "content": "## Why margins matter\nPricing power."},
            {
                "kind": "metric_grid",
                "items": [
                    {"label": "NVDA Gross Margin", "value": "74%", "trend": "up"},
                    {
                        "label": "AMD Gross Margin",
                        "binding": {
                            "source": "fundamentals",
                            "symbol": "AMD",
                            "field": "gross_margin",
                        },
                    },
                ],
            },
            {
                "kind": "chart",
                "binding": {"source": "history", "symbol": "NVDA", "months": 12},
            },
            {"kind": "quote_card", "binding": {"source": "quote", "symbol": "AMD"}},
            {
                "kind": "table",
                "columns": ["Symbol", "Margin"],
                "rows": [["NVDA", "74%"], ["AMD", "52%"]],
            },
        ],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# save / load round-trip
# ---------------------------------------------------------------------------


def test_save_and_get_round_trip():
    from app.lib.files import views

    saved = views.save_view("semis-margins", _view())

    assert saved.title == "Semiconductor Margins"
    assert saved.subjects == ["NVDA", "AMD"]
    assert len(saved.blocks) == 5
    assert saved.schema_version == 1

    got = views.get_view("semis-margins")
    assert got is not None
    assert got.title == "Semiconductor Margins"


def test_schema_version_defaults_to_1():
    from app.lib.files import views

    spec = _view()
    del spec["schema_version"]

    assert views.save_view("v", spec).schema_version == 1


def test_unsupported_schema_version_rejected():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="schema_version"):
        views.save_view("v", _view(schema_version=2))


def test_title_required():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    spec = _view()
    del spec["title"]
    with pytest.raises(FrontmatterError, match="title"):
        views.save_view("v", spec)


def test_blocks_must_be_list():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="blocks"):
        views.save_view("v", _view(blocks="nope"))


def test_subjects_must_be_string_list():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="subjects"):
        views.save_view("v", _view(subjects="NVDA"))


# ---------------------------------------------------------------------------
# per-block validation
# ---------------------------------------------------------------------------


def test_unknown_block_kind_rejected_with_vocabulary():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="markdown"):
        views.save_view("v", _view(blocks=[{"kind": "hologram"}]))


def test_markdown_block_requires_content():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="content"):
        views.save_view("v", _view(blocks=[{"kind": "markdown"}]))


def test_metric_grid_requires_items():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="items"):
        views.save_view("v", _view(blocks=[{"kind": "metric_grid"}]))


def test_metric_grid_items_share_metric_schema():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="label"):
        views.save_view(
            "v",
            _view(blocks=[{"kind": "metric_grid", "items": [{"value": "1"}]}]),
        )


def test_table_requires_binding_xor_static():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    # Neither binding nor static data.
    with pytest.raises(FrontmatterError, match="table"):
        views.save_view("v", _view(blocks=[{"kind": "table"}]))

    # Both binding and static data.
    with pytest.raises(FrontmatterError, match="table"):
        views.save_view(
            "v",
            _view(
                blocks=[
                    {
                        "kind": "table",
                        "binding": {"source": "quote", "symbol": "A"},
                        "columns": ["x"],
                        "rows": [[1]],
                    }
                ]
            ),
        )


def test_chart_requires_binding_xor_series():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="chart"):
        views.save_view("v", _view(blocks=[{"kind": "chart"}]))


def test_quote_card_requires_binding():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="quote_card"):
        views.save_view("v", _view(blocks=[{"kind": "quote_card"}]))


def test_invalid_binding_inside_block_rejected():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="astrology"):
        views.save_view(
            "v",
            _view(
                blocks=[
                    {
                        "kind": "chart",
                        "binding": {"source": "astrology", "symbol": "A"},
                    }
                ]
            ),
        )


def test_compute_block_accepted_but_inert():
    """Reserved for future sandboxed execution: valid on save, never run."""
    from app.lib.files import views

    saved = views.save_view(
        "v", _view(blocks=[{"kind": "compute", "language": "python", "code": "1+1"}])
    )

    assert saved.blocks[0]["kind"] == "compute"


# ---------------------------------------------------------------------------
# workflow field (scheduled agentic runs — epic #86, issue #152)
# ---------------------------------------------------------------------------


def _workflow(**overrides):
    wf = {
        "prompt": "Weekly macro summary: Fed speakers, CPI/PCE, Treasury auctions.",
        "schedule": {
            "type": "recurring",
            "freq": "weekly",
            "day_of_week": "fri",
            "time": "16:15",
        },
        "model": "anthropic/claude-sonnet-4-6",
        "agent_slug": "macro-strategist",
        "skill_slugs": ["yield-curve-read"],
        "custom_instruction_slugs": ["no-hype"],
    }
    wf.update(overrides)
    return wf


def test_workflow_round_trips_and_exposed_in_to_dict():
    from app.lib.files import views

    saved = views.save_view("macro", _view(workflow=_workflow()))

    assert saved.workflow == _workflow()
    assert saved.to_dict()["workflow"] == _workflow()


def test_workflow_optional():
    """A view without a workflow stays valid; to_dict carries workflow=None."""
    from app.lib.files import views

    saved = views.save_view("v", _view())

    assert saved.workflow is None
    assert saved.to_dict()["workflow"] is None


def test_workflow_prompt_only_is_valid():
    from app.lib.files import views

    saved = views.save_view("v", _view(workflow={"prompt": "Do the thing."}))

    assert saved.workflow == {"prompt": "Do the thing."}


def test_workflow_requires_prompt():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="prompt"):
        views.save_view(
            "v",
            _view(
                workflow={
                    "schedule": {"type": "recurring", "freq": "daily", "time": "09:00"}
                }
            ),
        )


def test_workflow_prompt_must_be_nonempty_string():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="prompt"):
        views.save_view("v", _view(workflow={"prompt": "   "}))


def test_workflow_skill_slugs_must_be_string_list():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="skill_slugs"):
        views.save_view("v", _view(workflow=_workflow(skill_slugs="yield-curve-read")))


def test_workflow_model_must_be_string():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="model"):
        views.save_view("v", _view(workflow=_workflow(model=42)))


def test_workflow_rejects_unknown_keys():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="unknown"):
        views.save_view("v", _view(workflow=_workflow(bogus="nope")))


def test_workflow_must_be_object():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="workflow"):
        views.save_view("v", _view(workflow="just a string"))


def test_workflow_recurring_schedules_accepted():
    """Every recurring frequency, with its per-freq required fields, saves."""
    from app.lib.files import views

    valid = [
        {"type": "recurring", "freq": "daily", "time": "07:00"},
        {"type": "recurring", "freq": "weekly", "day_of_week": "mon", "time": "16:15"},
        {"type": "recurring", "freq": "monthly", "day_of_month": 1, "time": "09:30"},
        {
            "type": "recurring",
            "freq": "monthly",
            "day_of_month": "last",
            "time": "16:00",
        },
        {"type": "recurring", "freq": "quarterly", "day_of_month": 5, "time": "10:00"},
        {
            "type": "recurring",
            "freq": "annual",
            "day_of_month": 15,
            "month": 1,
            "time": "08:00",
        },
    ]
    for sched in valid:
        views.save_view("v", _view(workflow=_workflow(schedule=sched)))


def test_workflow_event_schedule_accepted():
    """An event trigger on earnings with an offset saves."""
    from app.lib.files import views

    for when in ("same_day_evening", "next_morning"):
        views.save_view(
            "v",
            _view(
                workflow=_workflow(
                    schedule={"type": "event", "on": "earnings", "when": when}
                )
            ),
        )


def test_schedule_requires_type():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="type"):
        views.save_view("v", _view(workflow=_workflow(schedule={"freq": "daily"})))


def test_schedule_recurring_requires_freq_and_time():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="freq"):
        views.save_view(
            "v",
            _view(workflow=_workflow(schedule={"type": "recurring", "time": "09:00"})),
        )
    with pytest.raises(FrontmatterError, match="time"):
        views.save_view(
            "v",
            _view(workflow=_workflow(schedule={"type": "recurring", "freq": "daily"})),
        )


def test_schedule_weekly_requires_day_of_week():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="day_of_week"):
        views.save_view(
            "v",
            _view(
                workflow=_workflow(
                    schedule={"type": "recurring", "freq": "weekly", "time": "09:00"}
                )
            ),
        )


def test_schedule_monthly_day_of_month_range():
    """day_of_month is 1-28 or 'last' — day 31 would silently skip short months."""
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    for bad in (0, 29, 31, "31", "eom"):
        with pytest.raises(FrontmatterError, match="day_of_month"):
            views.save_view(
                "v",
                _view(
                    workflow=_workflow(
                        schedule={
                            "type": "recurring",
                            "freq": "monthly",
                            "day_of_month": bad,
                            "time": "09:00",
                        }
                    )
                ),
            )


def test_schedule_annual_requires_month():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="month"):
        views.save_view(
            "v",
            _view(
                workflow=_workflow(
                    schedule={
                        "type": "recurring",
                        "freq": "annual",
                        "day_of_month": 15,
                        "time": "09:00",
                    }
                )
            ),
        )


def test_schedule_rejects_unknown_freq():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="freq"):
        views.save_view(
            "v",
            _view(
                workflow=_workflow(
                    schedule={"type": "recurring", "freq": "hourly", "time": "09:00"}
                )
            ),
        )


def test_schedule_rejects_time_out_of_range():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    for bad in ("24:00", "12:60", "9:00", "0900", "noon"):
        with pytest.raises(FrontmatterError, match="time"):
            views.save_view(
                "v",
                _view(
                    workflow=_workflow(
                        schedule={"type": "recurring", "freq": "daily", "time": bad}
                    )
                ),
            )


def test_schedule_event_rejects_unwired_on():
    """`on` accepts any event_type in contract, but only wired ones save now."""
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="on"):
        views.save_view(
            "v",
            _view(
                workflow=_workflow(
                    schedule={
                        "type": "event",
                        "on": "dividends",
                        "when": "next_morning",
                    }
                )
            ),
        )


def test_schedule_event_requires_when():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="when"):
        views.save_view(
            "v",
            _view(workflow=_workflow(schedule={"type": "event", "on": "earnings"})),
        )


def test_schedule_rejects_legacy_market_close():
    """The retired keyword form fails on next save, naming the valid frequencies."""
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="daily.*weekly.*monthly|frequenc"):
        views.save_view("v", _view(workflow=_workflow(schedule="market_close")))


# ---------------------------------------------------------------------------
# Legacy-schedule migration on LOAD (#176 shipped no migration; _scan_disk
# silently drops a view whose schedule is a retired flat string, so the
# workflow vanishes from the dashboard). The load path must upgrade the two
# known keywords in place so old views stay visible; save-time validation
# stays strict (test_schedule_rejects_legacy_market_close above).
# ---------------------------------------------------------------------------


def _write_view_file(slug: str, spec: dict) -> None:
    """Write a view straight to disk, bypassing save_view's validation — as a
    pre-#176 install would have left it."""
    from app.lib.files.base import kind_root

    (kind_root("views") / f"{slug}.json").write_text(json.dumps(spec))
    from app.lib.files import views

    views._cache_loaded = False  # force a rescan on next list


def test_legacy_weekly_schedule_migrated_on_load_not_dropped():
    from app.lib.files import views

    _write_view_file(
        "weekly-recap",
        _view(workflow={"prompt": "Weekly recap.", "schedule": "weekly"}),
    )

    got = {v.slug: v for v in views.list_views()}
    assert "weekly-recap" in got, "legacy-schedule view must not be dropped"
    assert got["weekly-recap"].workflow["schedule"] == {
        "type": "recurring",
        "freq": "weekly",
        "day_of_week": "fri",
        "time": "16:15",
    }


def test_legacy_market_close_schedule_migrated_on_load():
    from app.lib.files import views

    _write_view_file(
        "eod-recap",
        _view(workflow={"prompt": "EOD recap.", "schedule": "market_close"}),
    )

    got = {v.slug: v for v in views.list_views()}
    assert "eod-recap" in got
    assert got["eod-recap"].workflow["schedule"] == {
        "type": "recurring",
        "freq": "daily",
        "time": "16:05",
    }


def test_unknown_legacy_schedule_string_still_dropped():
    """Only the two documented keywords heal; an unknown string is left for the
    validator to reject (view skipped, not silently mis-migrated)."""
    from app.lib.files import views

    _write_view_file(
        "mystery", _view(workflow={"prompt": "x", "schedule": "someday-maybe"})
    )

    assert "mystery" not in {v.slug for v in views.list_views()}


def test_starter_views_all_valid_under_current_schema():
    """Every packaged starter view must load under the current schema, so a
    stale seed (e.g. a retired schedule form) can't ship invisible again."""
    from pathlib import Path

    from app.lib.files.views import _validate_payload

    seed_dir = Path(__file__).resolve().parents[1] / "data/starter_views"
    seeds = sorted(seed_dir.glob("*.json"))
    assert seeds, "expected packaged starter views"
    for f in seeds:
        _validate_payload(f.stem, json.loads(f.read_text()))


def test_recurring_cron_kwargs_quarterly_anchors_and_last():
    """Quarterly anchors to Jan/Apr/Jul/Oct; 'last' passes through as day='last'."""
    from app.lib.files import views

    q = views.recurring_cron_kwargs(
        {
            "type": "recurring",
            "freq": "quarterly",
            "day_of_month": "last",
            "time": "16:30",
        }
    )
    assert q["month"] == "1,4,7,10"
    assert q["day"] == "last"
    assert q["hour"] == 16 and q["minute"] == 30

    daily = views.recurring_cron_kwargs(
        {"type": "recurring", "freq": "daily", "time": "07:05"}
    )
    assert daily == {"hour": 7, "minute": 5}

    weekly = views.recurring_cron_kwargs(
        {"type": "recurring", "freq": "weekly", "day_of_week": "fri", "time": "16:15"}
    )
    assert weekly == {"hour": 16, "minute": 15, "day_of_week": "fri"}

    annual = views.recurring_cron_kwargs(
        {
            "type": "recurring",
            "freq": "annual",
            "day_of_month": 2,
            "month": 3,
            "time": "08:00",
        }
    )
    assert annual == {"hour": 8, "minute": 0, "day": 2, "month": 3}


def test_workflow_tools_shape_validated():
    """workflow.tools is an object with optional 'allow'/'deny' string lists."""
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    views.save_view(
        "v",
        _view(
            workflow=_workflow(
                tools={"allow": ["run_script"], "deny": ["export_report"]}
            )
        ),
    )
    with pytest.raises(FrontmatterError, match="tools"):
        views.save_view("v", _view(workflow=_workflow(tools=["run_script"])))
    with pytest.raises(FrontmatterError, match="tools"):
        views.save_view("v", _view(workflow=_workflow(tools={"allow": [1, 2]})))
    with pytest.raises(FrontmatterError, match="tools"):
        views.save_view("v", _view(workflow=_workflow(tools={"bogus": ["x"]})))


def test_scheduler_carries_no_schedule_literals():
    """The scheduler must not hardcode any schedule option string; it reads the
    option set from views so the two can't drift (issue #176)."""
    import inspect

    from app.lib import scheduler
    from app.lib.files import views

    # The schedule slot vocabulary — types, frequencies, and event offsets — is
    # what the scheduler branches on and must import, not hardcode. (Calendar
    # event_types like "earnings" are a separate concept the post-earnings job
    # #156 legitimately references, so they're not part of this guard.)
    src = inspect.getsource(scheduler)
    literals = (
        *views.SCHEDULE_TYPES,
        *views.SCHEDULE_FREQS,
        *views.SCHEDULE_EVENT_OFFSETS,
    )
    for lit in literals:
        assert f'"{lit}"' not in src and f"'{lit}'" not in src, (
            f"scheduler.py hardcodes schedule literal {lit!r} instead of importing it"
        )


# ---------------------------------------------------------------------------
# binding-slot spec
# ---------------------------------------------------------------------------


def test_binding_slots_for_kind_parses_paths():
    from app.lib.files import views

    assert views.binding_slots_for_kind("metric_grid") == [("items", "binding")]
    assert views.binding_slots_for_kind("quote_card") == [(None, "binding")]


def test_binding_slots_for_kind_empty_for_unbound_or_unknown_kinds():
    from app.lib.files import views

    assert views.binding_slots_for_kind("markdown") == []
    assert views.binding_slots_for_kind("compute") == []
    assert views.binding_slots_for_kind("mystery") == []


def test_binding_spec_covers_every_bound_kind():
    from app.lib.files import views

    assert set(views.BLOCK_BINDING_SLOTS) == {
        "metric_grid",
        "table",
        "chart",
        "quote_card",
    }


# ---------------------------------------------------------------------------
# collect_bindings
# ---------------------------------------------------------------------------


def test_collect_bindings_walks_blocks_in_order():
    from app.lib.files import views

    saved = views.save_view("semis-margins", _view())
    bindings = views.collect_bindings(saved)

    # metric_grid item binding, then chart, then quote_card.
    assert [b["source"] for b in bindings] == ["fundamentals", "history", "quote"]


def test_collect_bindings_skips_compute_blocks():
    from app.lib.files import views

    saved = views.save_view(
        "v",
        _view(
            blocks=[
                {"kind": "compute", "code": "x"},
                {"kind": "quote_card", "binding": {"source": "quote", "symbol": "A"}},
            ]
        ),
    )

    assert len(views.collect_bindings(saved)) == 1


# ---------------------------------------------------------------------------
# raw text, list, delete
# ---------------------------------------------------------------------------


def test_save_text_validates_json():
    from app.lib.files import views
    from app.lib.files.base import FrontmatterError

    with pytest.raises(FrontmatterError, match="JSON"):
        views.save_view_text("v", "{not json")


def test_save_text_round_trip():
    from app.lib.files import views

    text = json.dumps(_view(), indent=2)
    saved = views.save_view_text("semis-margins", text)

    assert saved.title == "Semiconductor Margins"
    assert views.read_text("semis-margins") == text


def test_list_views_sorted_by_title():
    from app.lib.files import views

    views.save_view("zeta", _view(title="Zeta"))
    views.save_view("alpha", _view(title="Alpha"))

    assert [v.title for v in views.list_views()] == ["Alpha", "Zeta"]


def test_delete_view():
    from app.lib.files import views

    views.save_view("v", _view())

    assert views.delete_view("v") is True
    assert views.get_view("v") is None
    assert views.delete_view("v") is False


# ---------------------------------------------------------------------------
# Per-slug cache invalidation (GH #24)
# ---------------------------------------------------------------------------


def test_save_view_does_not_force_full_rescan(monkeypatch):
    """Saving one view refreshes just that entry — no whole-directory rescan."""
    from app.lib.files import views

    # Warm the cache so a baseline scan already happened.
    views.save_view("alpha", _view(title="Alpha"))
    views.list_views()

    calls = {"n": 0}
    real_scan = views._scan_disk

    def counting_scan():
        calls["n"] += 1
        return real_scan()

    monkeypatch.setattr(views, "_scan_disk", counting_scan)

    # Save a second view, then read it back. With per-slug invalidation neither
    # the save nor the get should trigger a full directory rescan.
    views.save_view("beta", _view(title="Beta"))
    got = views.get_view("beta")

    assert got is not None and got.title == "Beta"
    assert calls["n"] == 0, "save+get of one slug must not rescan the directory"


def test_save_view_refreshes_only_the_changed_slug():
    """A re-save updates that slug's cached entry without dropping siblings."""
    from app.lib.files import views

    views.save_view("alpha", _view(title="Alpha"))
    views.save_view("beta", _view(title="Beta v1"))
    views.list_views()  # warm

    views.save_view("beta", _view(title="Beta v2"))

    assert views.get_view("beta").title == "Beta v2"
    assert views.get_view("alpha").title == "Alpha"


def test_delete_view_evicts_only_that_slug(monkeypatch):
    from app.lib.files import views

    views.save_view("alpha", _view(title="Alpha"))
    views.save_view("beta", _view(title="Beta"))
    views.list_views()  # warm

    calls = {"n": 0}
    real_scan = views._scan_disk

    def counting_scan():
        calls["n"] += 1
        return real_scan()

    monkeypatch.setattr(views, "_scan_disk", counting_scan)

    assert views.delete_view("beta") is True
    assert views.get_view("beta") is None
    assert views.get_view("alpha").title == "Alpha"
    assert calls["n"] == 0
