from src.core.database import SessionLocal, init_db
from src.modules.discount_prediction.predictor import DiscountPredictor


def test_predict_no_data_returns_message():
    init_db()
    db = SessionLocal()
    result = DiscountPredictor(db).predict(game_id=999999)
    db.close()
    assert result["verdict"] == "NOT_ENOUGH_DATA"
