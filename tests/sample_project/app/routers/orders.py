from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Order, OrderItem
from app.schemas import OrderIn, OrderOut
from app.services.pricing import price_order

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderOut, status_code=201)
def create_order(payload: OrderIn, session: Session = Depends(get_session)) -> Order:
    shipping, total = price_order([(i.quantity, i.unit_price_grosze) for i in payload.items])
    order = Order(
        customer_email=payload.customer_email,
        shipping_grosze=shipping,
        total_grosze=total,
        items=[OrderItem(**item.model_dump()) for item in payload.items],
    )
    session.add(order)
    session.commit()
    return order


@router.get("/{order_id}", response_model=OrderOut)
def read_order(order_id: int, session: Session = Depends(get_session)) -> Order:
    order = session.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order
