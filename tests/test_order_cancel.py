
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token

client = TestClient(app)


def test_customer_can_cancel_placed_order():
    token = create_token(1, "customer")

    created = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {token}",
            "Idempotency-Key": f"pytest-cancel-{uuid.uuid4().hex}"
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": 250
        }
    )

    print("ORDER CREATION:", created.status_code, created.text)
    assert created.status_code in (200, 201)

    order_id = created.json()["id"]

    response = client.post(
        f"/api/orders/{order_id}/cancel",
        headers={
            "Authorization": f"Bearer {token}"
        }
    )

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
