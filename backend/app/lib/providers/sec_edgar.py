"""SEC EDGAR provider — Form 4 insider trading, filings list/read, and XBRL facts.

Returns raw protocol shapes; envelope wrapping is the orchestrator's
responsibility (`app.lib.market_data`).
"""
from __future__ import annotations

from html.parser import HTMLParser
import logging
import re
import xml.etree.ElementTree as ET

import httpx

from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
    SymbolNotFoundError,
)

logger = logging.getLogger(__name__)

_SEC_HEADERS = {"User-Agent": "Nirvana/1.0 (contact@nirvana.app)"}

# Transaction codes: P=Purchase, S=Sale, M=Exercise, F=Tax withholding,
# G=Gift, A=Grant/Award. Only P/S surface as buy/sell.
_BUY_CODES = {"P"}
_SELL_CODES = {"S"}

_DEFAULT_FILING_FORMS = ("10-K", "10-Q", "8-K")

# Canonical financial metrics mapped to ordered US-GAAP XBRL concept fallbacks.
# For each metric, the first concept present in companyfacts is preferred;
# multiple concepts are merged cleanly when a filer renamed its tag over time.
_XBRL_METRIC_CONCEPTS: dict[str, tuple[tuple[str, ...], str]] = {
    "revenue": (
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
            "SalesRevenueGoodsNet",
        ),
        "USD",
    ),
    "gross_profit": (("GrossProfit",), "USD"),
    "operating_income": (("OperatingIncomeLoss",), "USD"),
    "net_income": (("NetIncomeLoss", "ProfitLoss"), "USD"),
    "eps_diluted": (("EarningsPerShareDiluted",), "USD/shares"),
    "operating_cash_flow": (
        ("NetCashProvidedByUsedInOperatingActivities",),
        "USD",
    ),
    "capex": (
        (
            "PaymentsToAcquirePropertyPlantAndEquipment",
            "PaymentsToAcquireProductiveAssets",
        ),
        "USD",
    ),
    "cash": (
        (
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        ),
        "USD",
    ),
    "long_term_debt": (
        ("LongTermDebtNoncurrent", "LongTermDebt", "LongTermDebtAndCapitalLeaseObligations"),
        "USD",
    ),
    "shares_outstanding": (
        (
            "WeightedAverageNumberOfDilutedSharesOutstanding",
            "CommonStockSharesOutstanding",
        ),
        "shares",
    ),
}


