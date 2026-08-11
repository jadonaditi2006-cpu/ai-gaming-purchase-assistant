"""
Module 4: Free Game & Giveaway Tracker
========================================
Uses GamerPower (https://www.gamerpower.com/api-read) - a free, no-key API
that already aggregates live giveaways from Epic Games Store, Steam,
GOG, Prime Gaming, Ubisoft and more. This replaces per-store scraping.
"""
import requests
from datetime import datetime
from src.core.config import settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


class GiveawayTracker:
    def __init__(self):
        self.base_url = settings.GAMERPOWER_BASE_URL
        self.headers = {"User-Agent": "AI-Gaming-Purchase-Assistant/1.0 (student project)"}

    def get_active_giveaways(self, platform: str | None = None) -> list[dict]:
        """
        platform: optional filter e.g. 'epic-games-store', 'steam', 'pc',
        'gog', 'ps4', 'xbox-one' (see GamerPower docs for exact slugs).
        """
        params = {"type": "game"}
        if platform:
            params["platform"] = platform
        try:
            resp = requests.get(f"{self.base_url}/giveaways", params=params, headers=self.headers, timeout=10)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            logger.error(f"GamerPower fetch failed: {e}")
            return []

    def expiring_soon(self, days: int = 3) -> list[dict]:
        """Filter giveaways whose end_date is within `days` days from now."""
        giveaways = self.get_active_giveaways()
        soon = []
        for g in giveaways:
            end_date = g.get("end_date")
            if not end_date or end_date == "N/A":
                continue
            try:
                end = datetime.strptime(end_date, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if (end - datetime.utcnow()).days <= days:
                soon.append(g)
        return soon
