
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
        # 1. Validate order.
        order = db.query(Order).filter(
            Order.id == order_id
        ).first()

        if not order:
            return {"error": "Order not found"}

        if order.status != "READY" or order.rider_id is not None:
            return {"error": "Order is not available for dispatch"}

        # 2. Verify payment.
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
        online_since = now - timedelta(seconds=60)

        # 4. Expire old offers.
        db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at <= now
        ).update(
            {"status": "EXPIRED"},
            synchronize_session=False
        )

        # 5. Check existing active offer.
        pending_offer = db.query(RiderOffer).filter(
            RiderOffer.order_id == order_id,
            RiderOffer.status == "PENDING",
            RiderOffer.expires_at > now
        ).first()

        if pending_offer:
            db.commit()
            return {"message": "An offer is already pending"}

        # 6. Get previously attempted riders.
        attempted_rows = db.query(
            RiderOffer.rider_id
        ).filter(
            RiderOffer.order_id == order_id
        ).all()

        attempted_ids = {
            rider_id for (rider_id,) in attempted_rows
        }

        # 7. Find nearby riders using Redis GEO.
        nearby_riders = find_nearby_riders(
            restaurant.latitude,
            restaurant.longitude,
            radius_km=5
        )

        if not nearby_riders:
            db.commit()
            return {"error": "No online available riders found"}

        # Keep the closest distance for each rider.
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

        # 8. BATCH QUERY: available riders.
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

        # 9. BATCH QUERY: latest location timestamps.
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

        # 10. BATCH QUERY: active assigned orders.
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

        # 11. BATCH QUERY: unexpired pending reservations.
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

        # 12. Build eligible candidates.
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

        candidates.sort(key=lambda item: item[0])

        last_retry_message = None

        # 13. Final validation with database locks.
        for nearest_distance, nearest_rider_id in candidates:

            # Always lock rider FIRST.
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

            # Always lock order SECOND.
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

            # Recheck and expire offers.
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

            # Recheck rider capacity under rider lock.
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

            # 14. Create the 30-second offer.
            new_offer = RiderOffer(
                rider_id=nearest_rider.id,
                order_id=order_id,
                status="PENDING",
                expires_at=now + timedelta(seconds=30)
            )

            db.add(new_offer)
            db.commit()
            db.refresh(new_offer)

            # Schedule retry after offer expiry.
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

        # 15. Retry if final validation failed.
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
