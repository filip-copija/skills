import logging

from fastapi import FastAPI
from sqlalchemy import text

from app import config
from app.db import engine
from app.routers import orders, payments

logging.basicConfig(level=config.LOG_LEVEL)

app = FastAPI(title="orders-api", docs_url=None if config.APP_ENV == "production" else "/docs")
app.include_router(orders.router)
app.include_router(payments.router)


@app.get("/health")
def health() -> dict[str, str]:
    with engine.connect() as connection:
        connection.execute(text("select 1"))
    return {"status": "ok"}
