"""
Module 1: Multi-Store Price Comparison
=======================================
Instead of scraping every store (fragile, against most ToS, and blocked by
anti-bot measures), we use CheapShark (https://apidocs.cheapshark.com/) -
a free, no-API-key aggregator that already indexes Steam, Epic, GOG,
Fanatical, Humble, GreenManGaming, etc. This is the realistic, legal way
a student project does "multi-store price comparison".

CheapShark's own search is weaker than it looks - it can do loose
substring/token matching, so even a correctly-resolved title like
"The Last of Us" can come back matching a completely unrelated game
that just happens to share some letters (e.g. "The Last of Waifus").
find_verified_game() guards against this: it only accepts a candidate
whose title is an EXACT match (case/punctuation-insensitive) to the
resolved title, rather than trusting CheapShark's first/best-ranked
result. If nothing matches exactly, it reports "not found" honestly
instead of silently showing the wrong game.
"""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from src.core.config import settings
from src.core.currency import usd_to_inr
from src.core.llm_client import generate_text
from src.utils.logger import get_logger

logger = get_logger(__name__)

RESOLVE_TITLE_PROMPT = """A user typed this into a game store search box: "{query}"

It may be a slang name, abbreviation, or informal way of referring to a game
(e.g. "gta5" means "Grand Theft Auto V", "botw" means "The Legend of Zelda:
Breath of the Wild"). Figure out what real game they mean and respond with
ONLY the official, exact game title, nothing else - no quotes, no preamble,
no explanation.

If the series has multiple entries (a sequel, remaster, or special edition)
and the user's text doesn't specify which one (no "2", "II", "remastered",
"remake", etc.), default to the EARLIEST entry in the series - but still
use that earliest entry's own real, official store title exactly as it's
actually sold (which may itself include words like "Part I" or "Remake" if
that's genuinely how it's titled - don't strip those off just to sound
simpler). Only pick a later entry if the user's wording actually points to it.

If you're not confident what game this refers to, just respond with the
original text unchanged.
"""


_ROMAN_TO_INT = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8,
    "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15,
    "xvi": 16, "xvii": 17, "xviii": 18, "xix": 19, "xx": 20,
}


def _normalize(s: str) -> str:
    """Lowercase, strip punctuation/symbols, and convert roman numerals to
    digits (so "Grand Theft Auto V" and "Grand Theft Auto 5" compare equal) -
    without doing any loose/partial matching, which is what let unrelated
    games slip through before."""
    s = re.sub(r"[^a-z0-9 ]", "", s.lower())
    s = re.sub(r"\s+", " ", s).strip()
    words = [str(_ROMAN_TO_INT[w]) if w in _ROMAN_TO_INT else w for w in s.split(" ")]
    return " ".join(words)


