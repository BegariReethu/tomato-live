
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token
from app.models import Order, Rider
from app import support

client = TestClient(app)

customer_token = create_token(1, "customer")
other_customer_token = create_token(999999, "customer")

headers = {
    "Authorization": f"Bearer {customer_token}"
}


# Existing API tests

def test_order_status_tool_returns_real_order():
    response = client.get(
        "/api/support/tools/order-status/21",
        headers=headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["tool"] == "get_order_status"
    assert data["order_id"] == 21
    assert "status" in data
    assert "total" in data


def test_order_status_tool_returns_404():
    response = client.get(
        "/api/support/tools/order-status/999999",
        headers=headers
    )
    assert response.status_code == 404


def test_delay_tool_returns_classification():
    response = client.get(
        "/api/support/tools/delay/21",
        headers=headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["tool"] == "classify_order_delay"
    assert data["classification"] in [
        "COMPLETED",
        "AWAITING_DISPATCH",
        "PREPARATION",
        "AWAITING_PICKUP",
        "IN_TRANSIT",
        "UNKNOWN"
    ]


def test_delay_tool_returns_404():
    response = client.get(
        "/api/support/tools/delay/999999",
        headers=headers
    )
    assert response.status_code == 404


def test_support_rejects_unauthenticated_request():
    response = client.get(
        "/api/support/tools/order-status/21"
    )
    assert response.status_code == 401


def test_support_rejects_another_customers_order():
    response = client.get(
        "/api/support/tools/order-status/21",
        headers={
            "Authorization": f"Bearer {other_customer_token}"
        }
    )
    assert response.status_code == 403


def test_support_ask_requires_authentication():
    response = client.post(
        "/api/support/ask",
        json={
            "order_id": 21,
            "question": "Where is my order?"
        }
    )
    assert response.status_code == 401


def test_support_ask_rejects_invalid_question():
    response = client.post(
        "/api/support/ask",
        headers=headers,
        json={
            "order_id": 21,
            "question": "Hi"
        }
    )
    assert response.status_code == 422


# Helper function tests

def make_fake_db(*results):
    db = MagicMock()
    db.query.return_value.filter.return_value.first.side_effect = list(results)
    return db


def test_get_customer_order_not_found():
    db = make_fake_db(None)

    try:
        support.get_customer_order(999999, db, {"id": 1})
        assert False, "Expected 404"
    except Exception as exc:
        assert exc.status_code == 404


def test_get_customer_order_access_denied():
    order = SimpleNamespace(customer_id=2)
    db = make_fake_db(order)

    try:
        support.get_customer_order(21, db, {"id": 1})
        assert False, "Expected 403"
    except Exception as exc:
        assert exc.status_code == 403


def test_get_customer_order_success():
    order = SimpleNamespace(customer_id=1)
    db = make_fake_db(order)

    result = support.get_customer_order(21, db, {"id": 1})

    assert result is order


def test_get_order_status_not_found():
    db = make_fake_db(None)

    try:
        support.get_order_status(999999, db)
        assert False, "Expected 404"
    except Exception as exc:
        assert exc.status_code == 404


# Delay classification tests

def test_classify_order_delay_all_statuses():
    cases = [
        ("DELIVERED", "COMPLETED"),
        ("CANCELLED", "COMPLETED"),
        ("PLACED", "AWAITING_DISPATCH"),
        ("ACCEPTED", "PREPARATION"),
        ("READY", "AWAITING_PICKUP"),
        ("PICKED_UP", "IN_TRANSIT"),
        ("UNKNOWN_STATUS", "UNKNOWN")
    ]

    for status, expected in cases:
        order = SimpleNamespace(
            id=21,
            status=status,
            rider_id=None
        )

        db = make_fake_db(order)

        result = support.classify_order_delay(21, db)

        assert result["classification"] == expected
        assert result["rider_available"] is False


def test_classify_order_delay_with_existing_rider():
    order = SimpleNamespace(
        id=21,
        status="ACCEPTED",
        rider_id=15
    )
    rider = SimpleNamespace(id=15)

    db = make_fake_db(order, rider)

    result = support.classify_order_delay(21, db)

    assert result["rider_available"] is True


def test_classify_order_delay_with_missing_rider():
    order = SimpleNamespace(
        id=21,
        status="ACCEPTED",
        rider_id=999999
    )

    db = make_fake_db(order, None)

    result = support.classify_order_delay(21, db)

    assert result["rider_available"] is False


def test_classify_order_delay_order_not_found():
    db = make_fake_db(None)

    try:
        support.classify_order_delay(999999, db)
        assert False, "Expected 404"
    except Exception as exc:
        assert exc.status_code == 404


# AI support endpoint logic tests

def test_ask_support_delay_question(monkeypatch):
    order = SimpleNamespace(id=21)

    monkeypatch.setattr(
        support,
        "get_customer_order",
        lambda order_id, db, actor: order
    )

    monkeypatch.setattr(
        support,
        "classify_order_delay",
        lambda order_id, db: {
            "status": "PLACED",
            "message": "Waiting for rider assignment."
        }
    )

    result = support.ask_support(
        support.SupportAskRequest(
            order_id=21,
            question="Why is my order late?"
        ),
        MagicMock(),
        {"id": 1}
    )

    assert result["tool_used"] == "classify_order_delay"
    assert "PLACED" in result["answer"]


def test_ask_support_normal_question_with_rider(monkeypatch):
    order = SimpleNamespace(id=21)

    monkeypatch.setattr(
        support,
        "get_customer_order",
        lambda order_id, db, actor: order
    )

    monkeypatch.setattr(
        support,
        "get_order_status",
        lambda order_id, db: {
            "status": "ACCEPTED",
            "rider_id": 15,
            "total": 250.0
        }
    )

    result = support.ask_support(
        support.SupportAskRequest(
            order_id=21,
            question="Where is my order?"
        ),
        MagicMock(),
        {"id": 1}
    )

    assert result["tool_used"] == "get_order_status"
    assert "Rider 15" in result["answer"]


def test_ask_support_normal_question_without_rider(monkeypatch):
    order = SimpleNamespace(id=21)

    monkeypatch.setattr(
        support,
        "get_customer_order",
        lambda order_id, db, actor: order
    )

    monkeypatch.setattr(
        support,
        "get_order_status",
        lambda order_id, db: {
            "status": "PLACED",
            "rider_id": None,
            "total": 250.0
        }
    )

    result = support.ask_support(
        support.SupportAskRequest(
            order_id=21,
            question="What is my order status?"
        ),
        MagicMock(),
        {"id": 1}
    )

    assert result["tool_used"] == "get_order_status"
    assert "not yet been assigned" in result["answer"]
