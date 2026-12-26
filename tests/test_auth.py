from fastapi.testclient import TestClient
from app.main import app
from app.eval import create_token
client = TestClient(app)
def test_rider_offers_requires_authentication():
    response = client.get("/api/riders/15/offers")
    assert response.status_code == 401
def test_customer_cannot_access_rider_offers():
    token = create_token(1, "customer")
    response = client.get(
        "/api/riders/15/offers",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 403
