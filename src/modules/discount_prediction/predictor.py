"""
Module 2: AI Discount Prediction
==================================
Looks at the price_history we've been logging (via scripts/setup_db.py's
scheduled job, or seeded sample data) and predicts:
  - probability that a bigger discount is coming
  - a plain-English "buy now" vs "wait" verdict

This starts as a transparent statistical heuristic (percentile of current
price vs history) rather than a black-box model, which is both easier to
explain in your viva and easier to extend later with a real regression
model (scikit-learn) once you have enough logged price points -- see the
TODO at the bottom for that Sprint-2 upgrade.

Also estimates roughly *when* the next discount is likely, by looking at
the gaps between past discount events in price_history - e.g. if a game
has historically gone on sale every ~45 days, and it's been 40 days since
the last one, we can say "likely within the next ~5 days". This is still
a transparent heuristic (average interval between past events), not a
real time-series model - noted in the same Sprint-2 TODO.

For games NOT in our local catalogue: there's no dataset (Hugging Face
or otherwise) that has historical price data for arbitrary games - that
data only exists if something has actually been recording it over time.
CheapShark itself tracks each game's all-time lowest price though, so
predict_live_via_cheapshark() uses that (current price vs all-time low
vs full retail price) to give a real, live verdict for genuinely any
game - just without a timing estimate, since we haven't been logging
history for it ourselves.
"""
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.models.game import Game
from src.models.price_history import PriceHistory
from src.modules.price_comparison.comparator import PriceComparator
from src.core.currency import usd_to_inr
from src.utils.logger import get_logger

logger = get_logger(__name__)


