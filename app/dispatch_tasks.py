
from app.redis_client import find_nearby_riders
from app.celery_worker import celery_app

from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import (
    Order,
    Restaurant,
    Rider,
    RiderOffer,
    Payment,
    RiderLocation,
)


@celery_app.task
def test_celery_task():
    return "Tomato Live background worker is working!"


def is_location_fresh(location, online_since):
    if not location or not location.created_at:
        return False

    location_time = location.created_at

    if location_time.tzinfo is None:
        location_time = location_time.replace(tzinfo=timezone.utc)

    return location_time >= online_since


@celery_app.task
def dispatch_order_task(order_id: int):
    db = SessionLocal()

    try:
        # 1. Read order.
        order = db.query(Order).filter(
            Order.id == order_id
        ).first()

        if not order:
            return {"error": "Order not found"}

        if order.status != "READY" or order.rider_id is not None:
            return {"error": "Order is not available for dispatch"}

        # 2. Verify successful payment.
        payment = db.query(Payment).filter(
            Payment.order_id == order_id,
            Payment.status == "SUCCESS"
        ).first()

        if not payment:
            return {"error": "Payment not completed"}

        # 3. Find restaurant.
        restaurant = db.query(Restaurant).filter(
            Restaurant.id == order.restaurant_id
        ).first()

        if (
            not restaurant
            or restaurant.latitude is None
            or restaurant.longitude is None
        ):
            return {"error": "Restaurant location is missing"}

        now = datetime.now(timezone.utc)
        online_since = now - timedelta(seconds=60)

        # 4. Expire old offers.
        expired_offers = db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at <= now
        ).all()

        for offer in expired_offers:
            offer.status = "EXPIRED"

        # 5. Check for an existing active offer.
        pending_offer = db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at > now
        ).first()

        if pending_offer:
            db.commit()
            return {"message": "An offer is already pending"}

        # 6. Exclude riders who already received an offer.
        attempted = db.query(RiderOffer.rider_id).filter(
            RiderOffer.order_id == order_id
        ).all()

        attempted_ids = {
            rider_id for (rider_id,) in attempted
        }

        # 7. Search nearby riders using Redis GEO.
        nearby_riders = find_nearby_riders(
            restaurant.latitude,
            restaurant.longitude,
            radius_km=5
        )

        candidates = []

        # 8. Validate nearby riders against PostgreSQL.
        for rider_id, distance_km in nearby_riders:
            rider_id = int(rider_id)

            if rider_id in attempted_ids:
                continue

            rider = db.query(Rider).filter(
                Rider.id == rider_id,
                Rider.is_available == 1
            ).first()

            if not rider:
                continue

            latest_location = db.query(RiderLocation).filter(
                RiderLocation.rider_id == rider_id
            ).order_by(
                RiderLocation.created_at.desc()
            ).first()

            if not is_location_fresh(
                latest_location,
                online_since
            ):
                continue

            # Count active assigned orders.
            active_orders = db.query(Order).filter(
                Order.rider_id == rider_id,
                Order.status.in_(
                    ["ACCEPTED", "READY", "PICKED_UP"]
                )
            ).count()

            # Count unexpired pending offers.
            pending_reservations = db.query(RiderOffer).filter(
                RiderOffer.rider_id == rider_id,
                RiderOffer.status == "PENDING",
                RiderOffer.expires_at > now
            ).count()

            if (
                active_orders + pending_reservations
                >= rider.capacity
            ):
                continue

            candidates.append(
                (float(distance_km), rider_id)
            )

        # 9. No eligible rider found.
        if not candidates:
            db.commit()
            return {
                "error": "No online available riders found"
            }

        # 10. Sort all candidates by distance.
        candidates.sort(key=lambda item: item[0])

        last_retry_message = None

        # 11. Try candidates one by one.
        for nearest_distance, nearest_rider_id in candidates:

            # Lock rider FIRST.
            nearest_rider = db.query(Rider).filter(
                Rider.id == nearest_rider_id
            ).with_for_update().populate_existing().first()

            if (
                not nearest_rider
                or nearest_rider.is_available != 1
            ):
                db.rollback()

                last_retry_message = (
                    "Rider became unavailable; retry scheduled"
                )
                continue

            # Lock order SECOND.
            order = db.query(Order).filter(
                Order.id == order_id
            ).with_for_update().populate_existing().first()

            if not order:
                db.rollback()
                return {"error": "Order not found"}

            # Recheck order after locking.
            if order.status != "READY" or order.rider_id is not None:
                db.commit()
                return {
                    "error": "Order is no longer available for dispatch"
                }

            now = datetime.now(timezone.utc)

            # Expire old offers again.
            expired_offers = db.query(RiderOffer).filter(
                RiderOffer.order_id == order_id,
                RiderOffer.status == "PENDING",
                RiderOffer.expires_at <= now
            ).all()

            for offer in expired_offers:
                offer.status = "EXPIRED"

            # Recheck pending offers.
            pending_offer = db.query(RiderOffer).filter(
                RiderOffer.order_id == order_id,
                RiderOffer.status == "PENDING",
                RiderOffer.expires_at > now
            ).first()

            if pending_offer:
                db.commit()
                return {
                    "message": "Another dispatch task created an offer"
                }

            # Recheck payment.
            payment = db.query(Payment).filter(
                Payment.order_id == order_id,
                Payment.status == "SUCCESS"
            ).first()

            if not payment:
                db.commit()
                return {"error": "Payment not completed"}

            # Recheck rider capacity under lock.
            active_orders = db.query(Order).filter(
                Order.rider_id == nearest_rider.id,
                Order.status.in_(
                    ["ACCEPTED", "READY", "PICKED_UP"]
                )
            ).count()

            pending_reservations = db.query(RiderOffer).filter(
                RiderOffer.rider_id == nearest_rider.id,
                RiderOffer.status == "PENDING",
                RiderOffer.expires_at > now
            ).count()

            if (
                active_orders + pending_reservations
                >= nearest_rider.capacity
            ):
                db.rollback()

                last_retry_message = (
                    "Rider capacity reached; retry scheduled"
                )
                continue

            # Recheck location freshness.
            latest_location = db.query(RiderLocation).filter(
                RiderLocation.rider_id == nearest_rider.id
            ).order_by(
                RiderLocation.created_at.desc()
            ).first()

            now = datetime.now(timezone.utc)

            if not is_location_fresh(
                latest_location,
                now - timedelta(seconds=60)
            ):
                db.rollback()

                last_retry_message = (
                    "Rider location is stale; retry scheduled"
                )
                continue

            # 12. Create 30-second rider offer.
            new_offer = RiderOffer(
                rider_id=nearest_rider.id,
                order_id=order_id,
                status="PENDING",
                expires_at=now + timedelta(seconds=30)
            )

            db.add(new_offer)
            db.commit()
            db.refresh(new_offer)

            # Retry after offer expiry.
            dispatch_order_task.apply_async(
                args=[order_id],
                countdown=31
            )

            return {
                "message": "Rider offer created successfully",
                "order_id": order_id,
                "rider_id": nearest_rider.id,
                "offer_id": new_offer.id,
                "distance_km": round(nearest_distance, 2)
            }

        # 13. All selected candidates failed final checks.
        if last_retry_message:
            dispatch_order_task.apply_async(
                args=[order_id],
                countdown=5
            )

            return {
                "message": last_retry_message
            }

        return {
            "error": "No online available riders found"
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
