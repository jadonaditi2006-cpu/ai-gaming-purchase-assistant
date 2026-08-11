"""ORM model that stores one price snapshot per game/store/day.
This table is what powers the AI Discount Prediction and Report Generation modules."""
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey
from datetime import datetime
from src.core.database import Base


class PriceHistory(Base):
    __tablename__ = "price_history"

    id = Column(Integer, primary_key=True, index=True)
    game_id = Column(Integer, ForeignKey("games.id"), nullable=False)
    store_name = Column(String(120), nullable=False)
    price = Column(Float, nullable=False)
    retail_price = Column(Float, nullable=True)
    discount_percent = Column(Float, nullable=True)
    recorded_at = Column(DateTime, default=datetime.utcnow, index=True)
