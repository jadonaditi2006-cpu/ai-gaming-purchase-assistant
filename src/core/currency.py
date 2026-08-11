"""
CheapShark's API always returns real prices in USD - there's no way to
request another currency from them. Multiple modules were displaying
those numbers with a rupee symbol without actually converting them,
which is wrong. This does a real conversion using a free, no-API-key
exchange rate service (frankfurter.app, backed by the European Central
Bank's daily reference rates), cached in memory for an hour so we're
not hitting it on every single request.

Note: this only applies to CheapShark-sourced prices. The local demo
catalogue's price_history table (see scripts/setup_db.py) is synthetic
random data for demo purposes, not real currency-denominated prices, so
there's nothing meaningful to convert there.
"""
import time

import requests

from src.utils.logger import get_logger

logger = get_logger(__name__)

_cache = {"rate": None, "fetched_at": 0}
_CACHE_TTL_SECONDS = 3600
_FALLBACK_RATE = 83.0  # used only if the live rate can't be fetched at all


def _get_usd_to_inr_rate() -> float:
    now = time.time()
    if _cache["rate"] and (now - _cache["fetched_at"] < _CACHE_TTL_SECONDS):
        return _cache["rate"]
    try:
        resp = requests.get(
            "https://api.frankfurter.app/latest", params={"from": "USD", "to": "INR"}, timeout=5
        )
        resp.raise_for_status()
        rate = resp.json()["rates"]["INR"]
        _cache["rate"] = rate
        _cache["fetched_at"] = now
        return rate
    except Exception as e:
        logger.error(f"Live USD->INR rate fetch failed, using fallback rate: {e}")
        return _cache["rate"] or _FALLBACK_RATE


def usd_to_inr(amount: float) -> float:
    """Converts a real USD amount (e.g. from CheapShark) to INR, rounded to 2 decimals."""
    return round(amount * _get_usd_to_inr_rate(), 2)