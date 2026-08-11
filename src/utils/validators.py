def is_valid_price(value) -> bool:
    try:
        return float(value) >= 0
    except (TypeError, ValueError):
        return False

def is_non_empty_str(value) -> bool:
    return isinstance(value, str) and len(value.strip()) > 0
