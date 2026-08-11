"""
Module: AI Game Recommendation Engine
=======================================
This is the module that directly reuses what you've already learned:

  - "Tokens and Token Embeddings.ipynb"     -> turning game descriptions into vectors
  - "Semantic_Search_final_share.ipynb"     -> cosine-similarity nearest-neighbour search
  - "Text_Clustering_and_Topic_Modeling.ipynb" -> grouping the catalogue into genre clusters

Given a game the user likes (or a free-text query like "relaxing farming
sim"), we embed it and return the most semantically similar games in the
catalogue - this is genuinely more useful than genre-tag matching because
it also picks up on descriptions, so a query like "atmospheric horror
with resource scavenging" can surface something the exact genre tags
would miss.

Each recommendation is additionally enriched with a thumbnail image and a
clickable deal link, reusing the CheapShark lookup from Module 1
(price_comparison/comparator.py) so cards are clickable and visual.

Optionally, two LLM-powered enhancements sit on top of the embedding
search rather than replacing it:
  1. Query expansion  - a vague query like "something for a rainy Sunday"
     is expanded into a richer descriptive query before embedding, since
     the embedding model matches better against descriptive language.
  2. Match explanations - a single batched LLM call writes a one-line
     "why this fits" reason for the whole top-k result set (one call, not
     one per card, to keep it fast and cheap).

Both support two interchangeable backends, chosen via settings.LLM_PROVIDER:
  - "ollama"    - free, runs locally via https://ollama.com, no API key needed
  - "anthropic" - requires ANTHROPIC_API_KEY + billing credits
Both fall back to sensible non-LLM behaviour if the chosen backend is
unavailable or errors, so the app fully works either way - same
philosophy as the Purchase Advisor's rule-based fallback.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from sentence_transformers import SentenceTransformer
from sklearn.cluster import KMeans
from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.llm_client import generate_text
from src.models.game import Game
from src.modules.price_comparison.comparator import PriceComparator
from src.utils.logger import get_logger

logger = get_logger(__name__)

_model = None  # lazy-loaded singleton so importing this module is cheap
MIN_SIMILARITY = 0.60  # matches below this are hidden as too weak to be useful

QUERY_EXPANSION_PROMPT = """A user searching a game catalogue typed a short or vague
description of what they want to play. Expand it into a richer, more descriptive
version that will match better against game descriptions in a semantic search -
add relevant mood, pacing, and genre words, but don't invent specific game titles
and don't change what they're actually asking for.

Respond with ONLY the expanded query text, nothing else - no quotes, no preamble.

User's query: {query}
"""

EXPLANATION_PROMPT = """A user searched a game catalogue with this query:
"{query}"

Here are the top matching games, with their genre and semantic similarity score
(0-1, higher = closer match):

{games_block}

For EACH game, write one short, friendly sentence explaining why it fits what the
user asked for. Base this only on the title/genre/score given - don't invent facts
about the game you weren't told.

Respond ONLY with a JSON object mapping each game's title to its explanation, e.g.:
{{"Game Title 1": "reason...", "Game Title 2": "reason..."}}
"""

EXTERNAL_SUGGESTION_PROMPT = """A user is searching a small game catalogue for: "{query}"

The catalogue is limited, so suggest {count} OTHER real, actually-existing video
games (not fictional, not made up) that GENUINELY fit what they're looking for -
only suggest games you're confident are a strong, direct fit for the theme, not
loose or tangential fits.
Do not suggest any of these games, they're already shown: {existing_titles}

For each game, also give an honest match_score from 0-100 for how directly it
fits the query's theme (e.g. an actual fighting game for a "fighting game"
query should score 85-100; something only tangentially related should score
much lower - be honest, don't inflate this).

