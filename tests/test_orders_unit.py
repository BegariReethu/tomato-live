
import pytest
from unittest.mock import MagicMock, call
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app import orders
from app.models import Order
from app.schemas import OrderCreate, OrderStatusUpdate


def make_db(*results):
    db = MagicMock()
    db.query.return_value.filter.return_value.first.side_effect = list(results)
    return db


def make_order(
    customer_id=1,
    restaurant_id=1,
    rider_id=15,
    status="PLACED"
):
    return SimpleNamespace(
        id=21,
        customer_id=customer_id,
        restaurant_id=restaurant_id,
        rider_id=rider_id,
        status=status,
        total=250,
        idempotency_key="test-key"
    )


# Access control

@pytest.mark.parametrize(
    "role,actor_id,order",
    [
        ("customer", 1, make_order()),
        ("restaurant", 1, make_order()),
        ("rider", 15, make_order())
    ]
)
def test_check_order_access_allowed(role, actor_id, order):
    orders.check_order_access(
        order,
        {"role": role, "id": actor_id}
    )


def test_check_order_access_denied():
    with pytest.raises(HTTPException) as exc:
        orders.check_order_access(
            make_order(),
            {"role": "customer", "id": 999}
        )

    assert exc.value.status_code == 403


# Create order validation

def test_create_order_rejects_empty_idempotency_key():
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        orders.create_order(
            OrderCreate(customer_id=1, restaurant_id=1, total=250),
            "   ",
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 400


def test_create_order_rejects_another_customer():
    db = MagicMock()

    with pytest.raises(HTTPException) as exc:
        orders.create_order(
            OrderCreate(customer_id=2, restaurant_id=1, total=250),
            "unique-key",
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 403


def test_create_order_returns_existing_order():
    existing = make_order()
    db = make_db(existing)

    result = orders.create_order(
        OrderCreate(customer_id=1, restaurant_id=1, total=250),
        "test-key",
        db,
        {"id": 1, "role": "customer"}
    )

    assert result is existing
    db.add.assert_not_called()


def test_create_order_existing_key_access_denied():
    existing = make_order(customer_id=2)
    db = make_db(existing)

    with pytest.raises(HTTPException) as exc:
        orders.create_order(
            OrderCreate(customer_id=1, restaurant_id=1, total=250),
            "test-key",
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 403


def test_create_order_integrity_error_invalid_foreign_key():
    db = make_db(None, None)
    db.commit.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Foreign key violation")
    )

    with pytest.raises(HTTPException) as exc:
        orders.create_order(
            OrderCreate(customer_id=1, restaurant_id=999999, total=250),
            "new-key",
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 400
    db.rollback.assert_called_once()


def test_create_order_integrity_error_returns_existing_order():
    existing = make_order()
    db = make_db(None, existing)

    db.commit.side_effect = IntegrityError(
        "INSERT",
        {},
        Exception("Duplicate key")
    )

    result = orders.create_order(
        OrderCreate(customer_id=1, restaurant_id=1, total=250),
        "test-key",
        db,
        {"id": 1, "role": "customer"}
    )

    assert result is existing
    db.rollback.assert_called_once()


# Status update validation

def test_update_status_order_not_found():
    db = make_db(None)

    with pytest.raises(HTTPException) as exc:
        orders.update_order_status(
            999999,
            OrderStatusUpdate(status="READY"),
            db,
            {"id": 1, "role": "restaurant"}
        )

    assert exc.value.status_code == 404


def test_update_status_access_denied():
    db = make_db(make_order(restaurant_id=2))

    with pytest.raises(HTTPException) as exc:
        orders.update_order_status(
            21,
            OrderStatusUpdate(status="READY"),
            db,
            {"id": 1, "role": "restaurant"}
        )

    assert exc.value.status_code == 403


def test_restaurant_cannot_update_to_picked_up():
    db = make_db(make_order(status="ACCEPTED"))

    with pytest.raises(HTTPException) as exc:
        orders.update_order_status(
            21,
            OrderStatusUpdate(status="PICKED_UP"),
            db,
            {"id": 1, "role": "restaurant"}
        )

    assert exc.value.status_code == 403


def test_rider_cannot_update_to_ready():
    db = make_db(make_order(status="ACCEPTED"))

    with pytest.raises(HTTPException) as exc:
        orders.update_order_status(
            21,
            OrderStatusUpdate(status="READY"),
            db,
            {"id": 15, "role": "rider"}
        )

    assert exc.value.status_code == 403


def test_invalid_status_transition():
    db = make_db(make_order(status="PLACED"))

    with pytest.raises(HTTPException) as exc:
        orders.update_order_status(
            21,
            OrderStatusUpdate(status="DELIVERED"),
            db,
            {"id": 15, "role": "rider"}
        )

    assert exc.value.status_code == 400


def test_restaurant_can_mark_accepted_order_ready():
    order = make_order(status="ACCEPTED")
    db = make_db(order)

    result = orders.update_order_status(
        21,
        OrderStatusUpdate(status="READY"),
        db,
        {"id": 1, "role": "restaurant"}
    )

    assert result["status"] == "READY"
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(order)


def test_rider_can_mark_ready_order_picked_up():
    order = make_order(status="READY")
    db = make_db(order)

    result = orders.update_order_status(
        21,
        OrderStatusUpdate(status="PICKED_UP"),
        db,
        {"id": 15, "role": "rider"}
    )

    assert result["status"] == "PICKED_UP"


# Get order

def test_get_order_access_denied():
    db = make_db(make_order())

    with pytest.raises(HTTPException) as exc:
        orders.get_order(
            21,
            db,
            {"id": 999, "role": "customer"}
        )

    assert exc.value.status_code == 403


# Cancellation

def test_cancel_order_not_found():
    db = make_db(None)

    with pytest.raises(HTTPException) as exc:
        orders.cancel_order(
            999999,
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 404


def test_cancel_order_not_allowed_after_acceptance():
    db = make_db(make_order(status="READY"))

    with pytest.raises(HTTPException) as exc:
        orders.cancel_order(
            21,
            db,
            {"id": 1, "role": "customer"}
        )

    assert exc.value.status_code == 400
