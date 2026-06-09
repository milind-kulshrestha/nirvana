"""Portfolio import and positions routes."""

import logging
from fastapi import APIRouter, Depends, File, UploadFile, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.auth import get_current_user
from app.models.user import User
from app.models.portfolio_position import PortfolioPosition
from app.lib.portfolio_csv import parse_portfolio_csv

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/import")
async def import_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Import a brokerage CSV export (Fidelity format).

    Extracts account numbers from the CSV, deletes existing rows for those
    accounts, and bulk-inserts new rows.
    """
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are accepted")

    content = (await file.read()).decode("utf-8-sig")
    try:
        positions = parse_portfolio_csv(content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not positions:
        raise HTTPException(status_code=400, detail="No valid positions found in CSV")

    # Determine which accounts are in the upload
    account_numbers = list({p["account_number"] for p in positions})

    # Preserve any existing account_type (possibly a user override) for the
    # accounts being re-imported. The replace strategy below would otherwise
    # discard manual edits; auto-derived values only fill accounts with none.
    existing_types = {
        n: t
        for n, t in db.query(
            PortfolioPosition.account_number, PortfolioPosition.account_type
        )
        .filter(PortfolioPosition.account_number.in_(account_numbers))
        .distinct()
        if t
    }
    for p in positions:
        kept = existing_types.get(p["account_number"])
        if kept:
            p["account_type"] = kept

    # Delete existing rows for those accounts (replace strategy)
    db.query(PortfolioPosition).filter(
        PortfolioPosition.account_number.in_(account_numbers)
    ).delete(synchronize_session="fetch")

    # Bulk insert
    db.bulk_insert_mappings(PortfolioPosition, positions)
    db.commit()

    account_names = list({p["account_name"] for p in positions if p["account_name"]})
    imported_at = positions[0]["imported_at"].isoformat() if positions else None

    return {
        "accounts": account_names,
        "positions_count": len(positions),
        "imported_at": imported_at,
    }


@router.get("/positions")
async def get_positions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return all portfolio positions and a distinct accounts list."""
    rows = (
        db.query(PortfolioPosition)
        .order_by(
            PortfolioPosition.account_number,
            PortfolioPosition.symbol,
        )
        .all()
    )

    # Build distinct accounts list (first non-null type seen wins)
    seen = {}
    for r in rows:
        if r.account_number not in seen:
            seen[r.account_number] = {"name": r.account_name, "type": r.account_type}
        elif r.account_type and not seen[r.account_number]["type"]:
            seen[r.account_number]["type"] = r.account_type

    accounts = [
        {"number": k, "name": v["name"], "type": v["type"]} for k, v in seen.items()
    ]

    positions = [
        {
            "account_number": r.account_number,
            "account_name": r.account_name,
            "account_type": r.account_type,
            "symbol": r.symbol,
            "description": r.description,
            "position_type": r.position_type,
            "quantity": r.quantity,
            "avg_cost_basis": r.avg_cost_basis,
            "cost_basis_total": r.cost_basis_total,
            "broker_price": r.broker_price,
            "broker_price_change": r.broker_price_change,
            "current_value": r.current_value,
            "today_gain_loss_dollar": r.today_gain_loss_dollar,
            "today_gain_loss_pct": r.today_gain_loss_pct,
            "total_gain_loss_dollar": r.total_gain_loss_dollar,
            "total_gain_loss_pct": r.total_gain_loss_pct,
            "percent_of_account": r.percent_of_account,
            "imported_at": r.imported_at.isoformat() if r.imported_at else None,
        }
        for r in rows
    ]

    return {"accounts": accounts, "positions": positions}


class AccountUpdate(BaseModel):
    account_type: str | None = None


@router.patch("/accounts/{account_number}")
async def update_account(
    account_number: str,
    body: AccountUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Override the account_type for every position in an account."""
    new_type = (body.account_type or "").strip() or None
    updated = (
        db.query(PortfolioPosition)
        .filter(PortfolioPosition.account_number == account_number)
        .update({"account_type": new_type}, synchronize_session="fetch")
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Account not found")
    db.commit()
    return {"updated": updated, "account_type": new_type}


@router.delete("/positions")
async def delete_positions(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete all portfolio positions (reset)."""
    count = db.query(PortfolioPosition).delete()
    db.commit()
    return {"deleted": count}
