"""Module 5: Wishlist & Smart Alerts."""
from sqlalchemy.orm import Session
from src.models.user import WishlistItem
from src.modules.price_comparison.comparator import PriceComparator


class WishlistManager:
    def __init__(self, db: Session):
        self.db = db
        self.comparator = PriceComparator()

    def add(self, user_name: str, title: str, cheapshark_game_id: str | None = None,
             target_price: float | None = None) -> WishlistItem:
        item = WishlistItem(
            user_name=user_name, title=title,
            cheapshark_game_id=cheapshark_game_id, target_price=target_price,
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item

    def remove(self, item_id: int) -> bool:
        item = self.db.query(WishlistItem).get(item_id)
        if not item:
            return False
        self.db.delete(item)
        self.db.commit()
        return True

    def list_for_user(self, user_name: str) -> list[WishlistItem]:
        return self.db.query(WishlistItem).filter(WishlistItem.user_name == user_name).all()

    def list_with_status(self, user_name: str) -> list[dict]:
        """
        For every wishlisted item: fetches its current cheapest offer (by
        gameID directly if we have one - fast and unambiguous - or by a
        fresh verified title search otherwise) and flags whether it's
        currently on sale and/or has hit the user's target price.
        """
        results = []
        for item in self.list_for_user(user_name):
            if item.cheapshark_game_id:
                offers = self.comparator.get_offers_by_id(item.cheapshark_game_id)
                cheapest = min(offers, key=lambda o: o["price"]) if offers else None
            else:
                cheapest = self.comparator.cheapest_offer(item.title)

            on_sale = bool(cheapest and cheapest.get("savings_percent", 0) > 0)
            hit_target = bool(
                cheapest and item.target_price is not None and cheapest["price"] <= item.target_price
            )
            results.append({
                "id": item.id,
                "title": item.title,
                "target_price": item.target_price,
                "added_at": item.added_at.isoformat() if item.added_at else None,
                "current_offer": cheapest,
                "on_sale": on_sale,
                "hit_target": hit_target,
            })
        return results

    def check_alerts(self, user_name: str) -> list[dict]:
        """The subset of the wishlist that's actionable right now - on sale and/or at/below target."""
        return [r for r in self.list_with_status(user_name) if r["on_sale"] or r["hit_target"]]