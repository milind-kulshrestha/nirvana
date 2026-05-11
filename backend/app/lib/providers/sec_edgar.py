"""SEC EDGAR provider — Form 4 insider trading.

Returns raw protocol shapes; envelope wrapping is the orchestrator's
responsibility (`app.lib.market_data`).
"""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET

import httpx

from app.lib.providers.base import (
    ProviderError,
    ProviderTimeoutError,
)

logger = logging.getLogger(__name__)

_SEC_HEADERS = {"User-Agent": "Nirvana/1.0 (contact@nirvana.app)"}

# Transaction codes: P=Purchase, S=Sale, M=Exercise, F=Tax withholding,
# G=Gift, A=Grant/Award. Only P/S surface as buy/sell.
_BUY_CODES = {"P"}
_SELL_CODES = {"S"}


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
