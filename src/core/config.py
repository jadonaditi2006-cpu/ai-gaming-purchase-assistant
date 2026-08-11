"""
Central configuration for the whole app.
Loads values from a .env file so secrets never get hard-coded / committed.
"""
import os
from dotenv import load_dotenv

load_dotenv(override=True)


class Settings:
    APP_NAME: str = "AI Gaming Purchase Assistant"
    DEBUG: bool = os.getenv("DEBUG", "True") == "True"

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")

    # Public, no-key-required game APIs used instead of scraping stores directly
    CHEAPSHARK_BASE_URL: str = "https://www.cheapshark.com/api/1.0"
    GAMERPOWER_BASE_URL: str = "https://www.gamerpower.com/api"

    # Optional: only needed for the LLM-powered Purchase Advisor (module 7).
    # Works fine without a key too -> falls back to rule-based reasoning.
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")

    # Which LLM backend the recommendations engine's LLM helpers use:
    # "ollama" (free, local, requires Ollama running - see https://ollama.com)
    # or "anthropic" (requires ANTHROPIC_API_KEY + billing credits).
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "ollama")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.2")

    # Embedding model used for semantic search / recommendations / review analysis
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")


settings = Settings()