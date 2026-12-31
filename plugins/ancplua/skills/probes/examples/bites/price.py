def total(prices):
    """Orders from 100 on get ten percent off."""
    whole = sum(prices)
    return whole * 0.9 if whole >= 100 else whole