class _FilingHTMLStripper(HTMLParser):
    """Minimal stdlib HTML-to-text converter for SEC filings."""

    _SKIP_TAGS = frozenset({"script", "style", "head", "title", "ix:header", "ix:hidden"})
    _BLOCK_TAGS = frozenset(
        {"p", "div", "tr", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "table"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        low = tag.lower()
        if low in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and low in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0 and low in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        raw = raw.replace("\xa0", " ")
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        cleaned = "\n".join(ln for ln in lines if ln)
        return re.sub(r"\n{3,}", "\n\n", cleaned)


def _html_to_text(html: str) -> str:
    """Convert SEC HTML filing markup into clean, readable plain text."""
    parser = _FilingHTMLStripper()
    parser.feed(html)
    parser.close()
    return parser.get_text()


def _extract_section(text: str, section: str, max_chars: int = 40_000) -> tuple[str, bool]:
    """Extract a named section (e.g. 'Item 1A', 'Item 7') from cleaned filing text.

    Prefers substantive body headings over Table-of-Contents lines (which end
    with a trailing page number or are immediately followed by another Item).
    Stops at the next top-level ``Item <N>`` heading when slicing an Item.
    """
    target = section.strip()
    if not target:
        return text[:max_chars], False

    escaped = re.escape(target).replace(r"\ ", r"\s+")
    pattern = re.compile(rf"(?im)^[^\n]{{0,8}}{escaped}\b[^\n]*$")
    matches = list(pattern.finditer(text))
    if not matches:
        # Fallback: substring search anywhere
        fallback = re.search(escaped, text, re.IGNORECASE)
        if not fallback:
            return text[:max_chars], False
        start = fallback.start()
        return text[start : start + max_chars], True

    def _looks_like_toc(m: re.Match[str]) -> bool:
        line = m.group(0).strip()
        # TOC rows commonly end in a page number ("Item 1A. Risk Factors ... 14")
        if re.search(r"(\.{2,}|\s)\d{1,3}$", line):
            return True
        # Or the very next non-empty line is another Item heading
        after = text[m.end() : m.end() + 120].lstrip()
        if re.match(r"(?i)^item\s+\d+[a-z]?\b", after):
            return True
        return False

    chosen = next((m for m in matches if not _looks_like_toc(m)), matches[-1])
    start = chosen.start()
    end = min(len(text), start + max_chars)

    # If the user requested an "Item X" section, trim at the next distinct Item heading
    item_match = re.match(r"(?i)^item\s+(\d+[a-z]?)", target)
    if item_match:
        this_item = item_match.group(1).lower()
        next_item_re = re.compile(r"(?im)^item\s+(\d+[a-z]?)\s*[\.\-:\s]")
        for nm in next_item_re.finditer(text, pos=chosen.end()):
            if nm.group(1).lower() != this_item and nm.start() - start > 80:
                end = min(end, nm.start())
                break

    return text[start:end].strip(), True


class SECEdgarProvider:
    """Filings provider backed by SEC EDGAR's public submissions API.

    Form 4 (insider transactions) is the only filing type exposed in v1.
    """

    name = "sec_edgar"

    def __init__(self, timeout_s: float = 10.0):
        self.timeout_s = timeout_s
        # ticker -> zero-padded CIK; populated lazily on first lookup.
        self._cik_cache: dict[str, str] = {}

    # ------------------------------------------------------------------
    # FilingsProvider
    # ------------------------------------------------------------------

    def get_insider_trading(self, symbol: str) -> list[dict]:
        symbol = symbol.upper()
        try:
            return self._fetch_insider_trades(symbol)
        except (ProviderError, ProviderTimeoutError):
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"SEC EDGAR timeout for {symbol}") from exc
        except Exception as exc:
            raise ProviderError(f"SEC EDGAR error for {symbol}: {exc}") from exc

    def list_filings(
        self,
        symbol: str,
        forms: list[str] | tuple[str, ...] | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """List recent SEC filings (10-K, 10-Q, 8-K, etc.) with Archive URLs."""
        sym = symbol.upper()
        try:
            cik = self._get_cik(sym)
            if not cik:
                raise SymbolNotFoundError(f"No SEC CIK found for {sym}")
            data = self._fetch_submissions(cik)
            want = {f.upper() for f in (forms or _DEFAULT_FILING_FORMS)}
            cap = max(1, min(int(limit), 30))

            recent = data.get("filings", {}).get("recent", {})
            form_list = recent.get("form", [])
            filing_dates = recent.get("filingDate", [])
            report_dates = recent.get("reportDate", [])
            accessions = recent.get("accessionNumber", [])
            primary_docs = recent.get("primaryDocument", [])
            descriptions = recent.get("primaryDocDescription", [])

            out: list[dict] = []
            cik_num = cik.lstrip("0")
            for i, form in enumerate(form_list):
                if form.upper() not in want:
                    continue
                acc = accessions[i] if i < len(accessions) else ""
                doc = primary_docs[i] if i < len(primary_docs) else ""
                doc_clean = doc.split("/", 1)[1] if "/" in doc else doc
                acc_nodash = acc.replace("-", "")
                url = (
                    f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_nodash}/{doc_clean}"
                    if acc_nodash and doc_clean
                    else ""
                )
                out.append(
                    {
                        "form": form,
                        "filing_date": filing_dates[i] if i < len(filing_dates) else None,
                        "report_date": report_dates[i] if i < len(report_dates) else None,
                        "accession_number": acc,
                        "primary_document": doc_clean,
                        "description": descriptions[i] if i < len(descriptions) else "",
                        "url": url,
                    }
                )
                if len(out) >= cap:
                    break
            return out
        except (ProviderError, ProviderTimeoutError):
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"SEC EDGAR timeout for {sym}") from exc
        except Exception as exc:
            raise ProviderError(f"SEC EDGAR error for {sym}: {exc}") from exc

    def get_company_facts(
        self,
        symbol: str,
        metrics: list[str] | None = None,
        years: int = 5,
        period: str = "both",
    ) -> dict:
        """Fetch standardized multi-year financial rows from SEC XBRL companyfacts."""
        sym = symbol.upper()
        try:
            cik = self._get_cik(sym)
            if not cik:
                raise SymbolNotFoundError(f"No SEC CIK found for {sym}")
            resp = httpx.get(
                f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
                headers=_SEC_HEADERS,
                timeout=max(self.timeout_s, 15.0),
            )
            resp.raise_for_status()
            payload = resp.json()

            us_gaap = payload.get("facts", {}).get("us-gaap", {})
            entity_name = payload.get("entityName") or sym
            wanted_forms = (
                {"10-K"}
                if period == "annual"
                else ({"10-Q"} if period == "quarterly" else {"10-K", "10-Q"})
            )
            requested = (
                [m.lower() for m in metrics]
                if metrics
                else list(_XBRL_METRIC_CONCEPTS.keys()) + ["free_cash_flow"]
            )
            include_fcf = "free_cash_flow" in requested
            base_metrics = [m for m in requested if m in _XBRL_METRIC_CONCEPTS]
            if include_fcf:
                for dep in ("operating_cash_flow", "capex"):
                    if dep not in base_metrics:
                        base_metrics.append(dep)

            # Deduplicate by (metric, form, end), keeping the latest filing date.
            dedup: dict[tuple[str, str, str], dict] = {}
            for metric in base_metrics:
                concepts, preferred_unit = _XBRL_METRIC_CONCEPTS[metric]
                for concept in concepts:
                    node = us_gaap.get(concept)
                    if not node:
                        continue
                    units_map = node.get("units", {})
                    series = units_map.get(preferred_unit)
                    if not series and units_map:
                        series = next(iter(units_map.values()))
                    if not series:
                        continue
                    unit_label = preferred_unit if preferred_unit in units_map else next(iter(units_map.keys()))
                    for obs in series:
                        form = str(obs.get("form") or "").upper()
                        if form not in wanted_forms:
                            continue
                        end_date = obs.get("end")
                        val = obs.get("val")
                        if not end_date or val is None:
                            continue
                        # For 10-K flow metrics, skip 3-month sub-periods when full-year exists
                        start_date = obs.get("start")
                        if form == "10-K" and start_date and end_date:
                            try:
                                from datetime import date

                                days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days
                                if days < 300:
                                    continue
                            except ValueError:
                                pass
                        key = (metric, form, end_date)
                        filed = str(obs.get("filed") or "")
                        existing = dedup.get(key)
                        if existing is None or filed >= (existing.get("filed") or ""):
                            dedup[key] = {
                                "metric": metric,
                                "concept": concept,
                                "unit": unit_label,
                                "value": val,
                                "start": start_date,
                                "end": end_date,
                                "form": form,
                                "filed": filed,
                                "fy": obs.get("fy"),
                                "fp": obs.get("fp"),
                            }

            rows = list(dedup.values())

            # Derive free_cash_flow = operating_cash_flow - capex for matching (form, end)
            if include_fcf:
                ocf_map = {
                    (r["form"], r["end"]): r
                    for r in rows
                    if r["metric"] == "operating_cash_flow"
                }
                capex_map = {
                    (r["form"], r["end"]): r
                    for r in rows
                    if r["metric"] == "capex"
                }
                for k, ocf in ocf_map.items():
                    cx = capex_map.get(k)
                    if cx is not None:
                        rows.append(
                            {
                                "metric": "free_cash_flow",
                                "concept": "derived:OCF-CapEx",
                                "unit": ocf["unit"],
                                "value": ocf["value"] - cx["value"],
                                "start": ocf["start"],
                                "end": ocf["end"],
                                "form": ocf["form"],
                                "filed": max(ocf["filed"], cx["filed"]),
                                "fy": ocf["fy"],
                                "fp": ocf["fp"],
                            }
                        )

            # Filter to requested metrics (in case deps were pulled solely for FCF)
            req_set = set(requested)
            rows = [r for r in rows if r["metric"] in req_set]

            # Apply year window relative to latest period end in the payload
            if rows and years > 0:
                max_year = max(int(r["end"][:4]) for r in rows if r.get("end"))
                min_year = max_year - max(1, int(years)) + 1
                rows = [r for r in rows if r.get("end") and int(r["end"][:4]) >= min_year]

            rows.sort(key=lambda r: (r["metric"], r["end"], r["form"]))
            return {
                "symbol": sym,
                "cik": cik,
                "entity_name": entity_name,
                "period": period,
                "years": years,
                "rows": rows,
            }
        except (ProviderError, ProviderTimeoutError):
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"SEC EDGAR timeout for {sym}") from exc
        except Exception as exc:
            raise ProviderError(f"SEC EDGAR error for {sym}: {exc}") from exc

    def read_filing(
        self,
        symbol: str,
        accession_number: str | None = None,
        form: str = "10-K",
        section: str | None = None,
        max_chars: int = 40_000,
    ) -> dict:
        """Fetch a filing document from SEC Archives, clean HTML, and optionally slice a section."""
        sym = symbol.upper()
        try:
            target = None
            if accession_number:
                filings = self.list_filings(
                    sym,
                    forms=("10-K", "10-Q", "8-K", "20-F", "6-K", "DEF 14A"),
                    limit=30,
                )
                norm = accession_number.strip()
                target = next(
                    (
                        f
                        for f in filings
                        if f["accession_number"] == norm
                        or f["accession_number"].replace("-", "") == norm.replace("-", "")
                    ),
                    None,
                )
            else:
                filings = self.list_filings(sym, forms=(form.upper(),), limit=1)
                target = filings[0] if filings else None

            if target is None or not target.get("url"):
                raise SymbolNotFoundError(
                    f"No matching SEC filing ({accession_number or form}) found for {sym}"
                )

            resp = httpx.get(
                target["url"],
                headers=_SEC_HEADERS,
                timeout=max(self.timeout_s, 15.0),
                follow_redirects=True,
            )
            resp.raise_for_status()
            cleaned = _html_to_text(resp.text)
            cap = max(1000, min(int(max_chars), 80_000))
            if section:
                body, found = _extract_section(cleaned, section, max_chars=cap)
            else:
                body, found = cleaned[:cap], True

            return {
                "symbol": sym,
                "form": target["form"],
                "filing_date": target["filing_date"],
                "report_date": target["report_date"],
                "accession_number": target["accession_number"],
                "url": target["url"],
                "section": section,
                "section_found": found,
                "total_chars": len(cleaned),
                "truncated": len(cleaned) > len(body),
                "text": body,
            }
        except (ProviderError, ProviderTimeoutError):
            raise
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(f"SEC EDGAR timeout for {sym}") from exc
        except Exception as exc:
            raise ProviderError(f"SEC EDGAR error for {sym}: {exc}") from exc

    def _fetch_submissions(self, cik: str) -> dict:
        resp = httpx.get(
            f"https://data.sec.gov/submissions/CIK{cik}.json",
            headers=_SEC_HEADERS,
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _get_cik(self, symbol: str) -> str | None:
        """Look up 10-digit CIK for a ticker from SEC company_tickers.json."""
        if symbol in self._cik_cache:
            return self._cik_cache[symbol]

        resp = httpx.get(
            "https://www.sec.gov/files/company_tickers.json",
            headers=_SEC_HEADERS,
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        for entry in resp.json().values():
            ticker = (entry.get("ticker") or "").upper()
            cik = str(entry.get("cik_str") or "")
            if ticker and cik:
                self._cik_cache[ticker] = cik.zfill(10)

        return self._cik_cache.get(symbol)

    def _fetch_insider_trades(self, symbol: str) -> list[dict]:
        cik = self._get_cik(symbol)
        if not cik:
            return []

        # Recent filings index
        resp = httpx.get(
            f"https://data.sec.gov/submissions/CIK{cik}.json",
            headers=_SEC_HEADERS,
            timeout=self.timeout_s,
        )
        resp.raise_for_status()
        data = resp.json()

        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        filing_dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])

        # Up to 15 most recent Form 4 filings.
        form4s: list[tuple[str, str, str]] = []
        for i, form in enumerate(forms):
            if form == "4":
                form4s.append((filing_dates[i], accessions[i], primary_docs[i]))
            if len(form4s) >= 15:
                break

        if not form4s:
            return []

        trades: list[dict] = []
        for filing_date, accession, primary_doc in form4s:
            # Strip XSLT prefix if present (e.g., "xslF345X05/file.xml" -> "file.xml")
            xml_filename = primary_doc.split("/", 1)[1] if "/" in primary_doc else primary_doc

            accession_path = accession.replace("-", "")
            url = f"https://www.sec.gov/Archives/edgar/data/{cik.lstrip('0')}/{accession_path}/{xml_filename}"

            try:
                xml_resp = httpx.get(url, headers=_SEC_HEADERS, timeout=self.timeout_s)
                xml_resp.raise_for_status()
                trades.extend(_parse_form4_xml(xml_resp.text, filing_date))
            except Exception as e:
                # Per-filing failure is not fatal; the rest of the batch still surfaces.
                logger.debug("Failed to parse Form 4 %s for %s: %s", accession, symbol, e)
                continue

        trades.sort(key=lambda t: t.get("date") or "", reverse=True)
        return trades[:20]


