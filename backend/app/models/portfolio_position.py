"""PortfolioPosition model — imported brokerage positions."""

from datetime import datetime
from sqlalchemy import Column, String, Float, DateTime

from app.database import Base


class PortfolioPosition(Base):
    """A single position imported from a brokerage CSV export."""

    __tablename__ = "portfolio_positions"

    account_number = Column(String, primary_key=True)
    symbol = Column(String(20), primary_key=True)
    account_name = Column(String)
    account_type = Column(String, nullable=True)
    description = Column(String)
    position_type = Column(String)
    quantity = Column(Float)
    avg_cost_basis = Column(Float)
    cost_basis_total = Column(Float)
    broker_price = Column(Float)
    broker_price_change = Column(Float)
    current_value = Column(Float)
    today_gain_loss_dollar = Column(Float)
    today_gain_loss_pct = Column(Float)
    total_gain_loss_dollar = Column(Float)
    total_gain_loss_pct = Column(Float)
    percent_of_account = Column(Float)
    imported_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<PortfolioPosition({self.account_number}, {self.symbol})>"
