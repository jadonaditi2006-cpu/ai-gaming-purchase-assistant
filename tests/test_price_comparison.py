from src.modules.price_comparison.comparator import PriceComparator


def test_search_game_returns_list():
    results = PriceComparator().search_game("Hollow Knight", limit=3)
    assert isinstance(results, list)
