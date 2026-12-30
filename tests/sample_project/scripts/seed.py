from app.db import SessionLocal
from app.models import Order, OrderItem
from app.services.pricing import price_order


def main() -> None:
    items = [("Kawa ziarnista 1 kg", 2, 8900), ("Filtry papierowe", 1, 1900)]
    shipping, total = price_order([(quantity, price) for _, quantity, price in items])
    with SessionLocal() as session:
        session.add(
            Order(
                customer_email="klient@example.com",
                shipping_grosze=shipping,
                total_grosze=total,
                items=[OrderItem(name=n, quantity=q, unit_price_grosze=p) for n, q, p in items],
            )
        )
        session.commit()
    print("Seeded 1 order")


if __name__ == "__main__":
    main()
