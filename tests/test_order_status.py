import uuid
from fastapi.testclient import TestClient
from app.main import app
from app.eval import create_token
client = TestClient(app)
def test_placed_order_cannot_move_directly_to_ready():
    customer_token = create_token(1, "customer")
    restaurant_token = create_token(1, "restaurant")
    created = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {customer_token}",
            "Idempotency-Key": f"pytest-status-{uuid.uuid4().hex}"
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": 250
        }
    )
    assert created.status_code == 200
    order_id = created.json()["id"]
    response = client.post(
        f"/api/orders/{order_id}/status",
        headers={
            "Authorization": f"Bearer {restaurant_token}"
        },
        json={"status": "READY"}
    )
    assert response.status_code == 400
    assert "Invalid status transition" in response.json()["detail"]
