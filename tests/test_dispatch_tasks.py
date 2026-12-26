
import uuid
import pytest
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.database import SessionLocal
from app.models import (
    Order,
    Payment,
    Rider,
    Restaurant,
    RiderLocation,
    RiderOffer,
)
from app import dispatch_tasks


def create_dispatch_order(with_payment=True):
    db = SessionLocal()

    try:
        # Clean up previous test data for rider 15.
        db.query(RiderOffer).filter(
            RiderOffer.rider_id == 15,
            RiderOffer.status == "PENDING"
        ).update(
            {"status": "EXPIRED"},
            synchronize_session=False
        )

        db.query(Order).filter(
            Order.rider_id == 15,
            Order.status.in_(["ACCEPTED", "READY", "PICKED_UP"])
        ).update(
            {"status": "DELIVERED", "rider_id": None},
            synchronize_session=False
        )

        db.commit()

        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY",
            idempotency_key=f"dispatch-test-{uuid.uuid4().hex}"
        )

        db.add(order)
        db.commit()
        db.refresh(order)

        order_id = order.id

        if with_payment:
            payment = Payment(
                webhook_id=f"dispatch-payment-{uuid.uuid4().hex}",
                order_id=order_id,
                amount=250,
                status="SUCCESS"
            )
            db.add(payment)

        location = RiderLocation(
            rider_id=15,
            latitude=17.3855,
            longitude=78.487,
            created_at=datetime.now(timezone.utc)
        )

        db.add(location)
        db.commit()

        return order_id

    finally:
        db.close()


def test_dispatch_task_order_not_found():
    result = dispatch_tasks.dispatch_order_task.run(99999999)
    assert result == {"error": "Order not found"}


def test_dispatch_task_requires_successful_payment():
    order_id = create_dispatch_order(with_payment=False)
    result = dispatch_tasks.dispatch_order_task.run(order_id)
    assert result == {"error": "Payment not completed"}


def test_dispatch_task_creates_nearest_rider_offer(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    scheduled_tasks = []

    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: scheduled_tasks.append(kwargs)
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result["message"] == "Rider offer created successfully"
    assert result["order_id"] == order_id
    assert result["rider_id"] == 15
    assert result["distance_km"] == 0.3

    db = SessionLocal()
    try:
        offer = db.query(RiderOffer).filter(
            RiderOffer.id == result["offer_id"]
        ).first()

        assert offer is not None
        assert offer.status == "PENDING"
        assert offer.rider_id == 15
        assert offer.order_id == order_id
    finally:
        db.close()

    assert len(scheduled_tasks) == 1
    assert scheduled_tasks[0]["countdown"] == 31


def test_dispatch_task_rejects_unavailable_order():
    order_id = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        order = db.query(Order).filter(
            Order.id == order_id
        ).first()
        order.status = "CANCELLED"
        db.commit()
    finally:
        db.close()

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {
        "error": "Order is not available for dispatch"
    }


def test_dispatch_task_detects_existing_pending_offer():
    order_id = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        db.add(RiderOffer(
            rider_id=15,
            order_id=order_id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=60)
        ))
        db.commit()
    finally:
        db.close()

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {"message": "An offer is already pending"}


