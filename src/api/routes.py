"""All FastAPI endpoints in one router, mounted in main.py under /api."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.core.database import get_db
from src.models.game import Game
from src.modules.price_comparison.comparator import PriceComparator
from src.modules.discount_prediction.predictor import DiscountPredictor
from src.modules.giveaway_tracker.tracker import GiveawayTracker
from src.modules.seller_analyzer.trust_score import SellerTrustAnalyzer
from src.modules.recommendations.engine import RecommendationEngine
from src.modules.report.report_generator import ReportGenerator
from src.modules.wishlist.manager import WishlistManager
from src.modules.purchase_advisor.advisor import PurchaseAdvisor
router = APIRouter()

# ---------- Games ----------
@router.get("/games")
def list_games(db: Session = Depends(get_db)):
    return db.query(Game).all()


# ---------- Module 1: Price Comparison ----------
@router.get("/price-comparison/{title}")
def price_comparison(title: str):
    comparator = PriceComparator()
    return comparator.search_game(title)


@router.get("/price-comparison/{title}/cheapest")
def cheapest(title: str):
    comparator = PriceComparator()
    offer = comparator.cheapest_offer(title)
    if not offer:
        raise HTTPException(404, "No offers found")
    return offer


@router.get("/price-comparison/{title}/all")
def all_offers(title: str):
    comparator = PriceComparator()
    offers = comparator.all_offers(title)
    if not offers:
        raise HTTPException(404, "No offers found")
    return offers


@router.get("/price-comparison-candidates/{title}")
def price_comparison_candidates(title: str):
    """Returns real candidate matches for the user to pick from, instead of one silent guess."""
    comparator = PriceComparator()
    return comparator.search_candidates(title)


@router.get("/price-comparison-by-id/{game_id}/all")
def all_offers_by_id(game_id: str):
    """Fetch offers for an already-chosen CheapShark gameID - no searching/guessing."""
    comparator = PriceComparator()
    offers = comparator.get_offers_by_id(game_id)
    if not offers:
        raise HTTPException(404, "No offers found")
    return offers


# ---------- Module 2: Discount Prediction ----------
@router.get("/discount-prediction/{game_id}")
def discount_prediction(game_id: int, db: Session = Depends(get_db)):
    return DiscountPredictor(db).predict(game_id)


@router.get("/discount-prediction-catalogue-check/{title}")
def discount_prediction_catalogue_check(title: str, db: Session = Depends(get_db)):
    """Checks ONLY the local seeded catalogue - returns found:false if not there, without guessing live."""
    predictor = DiscountPredictor(db)
    game = predictor.find_game_by_title(title)
    if not game:
        return {"found": False}
    result = predictor.predict(game.id)
    result["matched_title"] = game.title
    result["source"] = "local_catalogue"
    result["found"] = True
    return result


@router.get("/discount-prediction-by-id/{game_id}")
def discount_prediction_by_id(game_id: str, db: Session = Depends(get_db)):
    """Predicts for an already-chosen CheapShark gameID (e.g. picked from a candidate list) - no guessing."""
    return DiscountPredictor(db).predict_live_by_id(game_id)


@router.get("/discount-prediction-by-title/{title}")
def discount_prediction_by_title(title: str, db: Session = Depends(get_db)):
    predictor = DiscountPredictor(db)
    game = predictor.find_game_by_title(title)
    if game:
        result = predictor.predict(game.id)
        result["matched_title"] = game.title
        result["source"] = "local_catalogue"
        return result
    # not in the local demo catalogue - fall back to a live CheapShark
    # lookup, which covers thousands of real games (no timing estimate,
    # since that needs our own logged history over time)
    return predictor.predict_live_via_cheapshark(title)


# ---------- Module 3: Seller Trust ----------
@router.post("/seller-trust")
def seller_trust(reviews: list[str]):
    return SellerTrustAnalyzer().analyze_seller(reviews)


@router.get("/seller-trust/by-name/{seller_name}")
def seller_trust_by_name(seller_name: str):
    return SellerTrustAnalyzer().analyze_seller_by_name(seller_name)


# ---------- Module 4: Giveaway Tracker ----------
@router.get("/giveaways")
def giveaways(platform: str | None = None):
    return GiveawayTracker().get_active_giveaways(platform)


@router.get("/giveaways/expiring-soon")
def giveaways_expiring_soon(days: int = 3):
    return GiveawayTracker().expiring_soon(days)


# ---------- Module 5: Wishlist ----------
@router.post("/wishlist/{user_name}")
def add_to_wishlist(
    user_name: str, title: str, cheapshark_game_id: str | None = None,
    target_price: float | None = None, db: Session = Depends(get_db),
):
    item = WishlistManager(db).add(user_name, title, cheapshark_game_id, target_price)
    return {"id": item.id, "title": item.title, "target_price": item.target_price}


@router.delete("/wishlist/item/{item_id}")
def remove_from_wishlist(item_id: int, db: Session = Depends(get_db)):
    removed = WishlistManager(db).remove(item_id)
    if not removed:
        raise HTTPException(404, "Wishlist item not found")
    return {"removed": True}


@router.get("/wishlist/{user_name}")
def get_wishlist(user_name: str, db: Session = Depends(get_db)):
    return WishlistManager(db).list_with_status(user_name)


@router.get("/wishlist/{user_name}/alerts")
def wishlist_alerts(user_name: str, db: Session = Depends(get_db)):
    return WishlistManager(db).check_alerts(user_name)


# ---------- Module 6: Report Generation ----------
@router.get("/report/{game_id}/summary")
def report_summary(game_id: int, db: Session = Depends(get_db)):
    return ReportGenerator(db).summary(game_id)


@router.get("/report/{game_id}/chart")
def report_chart(game_id: int, db: Session = Depends(get_db)):
    fig = ReportGenerator(db).price_history_figure(game_id)
    return fig.to_json()


# ---------- Recommendations ----------
@router.get("/recommendations/search")
def recommend_by_text(query: str, top_k: int = 5, include_external: bool = True, db: Session = Depends(get_db)):
    return RecommendationEngine(db).recommend_by_text(query, top_k, include_external)


@router.get("/recommendations/similar/{game_id}")
def recommend_similar(game_id: int, top_k: int = 5, db: Session = Depends(get_db)):
    return RecommendationEngine(db).recommend_similar_to(game_id, top_k)


# ---------- Purchase Advisor ----------
@router.post("/purchase-advisor")
def purchase_advisor(facts: dict):
    return PurchaseAdvisor().advise(facts)