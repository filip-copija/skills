from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_webhook_rejects_bad_signature():
    response = client.post("/payments/webhook", json={"order_id": 1}, headers={"X-Signature": "bad"})
    assert response.status_code == 401
