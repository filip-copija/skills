import os

DATABASE_URL = os.environ["DATABASE_URL"]
PAYMENT_WEBHOOK_SECRET = os.environ["PAYMENT_WEBHOOK_SECRET"]
APP_ENV = os.getenv("APP_ENV", "development")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
FREE_SHIPPING_FROM = int(os.getenv("FREE_SHIPPING_FROM", "20000"))
