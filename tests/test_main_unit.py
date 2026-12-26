
import pytest
from types import SimpleNamespace
from unittest.mock import MagicMock
from fastapi import HTTPException
from datetime import datetime

from app.main import (
    calculate_distance,
    calculate_eta,
    home,
    health_check,
    update_rider_location,
    get_rider_offers,
    dispatch_order,
)


def test_calculate_distance_same_location():
    assert calculate_distance(17.385, 78.4867, 17.385, 78.4867) == 0


def test_calculate_distance_positive():
    distance = calculate_distance(17.385, 78.4867, 17.4, 78.5)
    assert distance > 0


def test_calculate_eta_without_rider():
    result = calculate_eta(None, SimpleNamespace())
    assert result["distance_km"] is None
    assert result["eta_minutes"] is None


def test_calculate_eta_without_coordinates():
    rider = SimpleNamespace(latitude=None, longitude=None)
    order = SimpleNamespace(
        delivery_latitude=17.3,
        delivery_longitude=78.4
    )
    result = calculate_eta(rider, order)
    assert result["distance_km"] is None


def test_calculate_eta_with_coordinates():
    rider = SimpleNamespace(latitude=17.385, longitude=78.4867)
    order = SimpleNamespace(
        delivery_latitude=17.4,
        delivery_longitude=78.5
    )
    result = calculate_eta(rider, order)
    assert result["distance_km"] > 0
    assert result["eta_minutes"] >= 5
    assert result["estimated_arrival_at"] is not None


def test_home():
    result = home()
    assert result["status"] == "running"


def test_health_check():
    result = health_check()
    assert result["status"] == "healthy"


def test_update_location_wrong_actor():
    with pytest.raises(HTTPException) as exc:
        update_rider_location(
            5,
            SimpleNamespace(latitude=17.3, longitude=78.4),
            MagicMock(),
            {"id": 6}
        )
    assert exc.value.status_code == 403


def test_update_location_rider_not_found():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc:
        update_rider_location(
            5,
            SimpleNamespace(latitude=17.3, longitude=78.4),
            db,
            {"id": 5}
        )
    assert exc.value.status_code == 404


def test_update_location_success(monkeypatch):
    db = MagicMock()
    rider = SimpleNamespace(id=5, latitude=None, longitude=None)
    db.query.return_value.filter.return_value.first.return_value = rider

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        MagicMock()
    )

    result = update_rider_location(
        5,
        SimpleNamespace(latitude=17.3, longitude=78.4),
        db,
        {"id": 5}
    )

    assert result["rider_id"] == 5
    assert rider.latitude == 17.3
    db.add.assert_called_once()
    db.commit.assert_called_once()


def test_update_location_redis_failure(monkeypatch):
    db = MagicMock()
    rider = SimpleNamespace(id=5, latitude=None, longitude=None)
    db.query.return_value.filter.return_value.first.return_value = rider

    def fail_redis(*args):
        raise Exception("Redis unavailable")

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        fail_redis
    )

    with pytest.raises(HTTPException) as exc:
        update_rider_location(
            5,
            SimpleNamespace(latitude=17.3, longitude=78.4),
            db,
            {"id": 5}
        )

    assert exc.value.status_code == 503


def test_get_offers_wrong_actor():
    with pytest.raises(HTTPException) as exc:
        get_rider_offers(5, MagicMock(), {"id": 6})
    assert exc.value.status_code == 403


def test_get_offers_rider_not_found():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc:
        get_rider_offers(5, db, {"id": 5})

    assert exc.value.status_code == 404


def test_get_offers_success():
    db = MagicMock()
    rider = SimpleNamespace(id=5)
    offers = [
        SimpleNamespace(id=10, order_id=20),
        SimpleNamespace(id=11, order_id=21)
    ]

    db.query.return_value.filter.return_value.first.return_value = rider
    db.query.return_value.filter.return_value.all.return_value = offers

    result = get_rider_offers(5, db, {"id": 5})

    assert len(result["offers"]) == 2
    assert result["offers"][0]["offer_id"] == 10


def test_dispatch_order_not_found():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc:
        dispatch_order(10, db, {"id": 1})

    assert exc.value.status_code == 404


def test_dispatch_wrong_restaurant():
    db = MagicMock()
    order = SimpleNamespace(restaurant_id=2, status="PLACED", rider_id=None)
    db.query.return_value.filter.return_value.first.return_value = order

    with pytest.raises(HTTPException) as exc:
        dispatch_order(10, db, {"id": 1})

    assert exc.value.status_code == 403


def test_dispatch_order_unavailable():
    db = MagicMock()
    order = SimpleNamespace(restaurant_id=1, status="ACCEPTED", rider_id=2)
    db.query.return_value.filter.return_value.first.return_value = order

    with pytest.raises(HTTPException) as exc:
        dispatch_order(10, db, {"id": 1})

    assert exc.value.status_code == 400


def test_dispatch_order_success(monkeypatch):
    db = MagicMock()
    order = SimpleNamespace(restaurant_id=1, status="READY", rider_id=None)
    db.query.return_value.filter.return_value.first.return_value = order

    task = SimpleNamespace(id="task-123")
    delay = MagicMock(return_value=task)

    monkeypatch.setattr(
        "app.main.dispatch_order_task.delay",
        delay
    )

    result = dispatch_order(10, db, {"id": 1})

    assert result["status"] == "QUEUED"
    assert result["task_id"] == "task-123"
    delay.assert_called_once_with(10)

def test_calculate_eta_without_order_coordinates():
    rider = SimpleNamespace(
        latitude=17.385,
        longitude=78.4867
    )
    order = SimpleNamespace(
        delivery_latitude=None,
        delivery_longitude=None
    )

    result = calculate_eta(rider, order)

    assert result["distance_km"] is None
    assert result["eta_minutes"] is None
    assert result["estimated_arrival_at"] is None


def test_calculate_eta_returns_valid_arrival_timestamp():
    rider = SimpleNamespace(
        latitude=17.385,
        longitude=78.4867
    )
    order = SimpleNamespace(
        delivery_latitude=17.4,
        delivery_longitude=78.5
    )

    result = calculate_eta(rider, order)

    arrival = datetime.fromisoformat(
        result["estimated_arrival_at"]
    )

    assert arrival.tzinfo is not None
    assert result["eta_minutes"] >= 5
