
from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token

client = TestClient(app)


def test_tracking_requires_authentication():
    response = client.get("/api/orders/21/track")

    assert response.status_code == 401


def test_tracking_rejects_unrelated_customer():
    token = create_token(999999, "customer")

    response = client.get(
        "/api/orders/21/track",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403


def test_tracking_nonexistent_order_returns_404():
    token = create_token(1, "customer")

    response = client.get(
        "/api/orders/999999/track",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 404
def test_tracking_returns_sse_event_for_delivered_order():
    from app.database import SessionLocal
    from app.models import Order

    db = SessionLocal()

    try:
        order = db.query(Order).filter(Order.id == 21).first()
        order.status = "DELIVERED"
        order.rider_id = None
        db.commit()
    finally:
        db.close()

    token = create_token(1, "customer")

    with client.stream(
        "GET",
        "/api/orders/21/track",
        headers={"Authorization": f"Bearer {token}"}
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")

        event = next(response.iter_lines())
        assert event.startswith("data: ")
        assert '"status": "DELIVERED"' in event