class DiscountPredictor:
    def __init__(self, db: Session):
        self.db = db

    def find_game_by_title(self, title: str) -> Game | None:
        """
        Case-insensitive lookup so the frontend can accept a typed game
        name instead of requiring the user to know an internal DB id.
        Picks the closest substring match; returns None if nothing matches.
        """
        title = title.strip()
        if not title:
            return None
        # exact match first, then falls back to partial/contains match
        exact = self.db.query(Game).filter(func.lower(Game.title) == title.lower()).first()
        if exact:
            return exact
        return self.db.query(Game).filter(Game.title.ilike(f"%{title}%")).first()

    def price_stats(self, game_id: int) -> dict:
        rows = (
            self.db.query(PriceHistory)
            .filter(PriceHistory.game_id == game_id)
            .order_by(PriceHistory.recorded_at.asc())
            .all()
        )
        if not rows:
            return {}
        prices = [r.price for r in rows]
        return {
            "lowest": min(prices),
            "highest": max(prices),
            "average": round(sum(prices) / len(prices), 2),
            "current": prices[-1],
            "samples": len(prices),
            "store": rows[-1].store_name,
        }

    def estimate_next_discount_timing(self, game_id: int) -> dict:
        """
        Looks at past discount events (rows where discount_percent > 0),
        computes the average gap between them, and projects forward from
        the most recent one. Needs at least 2 past discount events to say
        anything meaningful about timing.
        """
        discount_rows = (
            self.db.query(PriceHistory)
            .filter(PriceHistory.game_id == game_id, PriceHistory.discount_percent > 0)
            .order_by(PriceHistory.recorded_at.asc())
            .all()
        )
        if len(discount_rows) < 2:
            return {
                "has_estimate": False,
                "message": "Not enough past discount events logged yet to estimate timing.",
            }

        dates = [r.recorded_at for r in discount_rows]
        gaps_days = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
        avg_gap_days = sum(gaps_days) / len(gaps_days)

        last_discount_date = dates[-1]
        days_since_last = (datetime.utcnow() - last_discount_date).days
        days_until_next = round(avg_gap_days - days_since_last)

        return {
            "has_estimate": True,
            "average_days_between_discounts": round(avg_gap_days),
            "days_since_last_discount": days_since_last,
            "estimated_days_until_next_discount": days_until_next,
            "message": (
                f"Based on {len(discount_rows)} past discounts (~every {round(avg_gap_days)} days), "
                + (
                    f"the next one is likely overdue / could happen any time."
                    if days_until_next <= 0
                    else f"the next discount is estimated in roughly {days_until_next} day(s)."
                )
            ),
        }

    def predict(self, game_id: int) -> dict:
        stats = self.price_stats(game_id)
        if not stats:
            return {
                "verdict": "NOT_ENOUGH_DATA",
                "message": "No price history logged yet for this game.",
            }

        current, lowest, highest, avg = (
            stats["current"], stats["lowest"], stats["highest"], stats["average"]
        )
        span = max(highest - lowest, 0.01)
        # 0.0 = at the historical low, 1.0 = at the historical high
        position = (current - lowest) / span

        if position <= 0.05:
            verdict, probability = "BUY_NOW", 0.05
            message = "Current price is at (or near) its historical low. Strong buy signal."
        elif position <= 0.35:
            verdict, probability = "BUY_NOW", 0.25
            message = "Price is well below average. Good time to buy."
        elif position <= 0.65:
            verdict, probability = "WAIT", 0.55
            message = "Price is around its historical average - a deeper discount is plausible."
        else:
            verdict, probability = "WAIT", 0.8
            message = "Price is close to its historical high. Waiting for a sale is recommended."

        return {
            "verdict": verdict,
            "further_discount_probability": probability,
            "message": message,
            "stats": stats,
            "timing": self.estimate_next_discount_timing(game_id),
        }

    def predict_live_via_cheapshark(self, title: str) -> dict:
        """
        Convenience wrapper: finds a single verified exact match and
        predicts for it. Prefer predict_live_by_id() + comparator's
        search_candidates() when you want to show the user a picker
        instead of trusting one silent guess (see routes.py).
        """
        comparator = PriceComparator()
        game = comparator.find_verified_game(title)
        if not game:
            return {
                "verdict": "GAME_NOT_FOUND",
                "message": f"Couldn't find an exact match for '{title}' in the local catalogue or on CheapShark.",
            }
        return self.predict_live_by_id(game["gameID"], fallback_title=title)

    def predict_live_by_id(self, game_id: str, fallback_title: str = "") -> dict:
        """
        For a game NOT in our local catalogue, and already identified by
        its exact CheapShark gameID (e.g. the user picked it from a
        candidate list): compares its current cheapest price against its
        all-time lowest price ever tracked, and its full retail price.
        No timing estimate is possible this way - that needs our own
        logged history over time, which only exists for the catalogue.
        """
        comparator = PriceComparator()
        try:
            details = comparator.get_deals_for_game(game_id)
            deals = details.get("deals", [])
            if not deals:
                return {
                    "verdict": "NOT_ENOUGH_DATA",
                    "message": "Found the game, but no current store deals are listed for it.",
                }

            cheapest_deal = min(deals, key=lambda d: float(d["price"]))
            current = float(cheapest_deal["price"])
            retail = float(cheapest_deal.get("retailPrice", current))

            cheapest_ever_info = details.get("cheapestPriceEver") or {}
            cheapest_ever_price = cheapest_ever_info.get("price")
            cheapest_ever = float(cheapest_ever_price) if cheapest_ever_price not in (None, "") else current

            span = max(retail - cheapest_ever, 0.01)
            # 0.0 = at the all-time low, 1.0 = at full retail price
            # (ratio is currency-agnostic, so this is fine to compute before converting for display)
            position = max(0.0, min(1.0, (current - cheapest_ever) / span))

            if position <= 0.05:
                verdict, probability = "BUY_NOW", 0.05
                message = "This is at (or very near) its all-time lowest price ever tracked. Excellent time to buy."
            elif position <= 0.35:
                verdict, probability = "BUY_NOW", 0.25
                message = "Solidly discounted relative to both its all-time low and full price."
            elif position <= 0.65:
                verdict, probability = "WAIT", 0.55
                message = "A middling discount - history suggests a deeper sale is plausible."
            else:
                verdict, probability = "WAIT", 0.8
                message = "Close to full retail price. This game has historically sold for much less."

            # Steam and GOG both expose real India-region prices; if the
            # cheapest deal is from one of them, use the actual India price
            # instead of a USD conversion. (No India equivalent exists for
            # the all-time-low figure, since that's CheapShark's own
            # historical tracking, not any store's regional pricing.)
            info = details.get("info", {})
            real_prices = comparator._get_real_prices_by_store(deals, info.get("title", ""), info.get("steamAppID"))
            real_price = real_prices.get(str(cheapest_deal.get("storeID")))
            if real_price:
                current, retail, is_real_inr = real_price["price"], real_price["retail_price"], True
            else:
                current, retail, is_real_inr = usd_to_inr(current), usd_to_inr(retail), False

            return {
                "verdict": verdict,
                "further_discount_probability": probability,
                "message": message,
                "stats": {
                    "current": current,
                    # never show the tracked low as higher than current - if a real
                    # regional price beats CheapShark's USD-tracked low, it IS the new low
                    "lowest": min(current, usd_to_inr(cheapest_ever)),
                    "highest": retail,
                    "average": None,
                    "samples": None,
                    "current_store_id": cheapest_deal.get("storeID"),
                    "deal_id": cheapest_deal.get("dealID"),
                    "is_real_inr": is_real_inr,
                },
                "timing": {
                    "has_estimate": False,
                    "message": (
                        "Timing needs our own sale history logged over time - only available for "
                        "the local demo catalogue, not for games looked up live like this one."
                    ),
                },
                "matched_title": details.get("info", {}).get("title", fallback_title),
                "source": "cheapshark_live",
            }
        except (KeyError, ValueError, TypeError) as e:
            logger.error(f"Live CheapShark prediction failed for gameID '{game_id}': {e}")
            return {
                "verdict": "NOT_ENOUGH_DATA",
                "message": "Found the game but couldn't parse its pricing data.",
            }

    # TODO (Sprint 2 / stretch goal): once you have several months of
    # PriceHistory rows per game, swap `predict()`'s heuristic for a real
    # scikit-learn model (e.g. LogisticRegression on days-since-last-sale,
    # seasonality, publisher discount history) - covered in
    # "Hands-On Machine Learning" (see synopsis references) rather than
    # your current LLM-focused notebooks.s