def _parse_form4_xml(xml_text: str, filing_date: str) -> list[dict]:
    """Parse a Form 4 XML and extract non-derivative buy/sell transactions."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    owner_el = root.find(".//reportingOwner")
    owner_name: str | None = None
    owner_title: str | None = None
    if owner_el is not None:
        name_el = owner_el.find(".//rptOwnerName")
        if name_el is not None and name_el.text:
            owner_name = name_el.text.strip()
        title_el = owner_el.find(".//officerTitle")
        if title_el is not None and title_el.text:
            owner_title = title_el.text.strip()

    trades: list[dict] = []
    for txn in root.findall(".//nonDerivativeTransaction"):
        code_el = txn.find(".//transactionCode")
        if code_el is None or not code_el.text:
            continue

        code = code_el.text.strip()
        if code not in _BUY_CODES and code not in _SELL_CODES:
            continue
        txn_type = "buy" if code in _BUY_CODES else "sell"

        date_el = txn.find(".//transactionDate/value")
        date_str = date_el.text.strip() if (date_el is not None and date_el.text) else filing_date

        shares: int | None = None
        shares_el = txn.find(".//transactionShares/value")
        if shares_el is not None and shares_el.text:
            try:
                shares = int(float(shares_el.text.strip()))
            except ValueError:
                pass

        price: float | None = None
        price_el = txn.find(".//transactionPricePerShare/value")
        if price_el is not None and price_el.text:
            try:
                price = float(price_el.text.strip())
            except ValueError:
                pass

        value = round(shares * price, 2) if (shares is not None and price is not None) else None

        trades.append({
            "date": date_str,
            "insider_name": owner_name,
            "insider_title": owner_title,
            "transaction_type": txn_type,
            "shares": shares,
            "value": value,
        })

    return trades
