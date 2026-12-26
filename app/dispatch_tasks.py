
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from app.redis_client import find_nearby_riders
from app.celery_worker import celery_app
from app.database import SessionLocal
from app.models import (
    Order,
    Restaurant,
    Rider,
    RiderOffer,
    Payment,
    RiderLocation,
)


ACTIVE_ORDER_STATUSES = ["ACCEPTED", "READY", "PICKED_UP"]

LOCATION_FRESHNESS_SECONDS = 60
RIDER_SEARCH_RADIUS_KM = 5
OFFER_EXPIRY_SECONDS = 30


def to_utc(value):
    """Convert a datetime to timezone-aware UTC."""
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def is_location_fresh(location, online_since):
    if not location or not location.created_at:
        return False

    location_time = to_utc(location.created_at)
    online_since = to_utc(online_since)

    return location_time >= online_since


@celery_app.task
def test_celery_task():
    return "Tomato Live background worker is working!"


@celery_app.task
def dispatch_order_task(order_id: int):
    db = SessionLocal()

    try:
        # 1. Validate order.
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

        # 3. Get restaurant.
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

        online_since = now - timedelta(
            seconds=LOCATION_FRESHNESS_SECONDS
        )

        # 4. Expire old offers for this order.
        db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at <= now
        ).update(
            {"status": "EXPIRED"},
            synchronize_session=False
        )

        # 5. Check for an existing active offer.
        pending_offer = db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at > now
        ).first()

        if pending_offer:
            db.commit()
            return {"message": "An offer is already pending"}

        # 6. Exclude riders previously attempted.
        # Expired offers are allowed again.
        attempted_rows = db.query(
            RiderOffer.rider_id
        ).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status != "EXPIRED"
        ).all()

        attempted_ids = {
            rider_id for (rider_id,) in attempted_rows
        }

        # 7. Search nearby riders in Redis GEO.
        nearby_riders = find_nearby_riders(
            restaurant.latitude,
            restaurant.longitude,
            radius_km=RIDER_SEARCH_RADIUS_KM
        )

        if not nearby_riders:
            db.commit()
            return {"error": "No online available riders found"}

        # 8. Build unique rider-distance mapping.
        distances = {}

        for rider_id, distance_km in nearby_riders:
            rider_id = int(rider_id)

            if rider_id in attempted_ids:
                continue

            distance_km = float(distance_km)

            if (
                rider_id not in distances
                or distance_km < distances[rider_id]
            ):
                distances[rider_id] = distance_km

        candidate_ids = list(distances.keys())

        if not candidate_ids:
            db.commit()
            return {"error": "No online available riders found"}

        # 9. Get available riders.
        riders = db.query(Rider).filter(
            Rider.id.in_(candidate_ids),
            Rider.is_available == 1
        ).all()

        rider_by_id = {
            rider.id: rider for rider in riders
        }

        available_ids = list(rider_by_id.keys())

        if not available_ids:
            db.commit()
            return {"error": "No online available riders found"}

        # 10. Get latest location timestamp for each available rider.
        location_rows = db.query(
            RiderLocation.rider_id,
            func.max(RiderLocation.created_at)
        ).filter(
            RiderLocation.rider_id.in_(available_ids)
        ).group_by(
            RiderLocation.rider_id
        ).all()

        latest_location_by_id = {
            rider_id: SimpleNamespace(created_at=created_at)
            for rider_id, created_at in location_rows
        }

        # 11. Count active assigned orders.
        active_rows = db.query(
            Order.rider_id,
            func.count(Order.id)
        ).filter(
            Order.rider_id.in_(available_ids),
            Order.status.in_(ACTIVE_ORDER_STATUSES)
        ).group_by(
            Order.rider_id
        ).all()

        active_count_by_id = {
            rider_id: count
            for rider_id, count in active_rows
        }

        # 12. Count unexpired pending offers.
        pending_rows = db.query(
            RiderOffer.rider_id,
            func.count(RiderOffer.id)
        ).filter(
            RiderOffer.rider_id.in_(available_ids),
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at > now
        ).group_by(
            RiderOffer.rider_id
        ).all()

        pending_count_by_id = {
            rider_id: count
            for rider_id, count in pending_rows
        }

        # 13. Build eligible rider candidates.
        candidates = []

        for rider_id in available_ids:
            rider = rider_by_id[rider_id]

            latest_location = latest_location_by_id.get(rider_id)

            if not is_location_fresh(
                latest_location,
                online_since
            ):
                continue

            active_orders = active_count_by_id.get(
                rider_id, 0
            )

            pending_reservations = pending_count_by_id.get(
                rider_id, 0
            )

            if (
                active_orders + pending_reservations
                >= rider.capacity
            ):
                continue

            candidates.append(
                (distances[rider_id], rider_id)
            )

        if not candidates:
            db.commit()
            return {"error": "No online available riders found"}

        # 14. Nearest rider first.
        candidates.sort(key=lambda item: item[0])

        last_retry_message = None

        # 15. Final validation using database locks.
        for nearest_distance, nearest_rider_id in candidates:

            # Lock rider first.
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

            # Lock order second.
            order = db.query(Order).filter(
                Order.id == order_id
            ).with_for_update().populate_existing().first()

            if not order:
                db.rollback()
                return {"error": "Order not found"}

            if order.status != "READY" or order.rider_id is not None:
                db.commit()
                return {
                    "error": "Order is no longer available for dispatch"
                }

            now = datetime.now(timezone.utc)

            # Re-expire old offers.
            db.query(RiderOffer).filter(
                RiderOffer.order_id == order_id,
                RiderOffer.status == "PENDING",
                RiderOffer.expires_at <= now
            ).update(
                {"status": "EXPIRED"},
                synchronize_session=False
            )

            # Recheck active offer.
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
                Order.status.in_(ACTIVE_ORDER_STATUSES)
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

            # Recheck latest location.
            latest_location = db.query(RiderLocation).filter(
                RiderLocation.rider_id == nearest_rider.id
            ).order_by(
                RiderLocation.created_at.desc()
            ).first()

            now = datetime.now(timezone.utc)

            if not is_location_fresh(
                latest_location,
                now - timedelta(
                    seconds=LOCATION_FRESHNESS_SECONDS
                )
            ):
                db.rollback()

                last_retry_message = (
                    "Rider location is stale; retry scheduled"
                )
                continue

            # 16. Create rider offer.
            new_offer = RiderOffer(
                rider_id=nearest_rider.id,
                order_id=order_id,
                status="PENDING",
                expires_at=now + timedelta(
                    seconds=OFFER_EXPIRY_SECONDS
                )
            )

            db.add(new_offer)
            db.commit()
            db.refresh(new_offer)

            # Retry after offer expiry if not accepted.
            dispatch_order_task.apply_async(
                args=[order_id],
                countdown=OFFER_EXPIRY_SECONDS + 1
            )

            return {
                "message": "Rider offer created successfully",
                "order_id": order_id,
                "rider_id": nearest_rider.id,
                "offer_id": new_offer.id,
                "distance_km": round(nearest_distance, 2)
            }

        # 17. Retry if final validation failed.
        if last_retry_message:
            dispatch_order_task.apply_async(
                args=[order_id],
                countdown=5
            )

            return {"message": last_retry_message}

        return {"error": "No online available riders found"}

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()
