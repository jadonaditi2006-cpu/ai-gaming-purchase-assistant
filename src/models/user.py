"""
ORM model for a (simplified, no-login) user wishlist -> module 5:
Wishlist & Smart Alerts.

Stores the CheapShark gameID (from a verified exact-match pick, see
comparator.find_verified_game / the candidate picker flow) rather than
requiring the game to exist in the local demo catalogue - this means a
wishlist item works for genuinely any real game CheapShark tracks, not
just the 10 seeded ones, consistent with the rest of the app. Having
the gameID also means status checks can go straight to
comparator.get_offers_by_id() - no re-searching/re-guessing needed
every time we check for a sale.
"""
from sqlalchemy import Column, Integer, String, Float, DateTime
from datetime import datetime
from src.core.database import Base


class WishlistItem(Base):
    __tablename__ = "wishlist"

    id = Column(Integer, primary_key=True, index=True)
    user_name = Column(String(120), nullable=False, default="guest")
    title = Column(String(255), nullable=False)
    cheapshark_game_id = Column(String(50), nullable=True)  # enables direct, reliable price lookups
    target_price = Column(Float, nullable=True)   # alert when price <= this
    added_at = Column(DateTime, default=datetime.utcnow)