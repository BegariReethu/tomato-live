from fastapi.testclient import TestClient
from app.main import app
from app.eval import create_token
client = TestClient(app)
def test_nonexistent_order_returns_404():
    token = create_token(1, "customer")
    response = client.get(
        "/api/orders/99999999",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Order not found"
