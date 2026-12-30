import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "test-only"
