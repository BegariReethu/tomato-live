
import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import uuid
from datetime import datetime, timedelta, timezone
from app.models import Order, Payment, RiderOffer, Rider

from app.database import SessionLocal
from app.models import Order, Payment, RiderOffer, Rider
from app.main import app
from app.eval import create_token

client = TestClient(app)


def test_rider_cannot_accept_another_riders_offer():
    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/16/offers/999999/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403


def test_accept_offer_requires_authentication():
    response = client.post("/api/riders/15/offers/999999/accept")

    assert response.status_code == 401


def test_nonexistent_offer_returns_404():
    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/offers/999999/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 404


def test_expired_offer_cannot_be_accepted():
    db = SessionLocal()

    try:
        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY"
        )
        db.add(order)
        db.flush()

        db.add(Payment(
            webhook_id=f"test-{uuid.uuid4()}",
            order_id=order.id,
            amount=250,
            status="SUCCESS"
        ))

        offer = RiderOffer(
            rider_id=15,
            order_id=order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)
        )
        db.add(offer)
        db.commit()
        offer_id = offer.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.post(
        f"/api/riders/15/offers/{offer_id}/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Offer has expired"

    db = SessionLocal()
    try:
        saved_offer = db.query(RiderOffer).filter(
            RiderOffer.id == offer_id
        ).first()

        assert saved_offer.status == "EXPIRED"
    finally:
        db.close()


def test_offer_cannot_be_accepted_without_successful_payment():
    db = SessionLocal()

    try:
        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY"
        )
        db.add(order)
        db.flush()

        db.add(Payment(
            webhook_id=f"test-{uuid.uuid4()}",
            order_id=order.id,
            amount=250,
            status="FAILED"
        ))

        offer = RiderOffer(
            rider_id=15,
            order_id=order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)
        )
        db.add(offer)
        db.commit()
        offer_id = offer.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.post(
        f"/api/riders/15/offers/{offer_id}/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Payment not completed for this order"


def test_unavailable_rider_cannot_accept_offer():
    db = SessionLocal()

    try:
        rider = db.query(Rider).filter(Rider.id == 15).first()
        rider.is_available = 0

        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY"
        )
        db.add(order)
        db.flush()

        offer = RiderOffer(
            rider_id=15,
            order_id=order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)
        )
        db.add(offer)
        db.commit()
        offer_id = offer.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.post(
        f"/api/riders/15/offers/{offer_id}/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Rider is unavailable"

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(Rider.id == 15).first()
        rider.is_available = 1
        db.commit()
    finally:
        db.close()


def test_rider_cannot_accept_offer_when_capacity_is_full():
    db = SessionLocal()

    try:
        rider = db.query(Rider).filter(Rider.id == 15).first()
        rider.capacity = 1
        rider.is_available = 1

        active_order = Order(
            customer_id=1,
            restaurant_id=10,
            total=200,
            status="ACCEPTED",
            rider_id=15
        )

        new_order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY"
        )

        db.add_all([active_order, new_order])
        db.flush()

        db.add(Payment(
            webhook_id=f"test-{uuid.uuid4()}",
            order_id=new_order.id,
            amount=250,
            status="SUCCESS"
        ))

        offer = RiderOffer(
            rider_id=15,
            order_id=new_order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)
        )

        db.add(offer)
        db.commit()
        offer_id = offer.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.post(
        f"/api/riders/15/offers/{offer_id}/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Rider capacity is full"

    db = SessionLocal()
    try:
        rider = db.query(Rider).filter(Rider.id == 15).first()
        rider.capacity = 2
        db.commit()
    finally:
        db.close()


def test_rider_successfully_accepts_paid_offer():
    db = SessionLocal()

    try:
        rider = db.query(Rider).filter(Rider.id == 15).first()
        rider.is_available = 1
        rider.capacity = 2

        # Clear previous active orders for this test rider.
        db.query(Order).filter(
            Order.rider_id == 15,
            Order.status.in_(["ACCEPTED", "READY", "PICKED_UP"])
        ).update(
            {Order.status: "DELIVERED"},
            synchronize_session=False
        )

        # Clear previous pending offer reservations.
        db.query(RiderOffer).filter(
            RiderOffer.rider_id == 15,
            RiderOffer.status == "PENDING"
        ).update(
            {RiderOffer.status: "EXPIRED"},
            synchronize_session=False
        )

        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY"
        )
        db.add(order)
        db.flush()

        db.add(Payment(
            webhook_id=f"test-{uuid.uuid4()}",
            order_id=order.id,
            amount=250,
            status="SUCCESS"
        ))

        offer = RiderOffer(
            rider_id=15,
            order_id=order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5)
        )
        db.add(offer)
        db.commit()

        order_id = order.id
        offer_id = offer.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.post(
        f"/api/riders/15/offers/{offer_id}/accept",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Offer accepted successfully"
    assert response.json()["rider_id"] == 15
    assert response.json()["order_id"] == order_id

    db = SessionLocal()
    try:
        saved_order = db.query(Order).filter(
            Order.id == order_id
        ).first()

        saved_offer = db.query(RiderOffer).filter(
            RiderOffer.id == offer_id
        ).first()

        assert saved_order.status == "READY"
        assert saved_order.rider_id == 15
        assert saved_offer.status == "ACCEPTED"

    finally:
        db.close()
def test_rider_can_view_own_pending_offers():
    db = SessionLocal()

    try:
        order = Order(
            customer_id=1,
            restaurant_id=10,
            total=250,
            status="READY",
            idempotency_key=f"offers-test-{uuid.uuid4().hex}"
        )
        db.add(order)
        db.commit()
        db.refresh(order)

        offer = RiderOffer(
            rider_id=15,
            order_id=order.id,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=60)
        )
        db.add(offer)
        db.commit()
        db.refresh(offer)

        offer_id = offer.id
        order_id = order.id

    finally:
        db.close()

    token = create_token(15, "rider")

    response = client.get(
        "/api/riders/15/offers",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200

    offers = response.json()["offers"]

    assert any(
        item["offer_id"] == offer_id
        and item["order_id"] == order_id
        for item in offers
    )
