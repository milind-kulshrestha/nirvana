"""Parse Fidelity-format brokerage CSV exports into PortfolioPosition rows."""

import csv
import io
import re
from datetime import datetime

from app.lib.portfolio_match import derive_account_type


# Column header that marks the start of real data
_EXPECTED_HEADERS = [
    "Account Number",
    "Account Name",
    "Symbol",
    "Description",
    "Quantity",
    "Last Price",
    "Last Price Change",
    "Current Value",
    "Today's Gain/Loss Dollar",
    "Today's Gain/Loss Percent",
    "Total Gain/Loss Dollar",
    "Total Gain/Loss Percent",
    "Percent Of Account",
    "Cost Basis Total",
    "Average Cost Basis",
    "Type",
]


def _clean_numeric(raw: str | None) -> float | None:
    """Strip $, commas, %, +, and convert (1234.56) → -1234.56."""
    if raw is None:
        return None
    s = raw.strip()
    if not s or s in ("--", "n/a", "N/A"):
        return None
    # Remove currency / percent / plus symbols
    s = s.replace("$", "").replace(",", "").replace("%", "").replace("+", "")
    # Accounting negatives: (1234.56) → -1234.56
    m = re.match(r"^\((.+)\)$", s)
    if m:
        s = "-" + m.group(1)
    try:
        return float(s)
    except ValueError:
        return None


def _skip_symbol(symbol: str | None) -> bool:
    """Return True if this row should be skipped entirely."""
    if not symbol:
        return True
    s = symbol.strip()
    if not s or s == "--" or s.startswith("Pending"):
        return True
    return False


def parse_portfolio_csv(file_content: str) -> list[dict]:
    """Parse a Fidelity CSV export and return a list of position dicts.

    The parser scans for the header row, then reads data rows below it,
    skipping empty / subtotal / pending rows.
    """
    lines = file_content.splitlines()

    # Find the header row
    header_idx = None
    for i, line in enumerate(lines):
        if "Account Number" in line and "Symbol" in line and "Last Price" in line:
            header_idx = i
            break

    if header_idx is None:
        raise ValueError("Could not find expected column header row in CSV")

    # Parse from header row onward
    data_block = "\n".join(lines[header_idx:])
    reader = csv.DictReader(io.StringIO(data_block))

    positions = []
    for row in reader:
        symbol = (row.get("Symbol") or "").strip()
        if _skip_symbol(symbol):
            continue

        # Skip subtotal rows (Fidelity uses "Account Total" etc.)
        desc = (row.get("Description") or "").strip()
        if desc.lower().startswith("account total"):
            continue

        account_number = (row.get("Account Number") or "").strip()
        if not account_number:
            continue

        account_name = (row.get("Account Name") or "").strip()

        positions.append(
            {
                "account_number": account_number,
                "account_name": account_name,
                "account_type": derive_account_type(account_name),
                "symbol": symbol,
                "description": desc,
                "position_type": (row.get("Type") or "").strip(),
                "quantity": _clean_numeric(row.get("Quantity")),
                "avg_cost_basis": _clean_numeric(row.get("Average Cost Basis")),
                "cost_basis_total": _clean_numeric(row.get("Cost Basis Total")),
                "broker_price": _clean_numeric(row.get("Last Price")),
                "broker_price_change": _clean_numeric(row.get("Last Price Change")),
                "current_value": _clean_numeric(row.get("Current Value")),
                "today_gain_loss_dollar": _clean_numeric(
                    row.get("Today's Gain/Loss Dollar")
                ),
                "today_gain_loss_pct": _clean_numeric(
                    row.get("Today's Gain/Loss Percent")
                ),
                "total_gain_loss_dollar": _clean_numeric(
                    row.get("Total Gain/Loss Dollar")
                ),
                "total_gain_loss_pct": _clean_numeric(
                    row.get("Total Gain/Loss Percent")
                ),
                "percent_of_account": _clean_numeric(row.get("Percent Of Account")),
                "imported_at": datetime.utcnow(),
            }
        )

    return positions
