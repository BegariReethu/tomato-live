from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)
def test_payment_webhook_rejects_invalid_signature():
    response = client.post(
        "/api/payments/webhook",
        headers={
            "X-Signature": "t=1766500000,v1=invalidsignature"
        },
        json={
            "id": "pytest-invalid-payment",
            "type": "payment.succeeded",
            "data": {
                "order_id": 21,
                "amount": 400
            }
        }
    )
    assert response.status_code in (400, 401)
def test_payment_webhook_rejects_expired_timestamp():
    response = client.post(
        "/api/payments/webhook",
        headers={
            "X-Signature": "t=1766500000,v1=invalidsignature"
        },
        json={
            "id": "pytest-expired-payment",
            "type": "payment.succeeded",
            "data": {
                "order_id": 21,
                "amount": 400
            }
        }
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Webhook timestamp expired"