
from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token
from app.database import SessionLocal
from app.models import Order

client = TestClient(app)


def test_dispatch_requires_authentication():
    response = client.post("/api/orders/21/dispatch")
    assert response.status_code == 401


def test_customer_cannot_trigger_dispatch():
    token = create_token(1, "customer")

    response = client.post(
        "/api/orders/21/dispatch",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403


def test_restaurant_can_trigger_dispatch(monkeypatch):
    from app import main

    # Prepare order 18 for dispatch.
    db = SessionLocal()
    try:
        order = db.query(Order).filter(Order.id == 18).first()

        assert order is not None, "Test order 18 does not exist"

        order.restaurant_id = 10
        order.status = "READY"
        order.rider_id = None
        db.commit()
    finally:
        db.close()

    token = create_token(10, "restaurant")

    class FakeResult:
        id = "test-task-123"

    class FakeTask:
        def __init__(self):
            self.called = False
            self.order_id = None

        def delay(self, order_id):
            self.called = True
            self.order_id = order_id
            return FakeResult()

    fake_task = FakeTask()

    monkeypatch.setattr(
        main.dispatch_order_task,
        "delay",
        fake_task.delay
    )

    response = client.post(
        "/api/orders/18/dispatch",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert fake_task.called is True
    assert fake_task.order_id == 18
    assert response.json()["task_id"] == "test-task-123"


def test_dispatch_wrong_restaurant_cannot_trigger(monkeypatch):
    token = create_token(999, "restaurant")

    response = client.post(
        "/api/orders/18/dispatch",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code in (403, 404)
