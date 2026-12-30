import hashlib
import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app import config
from app.db import get_session
from app.models import Order

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/webhook", status_code=204)
async def payment_webhook(
    request: Request,
    x_signature: str = Header(),
    session: Session = Depends(get_session),
) -> None:
    body = await request.body()
    expected = hmac.new(config.PAYMENT_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, x_signature):
        raise HTTPException(status_code=401, detail="Invalid signature")
    order = session.get(Order, (await request.json())["order_id"])
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    order.paid_at = order.paid_at or datetime.now(timezone.utc)
    session.commit()
