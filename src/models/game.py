"""ORM model for a game we track (title, genre, description used for embeddings)."""
from sqlalchemy import Column, Integer, String, Text, DateTime
from datetime import datetime
from src.core.database import Base


class Game(Base):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(255), nullable=False, index=True)
    genre = Column(String(120), nullable=True)
    description = Column(Text, nullable=True)          # used to build embeddings
    cheapshark_gameid = Column(String(50), nullable=True, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