class PriceComparator:
    def __init__(self):
        self.base_url = settings.CHEAPSHARK_BASE_URL
        # Some public APIs reject requests with no/blank User-Agent
        self.headers = {"User-Agent": "AI-Gaming-Purchase-Assistant/1.0 (student project)"}

    def resolve_title(self, raw_title: str) -> str:
        """Turns a vague/slang/abbreviated search into a real game title before hitting CheapShark."""
        raw_title = raw_title.strip()
        if not raw_title:
            return raw_title
        resolved = generate_text(RESOLVE_TITLE_PROMPT.format(query=raw_title), max_tokens=60)
        if not resolved:
            return raw_title
        # guard against the model wrapping the answer in quotes/punctuation
        return resolved.strip().strip('"').strip("'")

    def find_verified_game(self, title: str, limit: int = 10) -> dict | None:
        """
        Fast path first: tries the raw typed text directly against
        CheapShark (no LLM call) - most correctly-typed titles already
        match exactly, so this skips the slow local-model call entirely
        for the common case. Only falls back to resolve_title() (which
        calls Ollama/Anthropic) if the raw text finds no exact match.
        Returns None (not a guess) if nothing matches exactly either way.
        """
        target_norm = _normalize(title)
        for candidate in self.search_game(title, limit=limit):
            candidate_title = candidate.get("external") or candidate.get("title") or ""
            if _normalize(candidate_title) == target_norm:
                return candidate

        # slow path: only reached if the raw text didn't already match
        resolved_title = self.resolve_title(title)
        if resolved_title.lower() == title.strip().lower():
            return None
        resolved_norm = _normalize(resolved_title)
        for candidate in self.search_game(resolved_title, limit=limit):
            candidate_title = candidate.get("external") or candidate.get("title") or ""
            if _normalize(candidate_title) == resolved_norm:
                return candidate
        return None

    def search_game(self, title: str, limit: int = 10) -> list[dict]:
        """Search for a game by title across all indexed stores."""
        try:
            resp = requests.get(
                f"{self.base_url}/games",
                params={"title": title, "limit": limit},
                headers=self.headers,
                timeout=10,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            logger.error(f"CheapShark search failed for '{title}': {e}")
            return []

    def get_deals_for_game(self, cheapshark_gameid: str) -> dict:
        """Get every store's current price for one specific game (by its CheapShark gameID)."""
        try:
            resp = requests.get(
                f"{self.base_url}/games", params={"id": cheapshark_gameid}, headers=self.headers, timeout=10
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            logger.error(f"CheapShark deal lookup failed for id {cheapshark_gameid}: {e}")
            return {}

    def search_candidates(self, title: str, limit: int = 6) -> list[dict]:
        """
        Returns real CheapShark candidates (not a single guess) for the
        user to pick from - combines results from the LLM-resolved title
        and the raw typed text, deduplicated by gameID. This is the
        "did you mean?" alternative to find_verified_game()'s
        single-guess exact match, for use where showing a picker is
        preferable to silently guessing or silently failing.
        """
        resolved_title = self.resolve_title(title)
        queries = [resolved_title] if resolved_title.lower() == title.strip().lower() else [resolved_title, title]

        seen_ids = set()
        candidates = []
        for query in queries:
            for c in self.search_game(query, limit=limit):
                gid = c.get("gameID")
                if not gid or gid in seen_ids:
                    continue
                seen_ids.add(gid)
                candidates.append({
                    "game_id": gid,
                    "title": c.get("external") or c.get("title") or query,
                    "thumbnail": c.get("thumb"),
                })
                if len(candidates) >= limit:
                    break
            if len(candidates) >= limit:
                break
        return candidates

    STEAM_STORE_ID = "1"  # CheapShark's storeID for Steam
    GOG_STORE_IDS = {"7", "23"}  # CheapShark has used both IDs for GOG over time
    EPIC_STORE_IDS = {"25"}  # CheapShark's storeID for Epic Games Store

    def _get_steam_india_price(self, steam_app_id) -> dict | None:
        """
        Steam sets real region-specific prices for India (not just a
        currency conversion of the US price) - this calls Steam's own
        public storefront endpoint with cc=in to get that actual price,
        instead of estimating via exchange rate. Returns None if the
        lookup fails or the game has no India-region listing.
        """
        if not steam_app_id:
            return None
        try:
            resp = requests.get(
                "https://store.steampowered.com/api/appdetails",
                params={"appids": steam_app_id, "cc": "in", "filters": "price_overview"},
                timeout=5,
            )
            resp.raise_for_status()
            app_data = resp.json().get(str(steam_app_id), {})
            if not app_data.get("success"):
                return None
            price_overview = app_data.get("data", {}).get("price_overview")
            if not price_overview:
                return None  # e.g. free game, or not sold in this region
            return {
                "price": price_overview["final"] / 100,
                "retail_price": price_overview["initial"] / 100,
            }
        except Exception as e:
            logger.error(f"Steam India price lookup failed for appID {steam_app_id}: {e}")
            return None

    def _get_gog_india_price(self, title: str) -> dict | None:
        """
        Unlike Steam, CheapShark doesn't give us GOG's own product ID, so
        this first has to search GOG's own catalog by title - verified
        with the same exact-match discipline as find_verified_game(), to
        avoid pulling a wrong game's price - then fetches that product's
        real India-region price. GOG's API here is community-documented
        rather than officially supported, so any failure just falls back
        to the USD-converted estimate elsewhere; this never breaks the
        app if GOG changes something.
        """
        try:
            search_resp = requests.get(
                "https://catalog.gog.com/v1/catalog",
                params={"query": f"like:{title}", "limit": 5, "order": "desc:score"},
                timeout=5,
            )
            search_resp.raise_for_status()
            products = search_resp.json().get("products", [])
            target_norm = _normalize(title)
            match = next((p for p in products if _normalize(p.get("title", "")) == target_norm), None)
            if not match or not match.get("id"):
                return None

            price_resp = requests.get(
                f"https://api.gog.com/products/{match['id']}/prices", params={"countryCode": "IN"}, timeout=5
            )
            price_resp.raise_for_status()
            prices = price_resp.json().get("_embedded", {}).get("prices", [])
            if not prices:
                return None

            def _parse_amount(v):
                if v is None:
                    return None
                if isinstance(v, (int, float)):
                    return float(v)
                digits = re.sub(r"[^0-9.]", "", str(v))
                return float(digits) if digits else None

            entry = prices[0]
            final_amount = _parse_amount(entry.get("finalPrice") or entry.get("price"))
            base_amount = _parse_amount(entry.get("basePrice")) or final_amount
            if final_amount is None:
                return None
            return {"price": final_amount, "retail_price": base_amount}
        except Exception as e:
            logger.error(f"GOG India price lookup failed for '{title}': {e}")
            return None

    def _get_epic_india_price(self, title: str) -> dict | None:
        """
        Confirmed by direct comparison that Epic sets a real India price
        (not just a USD conversion) - our earlier estimate for GTA V came
        out meaningfully higher than Epic's actual listed India price.
        Like GOG, CheapShark gives us no Epic product ID, so this queries
        Epic's own storefront GraphQL endpoint (the same one their website
        frontend calls) by title, verified with the same exact-match
        discipline used everywhere else. This endpoint is unofficial and
        undocumented (more so than Steam/GOG's), so this is genuinely
        best-effort - any failure just falls back to the USD-converted
        estimate, same as everywhere else.
        """
        query = """
        query searchStoreQuery($country: String!, $keywords: String, $count: Int) {
          Catalog {
            searchStore(country: $country, keywords: $keywords, count: $count) {
              elements {
                title
                price(country: $country) {
                  totalPrice {
                    discountPrice
                    originalPrice
                    currencyCode
                  }
                }
              }
            }
          }
        }
        """
        try:
            resp = requests.post(
                "https://store.epicgames.com/graphql",
                json={"query": query, "variables": {"country": "IN", "keywords": title, "count": 5}},
                timeout=6,
            )
            resp.raise_for_status()
            elements = (
                resp.json().get("data", {}).get("Catalog", {}).get("searchStore", {}).get("elements", [])
            )
            target_norm = _normalize(title)
            match = next((e for e in elements if _normalize(e.get("title", "")) == target_norm), None)
            if not match:
                return None
            total_price = (match.get("price") or {}).get("totalPrice") or {}
            if total_price.get("currencyCode") != "INR":
                return None  # didn't get back an India-region price - don't guess
            discount_price = total_price.get("discountPrice")
            original_price = total_price.get("originalPrice")
            if discount_price is None:
                return None
            # Epic returns amounts in hundredths (paise), same convention as Steam
            return {
                "price": float(discount_price) / 100,
                "retail_price": float(original_price or discount_price) / 100,
            }
        except Exception as e:
            logger.error(f"Epic India price lookup failed for '{title}': {e}")
            return None

    def _build_offer(self, d: dict, real_prices_by_store: dict) -> dict:
        """One store's offer - uses a real India price if we have one for this store, else the USD-converted estimate."""
        real_price = real_prices_by_store.get(str(d["storeID"]))
        if real_price:
            price, retail_price, is_real_inr = real_price["price"], real_price["retail_price"], True
        else:
            price, retail_price, is_real_inr = usd_to_inr(float(d["price"])), usd_to_inr(float(d["retailPrice"])), False
        return {
            "store_id": d["storeID"],
            "price": price,
            "retail_price": retail_price,
            "is_real_inr": is_real_inr,
            "savings_percent": round(float(d["savings"]), 1),
            "deal_id": d["dealID"],
        }

    def _get_real_prices_by_store(self, deals: list[dict], title: str, steam_app_id) -> dict:
        """
        Only calls each store's real-price API if that store actually
        appears in this game's deals, and runs them all at the same time
        (not one after another) - each of these is a separate network
        call to a different service, so waiting for them sequentially
        just adds up their latencies for no reason.
        """
        store_ids_present = {str(d["storeID"]) for d in deals}
        jobs = {}
        if self.STEAM_STORE_ID in store_ids_present:
            jobs[self.STEAM_STORE_ID] = lambda: {self.STEAM_STORE_ID: self._get_steam_india_price(steam_app_id)}
        if store_ids_present & self.GOG_STORE_IDS:
            jobs["gog"] = lambda: {sid: self._get_gog_india_price(title) for sid in self.GOG_STORE_IDS}
        if store_ids_present & self.EPIC_STORE_IDS:
            jobs["epic"] = lambda: {sid: self._get_epic_india_price(title) for sid in self.EPIC_STORE_IDS}

        if not jobs:
            return {}

        real_prices = {}
        with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
            futures = [executor.submit(job) for job in jobs.values()]
            for future in as_completed(futures):
                try:
                    for store_id, price in future.result().items():
                        if price:
                            real_prices[store_id] = price
                except Exception as e:
                    logger.error(f"A real-price lookup thread failed: {e}")
        return real_prices

    def get_offers_by_id(self, game_id: str) -> list[dict] | None:
        """Same as all_offers(), but for a specific already-chosen CheapShark gameID - no searching/guessing involved."""
        details = self.get_deals_for_game(game_id)
        deals = details.get("deals", [])
        if not deals:
            return None
        info = details.get("info", {})
        real_prices = self._get_real_prices_by_store(deals, info.get("title", ""), info.get("steamAppID"))
        offers = [
            {"title": info.get("title", ""), "thumbnail": info.get("thumb"), **self._build_offer(d, real_prices)}
            for d in deals
        ]
        offers.sort(key=lambda o: o["price"])
        return offers

    def cheapest_offer(self, title: str) -> dict | None:
        """Convenience: return just the single cheapest legitimate current offer."""
        game = self.find_verified_game(title)
        if not game:
            return None
        details = self.get_deals_for_game(game["gameID"])
        deals = details.get("deals", [])
        if not deals:
            return None
        info = details.get("info", {})
        real_prices = self._get_real_prices_by_store(deals, info.get("title", title), info.get("steamAppID"))
        cheapest = min(deals, key=lambda d: float(d["price"]))
        return {"title": info.get("title", title), "thumbnail": info.get("thumb"), **self._build_offer(cheapest, real_prices)}

    def all_offers(self, title: str) -> list[dict] | None:
        """Return every store's current offer for this title, cheapest first."""
        game = self.find_verified_game(title)
        if not game:
            return None
        details = self.get_deals_for_game(game["gameID"])
        deals = details.get("deals", [])
        if not deals:
            return None

        info = details.get("info", {})
        game_title = info.get("title", title)
        thumbnail = info.get("thumb") or game.get("thumb")
        real_prices = self._get_real_prices_by_store(deals, game_title, info.get("steamAppID"))
        offers = [
            {"title": game_title, "thumbnail": thumbnail, **self._build_offer(d, real_prices)}
            for d in deals
        ]
        offers.sort(key=lambda o: o["price"])
        return offers