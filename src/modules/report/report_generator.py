"""
Module 6: Report Generation (Historical Price Analysis) - mandatory module.
Produces the lowest / highest / average price numbers plus an interactive
Plotly graph, straight from the PriceHistory table.
"""
import plotly.graph_objects as go
from sqlalchemy.orm import Session
from src.models.price_history import PriceHistory
from src.models.game import Game


class ReportGenerator:
    def __init__(self, db: Session):
        self.db = db

    def summary(self, game_id: int) -> dict:
        rows = (
            self.db.query(PriceHistory)
            .filter(PriceHistory.game_id == game_id)
            .order_by(PriceHistory.recorded_at.asc())
            .all()
        )
        if not rows:
            return {}
        prices = [r.price for r in rows]
        game = self.db.query(Game).get(game_id)
        return {
            "title": game.title if game else f"Game #{game_id}",
            "lowest": min(prices),
            "highest": max(prices),
            "average": round(sum(prices) / len(prices), 2),
            "data_points": len(prices),
        }

    def price_history_figure(self, game_id: int) -> go.Figure:
        """Returns a Plotly figure - render with st.plotly_chart() in the frontend,
        or fig.write_html() / fig.to_json() from a FastAPI route."""
        rows = (
            self.db.query(PriceHistory)
            .filter(PriceHistory.game_id == game_id)
            .order_by(PriceHistory.recorded_at.asc())
            .all()
        )
        dates = [r.recorded_at for r in rows]
        prices = [r.price for r in rows]

        fig = go.Figure()
        fig.add_trace(go.Scatter(x=dates, y=prices, mode="lines+markers", name="Price"))
        fig.update_layout(
            title="Price History",
            xaxis_title="Date",
            yaxis_title="Price",
            template="plotly_white",
        )
        return fig
