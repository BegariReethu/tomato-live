import uuid
from fastapi.testclient import TestClient
from app.main import app
from app.eval import create_token
client = TestClient(app)
def test_customer_cannot_access_another_customers_order():
    owner_token = create_token(1, "customer")
    other_token = create_token(999999, "customer")
    key = f"pytest-access-{uuid.uuid4().hex}"
    created = client.post(
        "/api/orders",
        headers={
            "Authorization": f"Bearer {owner_token}",
            "Idempotency-Key": key
        },
        json={
            "customer_id": 1,
            "restaurant_id": 1,
            "total": 250
        }
    )
    assert created.status_code == 200
    order_id = created.json()["id"]
    response = client.get(
        f"/api/orders/{order_id}",
        headers={
            "Authorization": f"Bearer {other_token}"
        }
    )
    assert response.status_code == 403
