"""Tests for the dedicated SEC EDGAR `filings` composite tool (list, facts, read)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from app.lib.providers.sec_edgar import SECEdgarProvider, _extract_section, _html_to_text


SAMPLE_SUBMISSIONS = {
    "cik": "0000320193",
    "name": "Apple Inc.",
    "filings": {
        "recent": {
            "form": ["8-K", "10-Q", "4", "10-K", "10-Q"],
            "filingDate": ["2026-11-02", "2026-08-01", "2026-07-15", "2025-11-01", "2025-05-02"],
            "reportDate": ["2026-10-30", "2026-06-28", "2026-07-14", "2025-09-27", "2025-03-29"],
            "accessionNumber": [
                "0000320193-26-000101",
                "0000320193-26-000077",
                "0000320193-26-000060",
                "0000320193-25-000106",
                "0000320193-25-000050",
            ],
            "primaryDocument": [
                "a8k-20261030.htm",
                "aapl-20260628.htm",
                "xslF345X05/form4.xml",
                "aapl-20250927.htm",
                "aapl-20250329.htm",
            ],
            "primaryDocDescription": ["8-K", "10-Q", "FORM 4", "10-K", "10-Q"],
        }
    },
}

SAMPLE_COMPANY_FACTS = {
    "cik": 320193,
    "entityName": "Apple Inc.",
    "facts": {
        "us-gaap": {
            "RevenueFromContractWithCustomerExcludingAssessedTax": {
                "units": {
                    "USD": [
                        {
                            "start": "2023-10-01",
                            "end": "2024-09-28",
                            "val": 391035000000,
                            "form": "10-K",
                            "filed": "2024-11-01",
                            "fy": 2024,
                            "fp": "FY",
                        },
                        {
                            "start": "2024-09-29",
                            "end": "2025-09-27",
                            "val": 416000000000,
                            "form": "10-K",
                            "filed": "2025-11-01",
                            "fy": 2025,
                            "fp": "FY",
                        },
                    ]
                }
            },
            "NetCashProvidedByUsedInOperatingActivities": {
                "units": {
                    "USD": [
                        {
                            "start": "2024-09-29",
                            "end": "2025-09-27",
                            "val": 120000000000,
                            "form": "10-K",
                            "filed": "2025-11-01",
                            "fy": 2025,
                            "fp": "FY",
                        }
                    ]
                }
            },
            "PaymentsToAcquirePropertyPlantAndEquipment": {
                "units": {
                    "USD": [
                        {
                            "start": "2024-09-29",
                            "end": "2025-09-27",
                            "val": 10000000000,
                            "form": "10-K",
                            "filed": "2025-11-01",
                            "fy": 2025,
                            "fp": "FY",
                        }
                    ]
                }
            },
        }
    },
}

SAMPLE_FILING_HTML = """
<html>
<head><style>.x { color: red; }</style></head>
<body>
<p>Table of Contents</p>
<p>Item 1A. Risk Factors ... 14</p>
<p>Item 7. Management's Discussion ... 30</p>
<h2>Item 1A. Risk Factors</h2>
<p>Global supply chain disruptions and tariff changes could materially adversely affect our gross margins and product availability.</p>
<p>We also face intense competition in every product category.</p>
<h2>Item 1B. Unresolved Staff Comments</h2>
<p>None.</p>
<h2>Item 7. Management's Discussion and Analysis</h2>
<p>Net sales increased 6.4% year over year driven by Services expansion.</p>
</body>
</html>
"""


def _mock_resp(payload=None, text=""):
    r = MagicMock()
    r.raise_for_status = MagicMock()
    r.json.return_value = payload
    r.text = text
    return r


class TestSECEdgarFilingsProvider:
    def test_list_filings_filters_forms_and_builds_archive_urls(self):
        provider = SECEdgarProvider()
        provider._cik_cache["AAPL"] = "0000320193"

        with patch("httpx.get", return_value=_mock_resp(SAMPLE_SUBMISSIONS)):
            rows = provider.list_filings("AAPL", forms=["10-K", "10-Q"], limit=5)

        assert len(rows) == 3
        assert [r["form"] for r in rows] == ["10-Q", "10-K", "10-Q"]
        assert rows[1]["filing_date"] == "2025-11-01"
        assert (
            rows[1]["url"]
            == "https://www.sec.gov/Archives/edgar/data/320193/000032019325000106/aapl-20250927.htm"
        )

    def test_get_company_facts_extracts_standardized_metrics_and_fcf(self):
        provider = SECEdgarProvider()
        provider._cik_cache["AAPL"] = "0000320193"

        with patch("httpx.get", return_value=_mock_resp(SAMPLE_COMPANY_FACTS)):
            facts = provider.get_company_facts("AAPL", years=5, period="annual")

        assert facts["symbol"] == "AAPL"
        assert facts["entity_name"] == "Apple Inc."
        rows = facts["rows"]
        rev_rows = [r for r in rows if r["metric"] == "revenue"]
        assert len(rev_rows) == 2
        assert rev_rows[-1]["value"] == 416000000000
        assert rev_rows[-1]["filed"] == "2025-11-01"
        fcf_rows = [r for r in rows if r["metric"] == "free_cash_flow"]
        assert len(fcf_rows) == 1
        assert fcf_rows[0]["value"] == 110000000000

    def test_html_to_text_and_section_extraction_skips_toc(self):
        text = _html_to_text(SAMPLE_FILING_HTML)
        assert "color: red" not in text
        section, found = _extract_section(text, "Item 1A", max_chars=2000)
        assert found is True
        assert "Global supply chain disruptions" in section
        assert "Net sales increased" not in section

    def test_read_filing_fetches_latest_form_and_slices_section(self):
        provider = SECEdgarProvider()
        provider._cik_cache["AAPL"] = "0000320193"

        def fake_get(url, **kwargs):
            if "submissions" in url:
                return _mock_resp(SAMPLE_SUBMISSIONS)
            return _mock_resp(text=SAMPLE_FILING_HTML)

        with patch("httpx.get", side_effect=fake_get):
            doc = provider.read_filing("AAPL", form="10-K", section="Item 1A")

        assert doc["form"] == "10-K"
        assert doc["filing_date"] == "2025-11-01"
        assert doc["section_found"] is True
        assert "Global supply chain disruptions" in doc["text"]


class TestFilingsBuiltinTool:
    def test_filings_registered_as_read_composite_and_available_to_subagents(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        from app.lib.agent.delegate_task import read_only_registry
        from app.lib.agent.permissions import effective_classification
        from app.lib.agent.prompts import TOOL_PROSE
        from app.lib.agent.tool_protocol import ToolClassification

        reg = build_builtin_registry()
        tool = reg.get("filings")
        assert tool is not None
        for op in ("list", "facts", "read"):
            assert effective_classification(tool, {"operation": op}) == ToolClassification.READ
        sub = read_only_registry().get("filings")
        assert sub is not None and sub.classification == ToolClassification.READ
        assert "filings" in TOOL_PROSE

    @pytest.mark.asyncio
    async def test_filings_tool_dispatches_list_facts_read_with_envelopes(self):
        from app.lib.agent.builtin_tools import build_builtin_registry
        from app.lib.agent.tool_executor import execute_tool
        from app.lib.agent.tool_protocol import ToolContext

        reg = build_builtin_registry()
        tool = reg.get("filings")
        ctx = ToolContext(db=None, user_id=1, conversation_id=401)

        with (
            patch(
                "app.lib.market_data.get_sec_filings",
                return_value={
                    "data": {"symbol": "AAPL", "filings": [{"form": "10-K", "filing_date": "2025-11-01"}]},
                    "meta": {"symbol": "AAPL", "source": "sec_edgar", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 21600, "is_stale": False},
                },
            ),
            patch(
                "app.lib.market_data.get_sec_xbrl_facts",
                return_value={
                    "data": {"symbol": "AAPL", "entity_name": "Apple Inc.", "rows": [{"metric": "revenue", "value": 416e9, "end": "2025-09-27", "form": "10-K", "filed": "2025-11-01"}]},
                    "meta": {"symbol": "AAPL", "source": "sec_edgar", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 86400, "is_stale": False},
                },
            ),
            patch(
                "app.lib.market_data.read_sec_filing",
                return_value={
                    "data": {"symbol": "AAPL", "form": "10-K", "filing_date": "2025-11-01", "section": "Item 1A", "section_found": True, "text": "Supply chain risk."},
                    "meta": {"symbol": "AAPL", "source": "sec_edgar", "as_of": "2026-12-18T00:00:00+00:00", "ttl_seconds": 86400, "is_stale": False},
                },
            ),
        ):
            r_list = await execute_tool(tool, {"operation": "list", "symbol": "AAPL"}, ctx)
            assert not r_list.is_error
            assert r_list.output["data"]["filings"][0]["form"] == "10-K"

            r_facts = await execute_tool(tool, {"operation": "facts", "symbol": "AAPL"}, ctx)
            assert not r_facts.is_error
            assert r_facts.output["data"]["rows"][0]["metric"] == "revenue"

            r_read = await execute_tool(
                tool, {"operation": "read", "symbol": "AAPL", "form": "10-K", "section": "Item 1A"}, ctx
            )
            assert not r_read.is_error
            assert "Supply chain risk" in r_read.output["data"]["text"]
