
import hashlib
import hmac
import json
import time
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token

client = TestClient(app)

WEBHOOK_SECRET = "whsec_aiopen_r2_test"


def create_test_order(total):
    token = create_token(1, "customer")

    response = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": f"payment-test-{uuid.uuid4().hex}"
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": total
        }
    )

    assert response.status_code in (200, 201)
    return response.json()["id"]


def send_signed_webhook(payload):
    timestamp = str(int(time.time()))

    raw_body = json.dumps(
        payload,
        separators=(",", ":")
    ).encode()

    signed_payload = timestamp.encode() + b"." + raw_body

    signature = hmac.new(
        WEBHOOK_SECRET.encode(),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    return client.post(
        "/api/payments/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Signature": f"t={timestamp},v1={signature}"
        }
    )


def test_successful_payment_webhook():
    order_id = create_test_order(250)

    payload = {
        "id": f"pytest-payment-{uuid.uuid4().hex}",
        "type": "payment.succeeded",
        "data": {
            "order_id": order_id,
            "amount": 250
        }
    }

    response = send_signed_webhook(payload)

    assert response.status_code == 200
    assert response.json()["message"] == "Payment processed successfully"
    assert response.json()["payment_status"] == "SUCCESS"


def test_duplicate_payment_webhook():
    order_id = create_test_order(350)

    payload = {
        "id": f"pytest-payment-{uuid.uuid4().hex}",
        "type": "payment.succeeded",
        "data": {
            "order_id": order_id,
            "amount": 350
        }
    }

    first_response = send_signed_webhook(payload)
    second_response = send_signed_webhook(payload)

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert second_response.json()["message"] == "Webhook already processed"


def test_payment_amount_mismatch():
    order_id = create_test_order(500)

    payload = {
        "id": f"pytest-payment-{uuid.uuid4().hex}",
        "type": "payment.succeeded",
        "data": {
            "order_id": order_id,
            "amount": 100
        }
    }

    response = send_signed_webhook(payload)

    assert response.status_code == 400
    assert response.json()["detail"] == "Payment amount does not match order total"
def test_payment_webhook_rejects_invalid_signature():
    payload = {
        "id": f"pytest-invalid-{uuid.uuid4().hex}",
        "type": "payment.succeeded",
        "data": {
            "order_id": 1,
            "amount": 250
        }
    }

    response = client.post(
        "/api/payments/webhook",
        content=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Signature": "t=1798102931,v1=invalidsignature"
        }
    )

    assert response.status_code == 401