Respond ONLY with a JSON array like:
[{{"title": "Exact Game Title", "genre": "Genre", "match_score": 90, "why": "one short friendly sentence"}}, ...]
"""


def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(settings.EMBEDDING_MODEL)
    return _model


class RecommendationEngine:
    def __init__(self, db: Session):
        self.db = db
        self.comparator = PriceComparator()

    def _catalogue(self) -> list[Game]:
        return self.db.query(Game).all()

    def _embed_catalogue(self, games: list[Game]) -> np.ndarray:
        texts = [f"{g.title}. Genre: {g.genre}. {g.description or ''}" for g in games]
        return get_model().encode(texts, normalize_embeddings=True)

    def _enrich_with_cheapshark(self, title: str) -> dict:
        """Look up a thumbnail image and a clickable deal link for one game title."""
        match = self.comparator.find_verified_game(title)
        if not match:
            return {"thumbnail": None, "deal_url": None}
        deal_id = match.get("cheapestDealID")
        return {
            "thumbnail": match.get("thumb"),
            "deal_url": f"https://www.cheapshark.com/redirect?dealID={deal_id}" if deal_id else None,
        }

    def _generate(self, prompt: str, max_tokens: int = 300) -> str | None:
        """Delegates to the shared LLM client (src/core/llm_client.py)."""
        return generate_text(prompt, max_tokens)

    def expand_query(self, query: str) -> str:
        """
        Expands a short/vague query into richer descriptive language before
        embedding. Falls back to the original query unchanged if the
        configured LLM backend is unavailable or the call fails - expansion
        is a nice-to-have, never a hard dependency for search to work.
        """
        expanded = self._generate(QUERY_EXPANSION_PROMPT.format(query=query), max_tokens=150)
        return expanded or query

    def explain_matches(self, original_query: str, results: list[dict]) -> dict[str, str]:
        """
        One batched LLM call that writes a short "why this fits" reason
        per result. Returns {title: explanation}. Falls back to a simple
        templated reason (using genre + score, same data the frontend
        already shows) if the LLM backend is unavailable or the call fails.
        """
        def fallback() -> dict[str, str]:
            return {
                r["title"]: f"Matched on genre and description similarity ({round(r['similarity'] * 100)}% match)."
                for r in results
            }

        if not results:
            return fallback()

        games_block = "\n".join(
            f"- {r['title']} | genre: {r['genre']} | similarity: {r['similarity']}"
            for r in results
        )
        prompt = EXPLANATION_PROMPT.format(query=original_query, games_block=games_block)

        raw_text = self._generate(prompt, max_tokens=500)
        if not raw_text:
            return fallback()

        try:
            raw_text = raw_text.replace("```json", "").replace("```", "").strip()
            explanations = json.loads(raw_text)
            # guard against the model skipping a title - fill any gaps from the fallback
            merged = fallback()
            merged.update(explanations)
            return merged
        except json.JSONDecodeError as e:
            logger.error(f"Could not parse explanation response as JSON, falling back: {e}")
            return fallback()

    def suggest_beyond_catalogue(self, query: str, existing_titles: list[str], count: int = 5) -> list[dict]:
        """
        Asks the LLM to suggest games beyond the local catalogue, then
        verifies each suggested title against CheapShark's real games
        database - any title CheapShark can't find gets dropped, since
        that's our only real check against the LLM hallucinating a game
        that doesn't exist. Returns [] if the LLM is unavailable, since
        this is a pure enhancement (unlike catalogue search, which never
        depends on an LLM at all).
        """
        prompt = EXTERNAL_SUGGESTION_PROMPT.format(
            query=query, count=count, existing_titles=", ".join(existing_titles) or "none"
        )
        raw_text = self._generate(prompt, max_tokens=600)
        if not raw_text:
            return []

        try:
            raw_text = raw_text.replace("```json", "").replace("```", "").strip()
            suggestions = json.loads(raw_text)
        except json.JSONDecodeError as e:
            logger.error(f"Could not parse external suggestions as JSON, skipping: {e}")
            return []

        results = []
        for s in suggestions[:count]:
            title = s.get("title")
            if not title:
                continue
            enrichment = self._enrich_with_cheapshark(title)
            if not enrichment.get("thumbnail"):
                # CheapShark doesn't recognise this title - likely a
                # hallucinated or unfindable game, so skip it rather than
                # show something we can't verify is real
                continue
            match_score = s.get("match_score")
            try:
                similarity = round(float(match_score) / 100, 3) if match_score is not None else None
            except (TypeError, ValueError):
                similarity = None
            results.append({
                "title": title,
                "genre": s.get("genre", ""),
                "similarity": similarity,
                "why": s.get("why", ""),
                "source": "ai_suggested",
                **enrichment,
            })
        return results

    def recommend_by_text(self, query: str, top_k: int = 5, include_external: bool = True) -> list[dict]:
        """Semantic search: free-text query -> most similar games (cosine similarity)."""
        games = self._catalogue()
        if not games:
            return []

        search_query = self.expand_query(query)

        catalogue_embeddings = self._embed_catalogue(games)
        query_embedding = get_model().encode([search_query], normalize_embeddings=True)[0]

        # cosine similarity, since embeddings are normalised this is just a dot product
        scores = catalogue_embeddings @ query_embedding
        top_idx = np.argsort(-scores)[:top_k]
        top_idx = [i for i in top_idx if scores[i] >= MIN_SIMILARITY]

        results = []
        for i in top_idx:
            game = games[i]
            enrichment = self._enrich_with_cheapshark(game.title)
            results.append({
                "title": game.title,
                "genre": game.genre,
                "similarity": round(float(scores[i]), 3),
                "source": "catalogue",
                **enrichment,
            })

        # explain_matches and suggest_beyond_catalogue don't depend on each
        # other - both only need `results` from the embedding search above -
        # so run them at the same time instead of waiting for one Ollama
        # call to finish before starting the next one.
        external = []
        with ThreadPoolExecutor(max_workers=2) as executor:
            explain_future = executor.submit(self.explain_matches, query, results)
            external_future = (
                executor.submit(self.suggest_beyond_catalogue, query, [r["title"] for r in results], 5)
                if include_external else None
            )
            explanations = explain_future.result()
            if external_future:
                external = external_future.result()

        for r in results:
            r["why"] = explanations.get(r["title"], "")
        results.extend(external)

        # rank everything together by score, regardless of source, so a
        # genuinely strong AI-suggested match outranks a weak catalogue one
        results.sort(key=lambda r: r["similarity"] if r["similarity"] is not None else -1, reverse=True)

        # final cutoff across the combined list (catalogue + AI-suggested) -
        # anything under threshold is too weak a fit to be worth showing
        results = [r for r in results if r["similarity"] is not None and r["similarity"] >= MIN_SIMILARITY]

        return results

    def recommend_similar_to(self, game_id: int, top_k: int = 5) -> list[dict]:
        """Given a game the user already owns/likes, find the closest others."""
        games = self._catalogue()
        target = next((g for g in games if g.id == game_id), None)
        if not target:
            return []
        return self.recommend_by_text(f"{target.title} {target.genre} {target.description or ''}", top_k + 1)[1:]

    def cluster_catalogue(self, n_clusters: int = 5) -> dict[int, list[str]]:
        """
        Unsupervised genre discovery: cluster the whole catalogue by embedding
        similarity (K-Means) - same idea as your topic-modeling notebook, applied
        to games instead of documents. Useful for "more like this genre" browsing
        even when our own genre tags are missing/inconsistent.
        """
        games = self._catalogue()
        if len(games) < n_clusters:
            return {}
        embeddings = self._embed_catalogue(games)
        labels = KMeans(n_clusters=n_clusters, n_init=10, random_state=42).fit_predict(embeddings)

        clusters: dict[int, list[str]] = {}
        for label, game in zip(labels, games):
            clusters.setdefault(int(label), []).append(game.title)
        return clusters