"""
Module 3: Seller Legitimacy Analyzer
======================================
Real store scam-detection would need a licensed fraud-data API - out of
scope for a college project. Instead we build the *NLP* piece the synopsis
actually asks for: given a batch of buyer reviews for a store/seller, use
semantic embeddings to flag reviews that cluster near known scam-complaint
patterns ("never received key", "refused refund", "key already used"),
and produce a 0-100 trust score.

Reviews can be supplied directly, or looked up automatically by seller/store
name via the Google Places API (findplacefromtext + place details "review"
field), which returns up to ~5 "most relevant" reviews per place.

Reuses:
  - "Tokens and Token Embeddings.ipynb" / "Semantic_Search_final_share.ipynb"
    -> embedding reviews and comparing them to red-flag reference phrases
  - "Text_Clustering_and_Topic_Modeling.ipynb"
    -> grouping a large review set into complaint themes
"""
import numpy as np
import requests
from sentence_transformers import SentenceTransformer

from src.core.config import settings
from src.utils.logger import get_logger

logger = get_logger(__name__)

_model = None

# Reference "red flag" phrases - reviews semantically close to these pull
# the trust score down. This is a small, transparent, explainable seed set
# you can expand for your report.
RED_FLAGS = [
    "never received my game key after payment",
    "seller refused to give a refund",
    "the key was already activated by someone else",
    "no response from customer support for weeks",
    "account got banned after using this key",
    "this looks like a scam listing",
]


def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _model


class SellerTrustAnalyzer:
    def __init__(self):
        self.model = get_model()
        self.red_flag_embeddings = self.model.encode(RED_FLAGS, normalize_embeddings=True)

    def score_review(self, review_text: str) -> float:
        """Returns similarity (0-1) of one review to the closest red-flag phrase."""
        embedding = self.model.encode([review_text], normalize_embeddings=True)[0]
        similarities = self.red_flag_embeddings @ embedding
        return float(np.max(similarities))

    def analyze_seller(self, reviews: list[str]) -> dict:
        """
        Aggregate many reviews into one 0-100 trust score.
        Reviews whose red-flag similarity exceeds 0.5 are treated as scam signals.
        """
        if not reviews:
            return {"trust_score": None, "flagged_reviews": [], "message": "No reviews to analyze."}

        flagged = []
        risk_scores = []
        for review in reviews:
            risk = self.score_review(review)
            risk_scores.append(risk)
            if risk >= 0.5:
                flagged.append({"review": review, "risk": round(risk, 3)})

        avg_risk = float(np.mean(risk_scores))
        trust_score = round(max(0.0, 1.0 - avg_risk) * 100, 1)

        if trust_score >= 75:
            verdict = "TRUSTED"
        elif trust_score >= 50:
            verdict = "CAUTION"
        else:
            verdict = "HIGH_RISK"

        return {
            "trust_score": trust_score,
            "verdict": verdict,
            "flagged_reviews": flagged,
            "reviews_analyzed": len(reviews),
        }

    def fetch_google_reviews(self, seller_name: str) -> list[str]:
        """Look up a seller/store by name via Google Places and return its review texts.
        Note: Google's API caps this at ~5 "most relevant" reviews per place."""
        try:
            search_resp = requests.get(
                "https://maps.googleapis.com/maps/api/place/findplacefromtext/json",
                params={
                    "input": seller_name,
                    "inputtype": "textquery",
                    "fields": "place_id,name",
                    "key": settings.GOOGLE_PLACES_API_KEY,
                },
                timeout=10,
            )
            search_resp.raise_for_status()
            candidates = search_resp.json().get("candidates", [])
            if not candidates:
                logger.warning(f"No Google Places match for seller '{seller_name}'")
                return []
            place_id = candidates[0]["place_id"]

            details_resp = requests.get(
                "https://maps.googleapis.com/maps/api/place/details/json",
                params={
                    "place_id": place_id,
                    "fields": "review",
                    "key": settings.GOOGLE_PLACES_API_KEY,
                },
                timeout=10,
            )
            details_resp.raise_for_status()
            reviews = details_resp.json().get("result", {}).get("reviews", [])
            return [rev.get("text", "") for rev in reviews if rev.get("text")]
        except requests.RequestException as e:
            logger.error(f"Google Places review lookup failed for '{seller_name}': {e}")
            return []

    def analyze_seller_by_name(self, seller_name: str) -> dict:
        """Fetch a seller's Google reviews by name and run the existing trust analysis on them."""
        reviews = self.fetch_google_reviews(seller_name)
        if not reviews:
            return {
                "trust_score": None,
                "message": f"No Google reviews found for '{seller_name}'. Try a more exact store name.",
            }
        return self.analyze_seller(reviews)