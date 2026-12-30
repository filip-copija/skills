from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(gt=0)
    unit_price_grosze: int = Field(ge=0)


class OrderIn(BaseModel):
    customer_email: str = Field(min_length=3, max_length=255)
    items: list[ItemIn] = Field(min_length=1)


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_email: str
    shipping_grosze: int
    total_grosze: int
    paid_at: datetime | None
