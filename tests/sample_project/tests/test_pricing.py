from app.services.pricing import STANDARD_SHIPPING_GROSZE, price_order


def test_small_order_pays_shipping():
    assert price_order([(1, 1000)]) == (STANDARD_SHIPPING_GROSZE, 1000 + STANDARD_SHIPPING_GROSZE)


def test_large_order_ships_free():
    assert price_order([(2, 10000)]) == (0, 20000)
