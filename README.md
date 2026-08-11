# AI Gaming Purchase Assistant

BCA Summer Training Project — combines FastAPI (backend), Streamlit
(frontend), and NLP/embeddings (from your AI course) to give gamers a
single "buy now / wait / claim free version" recommendation.

## What maps to what

| Synopsis Module | Code | AI course notebook it reuses |
|---|---|---|
| 1. Multi-Store Price Comparison | `src/modules/price_comparison/` | — (CheapShark public API) |
| 2. AI Discount Prediction | `src/modules/discount_prediction/` | statistical heuristic (upgradeable) |
| 3. Seller Legitimacy Analyzer | `src/modules/seller_analyzer/` | Tokens & Embeddings, Semantic Search |
| 4. Free Game & Giveaway Tracker | `src/modules/giveaway_tracker/` | — (GamerPower public API) |
| 5. Wishlist & Smart Alerts | `src/modules/wishlist/` | — |
| 6. Report Generation | `src/modules/report/` | — (Plotly) |
| Recommendation Engine | `src/modules/recommendations/` | Embeddings, Semantic Search, Clustering |
| Personalized Purchase Advisor | `src/modules/purchase_advisor/` | Prompt Engineering, Adv. text generation |

We use two free, no-API-key public APIs instead of scraping stores directly
(scraping Steam/Epic/etc. breaks their Terms of Service and is fragile):
- **CheapShark** — real-time prices across many legit stores
- **GamerPower** — live giveaways across Epic, Steam, GOG, Prime Gaming

## 1. Open in VS Code

```
File → Open Folder → select ai-gaming-purchase-assistant
```

Install the Python extension if you haven't already.

## 2. Create a virtual environment

In the VS Code terminal (View → Terminal):

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate
```

Select this venv as your interpreter: `Ctrl+Shift+P` → "Python: Select
Interpreter" → pick the one inside `venv`.

## 3. Install dependencies

```bash
pip install -r requirements.txt
```

(First install downloads a small sentence-transformers model the first
time it runs — needs internet once.)

## 4. Configure environment

```bash
copy .env.example .env      # Windows
cp .env.example .env        # Mac/Linux
```

Leave `ANTHROPIC_API_KEY` blank if you don't have one — the Purchase
Advisor falls back to rule-based logic automatically.

## 5. Create & seed the database

```bash
python scripts/setup_db.py
```

This creates `data/app.db` (SQLite) and loads `data/sample_games.csv`
plus 60 days of simulated price history per game, so every module has
data to demo immediately.

## 6. Run the backend

```bash
uvicorn main:app --reload
```

Open **http://127.0.0.1:8000/docs** — every module is a working, testable
endpoint here.

## 7. Run the frontend (new terminal, same venv)

```bash
streamlit run frontend/app.py
```

Opens automatically at **http://localhost:8501**.

## 8. Run tests

```bash
pytest
```

## Folder structure

```
ai-gaming-purchase-assistant/
├── main.py                  # FastAPI entry point
├── frontend/app.py          # Streamlit UI
├── data/
│   ├── sample_games.csv     # seed catalogue
│   └── app.db                # created by setup_db.py (gitignored)
├── scripts/setup_db.py      # create + seed database
├── src/
│   ├── core/                # config.py, database.py
│   ├── models/               # game.py, price_history.py, user.py (SQLAlchemy)
│   ├── api/routes.py         # all endpoints
│   ├── modules/
│   │   ├── price_comparison/
│   │   ├── discount_prediction/
│   │   ├── seller_analyzer/
│   │   ├── giveaway_tracker/
│   │   ├── wishlist/
│   │   ├── report/
│   │   ├── recommendations/
│   │   └── purchase_advisor/
│   └── utils/
└── tests/
```

## Suggested next sprints (matches Agile plan in your synopsis)

- **Sprint 1 (done here):** scaffold + all 6 synopsis modules working end-to-end on sample/live data.
- **Sprint 2:** replace the price-history heuristic with a real scikit-learn model once you're logging real daily prices (see TODO in `predictor.py`).
- **Sprint 3:** swap SQLite → PostgreSQL, add a scheduled job (cron / Celery) to log prices daily instead of on-demand.
- **Sprint 4:** polish the Streamlit UI or replace it with a React dashboard if you want to match the synopsis's "React.js" option exactly.
- **Sprint 5:** add user auth so wishlist/alerts are per real user instead of by name string.
