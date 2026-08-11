"""
SQLAlchemy engine/session setup. SQLite by default (zero setup, perfect for
a college project); swap DATABASE_URL in .env for Postgres later without
changing any other code.
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from src.core.config import settings

os.makedirs("data", exist_ok=True)

connect_args = {"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {}
engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a session, always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all tables. Call once from scripts/setup_db.py."""
    from src.models import game, price_history, user  # noqa: F401 (register models)
    Base.metadata.create_all(bind=engine)
