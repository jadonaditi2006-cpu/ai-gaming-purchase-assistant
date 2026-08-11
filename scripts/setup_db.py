"""
Run once to create the database and seed it with sample games (so the
Recommendation Engine / Discount Prediction / Report demos work immediately
without you needing to scrape or type data in by hand).

Usage:  python scripts/setup_db.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import csv
import random
from datetime import datetime, timedelta

from src.core.database import init_db, SessionLocal
from src.models.game import Game
from src.models.price_history import PriceHistory


def seed_games(db):
    with open("data/sample_games.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if not db.query(Game).filter(Game.title == row["title"]).first():
                db.add(Game(title=row["title"], genre=row["genre"], description=row["description"]))
    db.commit()


def seed_price_history(db):
    """Fake 60 days of price history per game so DiscountPredictor/ReportGenerator have data.
    Replace this with real logged prices (see PriceComparator) once you're pulling live data daily."""
    for game in db.query(Game).all():
        if db.query(PriceHistory).filter(PriceHistory.game_id == game.id).first():
            continue
        base_price = round(random.uniform(10, 60), 2)
        for day in range(60, 0, -1):
            discount = random.choice([0, 0, 0, 0.25, 0.5, 0.75])  # occasional sale
            price = round(base_price * (1 - discount), 2)
            db.add(PriceHistory(
                game_id=game.id,
                store_name="Steam",
                price=price,
                retail_price=base_price,
                discount_percent=discount * 100,
                recorded_at=datetime.utcnow() - timedelta(days=day),
            ))
    db.commit()


if __name__ == "__main__":
    init_db()
    db = SessionLocal()
    seed_games(db)
    seed_price_history(db)
    db.close()
    print("Database created and seeded. See data/app.db")
