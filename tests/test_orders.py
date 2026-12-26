import uuid
from fastapi.testclient import TestClient
from app.main import app
from app.eval import create_token
client = TestClient(app)
customer_token = create_token(1, "customer")
def test_create_order():
    key = f"pytest-order-{uuid.uuid4().hex}"
    response = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {customer_token}",
            "Idempotency-Key": key
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": 250
        }
    )
    assert response.status_code == 200
    assert response.json()["customer_id"] == 1
    assert response.json()["status"] == "PLACED"
def test_order_idempotency():
    key = f"pytest-idempotency-{uuid.uuid4().hex}"
    headers = {
        "Authorization": f"Bearer {customer_token}",
        "Idempotency-Key": key
    }
    payload = {
        "customer_id": 1,
        "restaurant_id": 1,
        "total": 350
    }
    first = client.post(
        "/api/orders",
        headers=headers,
        json=payload
    )
    second = client.post(
        "/api/orders",
        headers=headers,
        json=payload
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
def test_order_cannot_be_marked_ready_before_acceptance():
    key = f"pytest-state-{uuid.uuid4().hex}"

    create_response = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {customer_token}",
            "Idempotency-Key": key
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": 250
        }
    )

    order_id = create_response.json()["id"]

    restaurant_token = create_token(1, "restaurant")

    response = client.post(
        f"/api/orders/{order_id}/status",
        headers={
            "Authorization": f"Bearer {restaurant_token}"
        },
        json={"status": "READY"}
    )

    assert response.status_code == 400