def test_dispatch_task_when_no_nearby_riders(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: []
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {
        "error": "No online available riders found"
    }


def test_is_location_fresh():
    now = datetime.now(timezone.utc)

    assert dispatch_tasks.is_location_fresh(
        None, now - timedelta(seconds=60)
    ) is False

    assert dispatch_tasks.is_location_fresh(
        type("Location", (), {"created_at": None})(),
        now - timedelta(seconds=60)
    ) is False

    assert dispatch_tasks.is_location_fresh(
        type("Location", (), {
            "created_at": now.replace(tzinfo=None)
        })(),
        now - timedelta(seconds=60)
    ) is True


def test_dispatch_task_expires_old_offer(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        old_offer = RiderOffer(
            rider_id=15,
            order_id=order_id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=10)
        )
        db.add(old_offer)
        db.commit()
        old_offer_id = old_offer.id
    finally:
        db.close()

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: []
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {"error": "No online available riders found"}

    db = SessionLocal()
    try:
        offer = db.query(RiderOffer).filter(
            RiderOffer.id == old_offer_id
        ).first()

        assert offer.status == "EXPIRED"
    finally:
        db.close()


def test_dispatch_task_skips_already_attempted_rider(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        db.add(RiderOffer(
            rider_id=15,
            order_id=order_id,
            status="REJECTED",
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=10)
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {"error": "No online available riders found"}


def test_celery_task_returns_success_message():
    result = dispatch_tasks.test_celery_task.run()
    assert result == "Tomato Live background worker is working!"


def test_dispatch_task_rejects_missing_restaurant_location():
    order_id = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter(
            Restaurant.id == 10
        ).first()

        old_latitude = restaurant.latitude
        restaurant.latitude = None
        db.commit()
    finally:
        db.close()

    try:
        result = dispatch_tasks.dispatch_order_task.run(order_id)
        assert result == {"error": "Restaurant location is missing"}
    finally:
        db = SessionLocal()
        try:
            restaurant = db.query(Restaurant).filter(
                Restaurant.id == 10
            ).first()
            restaurant.latitude = old_latitude
            db.commit()
        finally:
            db.close()


def test_dispatch_task_skips_unavailable_rider(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()
        old_value = rider.is_available
        rider.is_available = 0
        db.commit()
    finally:
        db.close()

    try:
        result = dispatch_tasks.dispatch_order_task.run(order_id)
        assert result == {"error": "No online available riders found"}
    finally:
        db = SessionLocal()
        try:
            rider = db.query(Rider).filter(
                Rider.id == 15
            ).first()
            rider.is_available = old_value
            db.commit()
        finally:
            db.close()


def test_dispatch_task_skips_rider_with_stale_location(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    db = SessionLocal()
    try:
        db.query(RiderLocation).filter(
            RiderLocation.rider_id == 15
        ).delete(synchronize_session=False)

        db.add(RiderLocation(
            rider_id=15,
            latitude=17.3855,
            longitude=78.487,
            created_at=datetime.now(timezone.utc) - timedelta(minutes=5)
        ))

        db.commit()
    finally:
        db.close()

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {"error": "No online available riders found"}


def test_dispatch_task_skips_rider_at_capacity(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()
        old_capacity = rider.capacity
        rider.capacity = 0
        db.commit()
    finally:
        db.close()

    try:
        result = dispatch_tasks.dispatch_order_task.run(order_id)
        assert result == {"error": "No online available riders found"}
    finally:
        db = SessionLocal()
        try:
            rider = db.query(Rider).filter(
                Rider.id == 15
            ).first()
            rider.capacity = old_capacity
            db.commit()
        finally:
            db.close()


def test_dispatch_task_retries_when_location_becomes_stale(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    freshness_checks = {"count": 0}

    def fake_location_fresh(location, online_since):
        freshness_checks["count"] += 1
        return freshness_checks["count"] == 1

    monkeypatch.setattr(
        dispatch_tasks,
        "is_location_fresh",
        fake_location_fresh
    )

    scheduled_tasks = []

    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: scheduled_tasks.append(kwargs)
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {
        "message": "Rider location is stale; retry scheduled"
    }

    assert len(scheduled_tasks) == 1
    assert scheduled_tasks[0]["countdown"] == 5


def test_dispatch_task_retries_when_capacity_reached(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()
        old_capacity = rider.capacity
    finally:
        db.close()

    freshness_checks = {"count": 0}

    def make_capacity_full(location, online_since):
        freshness_checks["count"] += 1

        if freshness_checks["count"] == 1:
            other_db = SessionLocal()
            try:
                rider = other_db.query(Rider).filter(
                    Rider.id == 15
                ).first()
                rider.capacity = 0
                other_db.commit()
            finally:
                other_db.close()

        return True

    monkeypatch.setattr(
        dispatch_tasks,
        "is_location_fresh",
        make_capacity_full
    )

    scheduled_tasks = []

    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: scheduled_tasks.append(kwargs)
    )

    try:
        result = dispatch_tasks.dispatch_order_task.run(order_id)

        assert result == {
            "message": "Rider capacity reached; retry scheduled"
        }
        assert len(scheduled_tasks) == 1
        assert scheduled_tasks[0]["countdown"] == 5
    finally:
        db = SessionLocal()
        try:
            rider = db.query(Rider).filter(
                Rider.id == 15
            ).first()
            rider.capacity = old_capacity
            db.commit()
        finally:
            db.close()


def test_dispatch_task_rolls_back_on_exception(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    def raise_error(*args, **kwargs):
        raise RuntimeError("Redis connection failed")

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        raise_error
    )

    with pytest.raises(RuntimeError, match="Redis connection failed"):
        dispatch_tasks.dispatch_order_task.run(order_id)


def test_dispatch_task_retries_when_rider_becomes_unavailable(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        lambda *args, **kwargs: [("15", 0.3)]
    )

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()
        old_value = rider.is_available
    finally:
        db.close()

    freshness_checks = {"count": 0}

    def make_rider_unavailable(location, online_since):
        freshness_checks["count"] += 1

        if freshness_checks["count"] == 1:
            other_db = SessionLocal()
            try:
                rider = other_db.query(Rider).filter(
                    Rider.id == 15
                ).first()
                rider.is_available = 0
                other_db.commit()
            finally:
                other_db.close()

        return True

    monkeypatch.setattr(
        dispatch_tasks,
        "is_location_fresh",
        make_rider_unavailable
    )

    scheduled_tasks = []

    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: scheduled_tasks.append(kwargs)
    )

    try:
        result = dispatch_tasks.dispatch_order_task.run(order_id)

        assert result == {
            "message": "Rider became unavailable; retry scheduled"
        }
        assert len(scheduled_tasks) == 1
        assert scheduled_tasks[0]["countdown"] == 5
    finally:
        db = SessionLocal()
        try:
            rider = db.query(Rider).filter(
                Rider.id == 15
            ).first()
            rider.is_available = old_value
            db.commit()
        finally:
            db.close()


def test_dispatch_task_detects_offer_created_during_dispatch(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    def create_offer_during_search(*args, **kwargs):
        db = SessionLocal()
        try:
            db.add(RiderOffer(
                rider_id=16,
                order_id=order_id,
                status="PENDING",
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=60)
            ))
            db.commit()
        finally:
            db.close()

        return [("15", 0.3)]

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        create_offer_during_search
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {
        "message": "Another dispatch task created an offer"
    }


def test_dispatch_task_rechecks_payment_before_creating_offer(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    def make_payment_fail(*args, **kwargs):
        db = SessionLocal()
        try:
            payment = db.query(Payment).filter(
                Payment.order_id == order_id
            ).first()
            payment.status = "FAILED"
            db.commit()
        finally:
            db.close()

        return [("15", 0.3)]

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        make_payment_fail
    )

    result = dispatch_tasks.dispatch_order_task.run(order_id)

    assert result == {"error": "Payment not completed"}
def test_concurrent_dispatch_creates_only_one_offer(monkeypatch):
    order_id = create_dispatch_order(with_payment=True)

    # Ensure rider 15 is available.
    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()

        rider.is_available = 1
        rider.capacity = 2
        db.commit()
    finally:
        db.close()

    # Make both workers reach rider discovery together.
    barrier = Barrier(2)

    def nearby_riders(*args, **kwargs):
        barrier.wait(timeout=10)
        return [("15", 0.3)]

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        nearby_riders
    )

    # Prevent actual Celery tasks from being queued.
    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: None
    )

    # Execute two dispatch workers simultaneously.
    with ThreadPoolExecutor(max_workers=2) as executor:
        future1 = executor.submit(
            dispatch_tasks.dispatch_order_task.run,
            order_id
        )
        future2 = executor.submit(
            dispatch_tasks.dispatch_order_task.run,
            order_id
        )

        results = [future1.result(), future2.result()]

    # Exactly one worker should create an offer.
    created = [
        result for result in results
        if result.get("message") == "Rider offer created successfully"
    ]

    assert len(created) == 1

    # Verify only one pending offer exists for this order.
    db = SessionLocal()
    try:
        pending_count = db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING"
        ).count()

        assert pending_count == 1
    finally:
        db.close()
def test_concurrent_orders_do_not_exceed_rider_capacity(monkeypatch):
    # Create two separate paid orders.
    order_id_1 = create_dispatch_order(with_payment=True)
    order_id_2 = create_dispatch_order(with_payment=True)

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(
            Rider.id == 15
        ).first()

        old_capacity = rider.capacity
        rider.capacity = 1
        rider.is_available = 1
        db.commit()
    finally:
        db.close()

    barrier = Barrier(2)

    def nearby_riders(*args, **kwargs):
        barrier.wait(timeout=10)
        return [("15", 0.3)]

    monkeypatch.setattr(
        dispatch_tasks,
        "find_nearby_riders",
        nearby_riders
    )

    monkeypatch.setattr(
        dispatch_tasks.dispatch_order_task,
        "apply_async",
        lambda **kwargs: None
    )

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            future1 = executor.submit(
                dispatch_tasks.dispatch_order_task.run,
                order_id_1
            )
            future2 = executor.submit(
                dispatch_tasks.dispatch_order_task.run,
                order_id_2
            )

            results = [future1.result(), future2.result()]

        db = SessionLocal()
        try:
            pending_count = db.query(RiderOffer).filter(
                RiderOffer.rider_id == 15,
                RiderOffer.order_id.in_([order_id_1, order_id_2]),
                RiderOffer.status == "PENDING"
            ).count()

            assert pending_count == 1
        finally:
            db.close()

    finally:
        db = SessionLocal()
        try:
            rider = db.query(Rider).filter(
                Rider.id == 15
            ).first()
            rider.capacity = old_capacity
            db.commit()
        finally:
            db.close()