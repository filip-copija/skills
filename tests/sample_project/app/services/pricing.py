from app import config

STANDARD_SHIPPING_GROSZE = 1499


def shipping_cost(items_total: int) -> int:
    return 0 if items_total >= config.FREE_SHIPPING_FROM else STANDARD_SHIPPING_GROSZE


def price_order(items: list[tuple[int, int]]) -> tuple[int, int]:
    """Return (shipping, total) in grosze for (quantity, unit_price) pairs."""
    items_total = sum(quantity * price for quantity, price in items)
    shipping = shipping_cost(items_total)
    return shipping, items_total + shipping
