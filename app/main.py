
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Request, Header
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_
from datetime import datetime, timezone, timedelta

from app.database import get_db, engine, Base
from app import models, support
from app.redis_client import update_rider_location as save_rider_location_to_redis
from app.orders import router as orders_router
from app.eval import router as eval_router
from app.auth import require_roles
from app.orders import check_order_access
from app.models import (
    Rider,
    RiderLocation,
    RiderOffer,
    Order,
    Payment
)
from app.schemas import RiderLocationCreate
from app.dispatch_tasks import dispatch_order_task

import os
import asyncio
import json
import hmac
import hashlib
import time
import math
import logging
logger = logging.getLogger(__name__)


# -------------------------
# DATABASE INITIALIZATION
# -------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


# -------------------------
# FASTAPI APPLICATION
# -------------------------

app = FastAPI(
    title="Tomato Live API",
    description="Food order dispatch and live tracking backend",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(eval_router)
app.include_router(support.router)
app.include_router(orders_router)


# -------------------------
# DISTANCE CALCULATION
# -------------------------

def calculate_distance(lat1, lon1, lat2, lon2):
    earth_radius = 6371

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return earth_radius * c


# -------------------------
# ETA CALCULATION
# -------------------------

def calculate_eta(rider, order):
    if not rider:
        return {
            "distance_km": None,
            "eta_minutes": None,
            "estimated_arrival_at": None
        }

    if (
        rider.latitude is None
        or rider.longitude is None
        or order.delivery_latitude is None
        or order.delivery_longitude is None
    ):
        return {
            "distance_km": None,
            "eta_minutes": None,
            "estimated_arrival_at": None
        }

    straight_distance = calculate_distance(
        float(rider.latitude),
        float(rider.longitude),
        float(order.delivery_latitude),
        float(order.delivery_longitude)
    )

    road_distance = straight_distance * 1.3
    average_speed_kmph = 25

    travel_minutes = (road_distance / average_speed_kmph) * 60
    eta_minutes = math.ceil(travel_minutes + 5)

    arrival_time = (
        datetime.now(timezone.utc)
        + timedelta(minutes=eta_minutes)
    )

    return {
        "distance_km": round(road_distance, 2),
        "eta_minutes": eta_minutes,
        "estimated_arrival_at": arrival_time.isoformat()
    }


# -------------------------
# HOME AND HEALTH
# -------------------------

@app.get("/")
def home():
    return {
        "message": "Welcome to Tomato Live Backend!",
        "status": "running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "Tomato Live"
    }


# -------------------------
# RIDER LOCATION
# -------------------------

@app.post("/api/riders/{rider_id}/location")
def update_rider_location(
    rider_id: int,
    location_data: RiderLocationCreate,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("rider"))
):
    if actor["id"] != rider_id:
        raise HTTPException(
            status_code=403,
            detail="You can only update your own location"
        )

    rider = db.query(Rider).filter(
        Rider.id == rider_id
    ).first()

    if not rider:
        raise HTTPException(
            status_code=404,
            detail="Rider not found"
        )

    if not -90 <= location_data.latitude <= 90:
        raise HTTPException(
            status_code=400,
            detail="Invalid latitude"
        )

    if not -180 <= location_data.longitude <= 180:
        raise HTTPException(
            status_code=400,
            detail="Invalid longitude"
        )

    try:
        rider.latitude = location_data.latitude
        rider.longitude = location_data.longitude

        # Mark rider available after location update.
        rider.is_available = 1

        new_location = RiderLocation(
            rider_id=rider_id,
            latitude=location_data.latitude,
            longitude=location_data.longitude
        )

        db.add(new_location)

        save_rider_location_to_redis(
            rider_id,
            location_data.latitude,
            location_data.longitude
        )

        db.commit()
        db.refresh(rider)

        return {
            "message": "Rider location updated successfully",
            "rider_id": rider_id,
            "latitude": rider.latitude,
            "longitude": rider.longitude,
            "is_available": rider.is_available
        }

    except Exception:
        logger.exception(
            "Rider location update failed for rider_id=%s",
            rider_id
        )
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Rider location update failed"
        )


# -------------------------
# RIDER OFFERS
# -------------------------

@app.get("/api/riders/{rider_id}/offers")
def get_rider_offers(
    rider_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("rider"))
):
    if actor["id"] != rider_id:
        raise HTTPException(
            status_code=403,
            detail="You can only view your own offers"
        )

    rider = db.query(Rider).filter(
        Rider.id == rider_id
    ).first()

    if not rider:
        raise HTTPException(
            status_code=404,
            detail="Rider not found"
        )

    now = datetime.now(timezone.utc)

    offers = db.query(RiderOffer).filter(
        RiderOffer.rider_id == rider_id,
        RiderOffer.status == "PENDING",
        or_(
            RiderOffer.expires_at.is_(None),
            RiderOffer.expires_at > now
        )
    ).all()

    return {
        "offers": [
            {
                "offer_id": offer.id,
                "order_id": offer.order_id
            }
            for offer in offers
        ]
    }


# -------------------------
# DISPATCH ORDER
# -------------------------

@app.post("/api/orders/{order_id}/dispatch")
def dispatch_order(
    order_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("restaurant"))
):
    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order.restaurant_id != actor["id"]:
        raise HTTPException(
            status_code=403,
            detail="You can only dispatch orders from your restaurant"
        )

    if order.status != "READY" or order.rider_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Order is not available for dispatch"
        )

    task = dispatch_order_task.delay(order_id)

    return {
        "message": "Order dispatch queued successfully",
        "order_id": order_id,
        "task_id": task.id,
        "status": "QUEUED"
    }


# -------------------------
# ACCEPT RIDER OFFER
# -------------------------

@app.post("/api/riders/{rider_id}/offers/{offer_id}/accept")
def accept_rider_offer(
    rider_id: int,
    offer_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("rider"))
):
    if actor["id"] != rider_id:
        raise HTTPException(
            status_code=403,
            detail="You can only accept offers assigned to you"
        )

    try:
        offer_ref = db.query(RiderOffer.order_id).filter(
            RiderOffer.id == offer_id,
            RiderOffer.rider_id == rider_id
        ).first()

        if not offer_ref:
            raise HTTPException(
                status_code=404,
                detail="Offer not found"
            )

        rider = db.query(Rider).filter(
            Rider.id == rider_id
        ).with_for_update().first()

        if not rider:
            raise HTTPException(
                status_code=404,
                detail="Rider not found"
            )

        if not rider.is_available:
            raise HTTPException(
                status_code=400,
                detail="Rider is unavailable"
            )

        order = db.query(Order).filter(
            Order.id == offer_ref[0]
        ).with_for_update().first()

        if not order:
            raise HTTPException(
                status_code=404,
                detail="Order not found"
            )

        offer = db.query(RiderOffer).filter(
            RiderOffer.id == offer_id,
            RiderOffer.rider_id == rider_id
        ).with_for_update().populate_existing().first()

        if not offer or offer.status != "PENDING":
            raise HTTPException(
                status_code=400,
                detail="Offer is no longer available"
            )

        now = datetime.now(timezone.utc)

        if offer.expires_at:
            expiry_time = offer.expires_at

            if expiry_time.tzinfo is None:
                expiry_time = expiry_time.replace(
                    tzinfo=timezone.utc
                )

            if now > expiry_time:
                offer.status = "EXPIRED"
                db.commit()

                raise HTTPException(
                    status_code=400,
                    detail="Offer has expired"
                )

        if order.rider_id is not None or order.status != "READY":
            raise HTTPException(
                status_code=400,
                detail="Order is already assigned or unavailable"
            )

        payment = db.query(Payment).filter(
            Payment.order_id == order.id,
            Payment.status == "SUCCESS"
        ).first()

        if not payment:
            raise HTTPException(
                status_code=400,
                detail="Payment not completed for this order"
            )

        active_orders = db.query(Order).filter(
            Order.rider_id == rider_id,
            Order.status.in_([
                "ACCEPTED",
                "READY",
                "PICKED_UP"
            ])
        ).count()

        pending_reservations = db.query(RiderOffer).filter(
            RiderOffer.rider_id == rider_id,
            RiderOffer.status == "PENDING",
            RiderOffer.id != offer_id,
            or_(
                RiderOffer.expires_at.is_(None),
                RiderOffer.expires_at > now
            )
        ).count()

        if active_orders + pending_reservations >= rider.capacity:
            raise HTTPException(
                status_code=400,
                detail="Rider capacity is full"
            )

        order.rider_id = rider_id
        offer.status = "ACCEPTED"

        db.commit()
        db.refresh(order)
        db.refresh(offer)

        return {
            "message": "Offer accepted successfully",
            "rider_id": rider_id,
            "order_id": order.id,
            "offer_id": offer.id,
            "active_orders": active_orders + 1,
            "capacity": rider.capacity
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not accept offer"
        )


# -------------------------
# LIVE ORDER TRACKING - SSE
# -------------------------

@app.get("/api/orders/{order_id}/track")
async def track_order(
    order_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer", "restaurant", "rider"))
):
    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    check_order_access(order, actor)
    db.close()

    async def event_stream():
        while True:
            db_generator = get_db()
            current_db = next(db_generator)

            try:
                current_order = current_db.query(Order).filter(
                    Order.id == order_id
                ).first()

                if not current_order:
                    break

                rider = None

                if current_order.rider_id:
                    rider = current_db.query(Rider).filter(
                        Rider.id == current_order.rider_id
                    ).first()

                eta_data = calculate_eta(rider, current_order)

                data = {
                    "order_id": current_order.id,
                    "status": current_order.status,
                    "rider_id": current_order.rider_id,
                    "latitude": rider.latitude if rider else None,
                    "longitude": rider.longitude if rider else None,
                    "estimated_distance_km": eta_data["distance_km"],
                    "eta_minutes": eta_data["eta_minutes"],
                    "estimated_arrival_at": eta_data["estimated_arrival_at"],
                    "updated_at": datetime.now(timezone.utc).isoformat()
                }

                yield f"data: {json.dumps(data)}\n\n"

                if current_order.status in ["DELIVERED", "CANCELLED"]:
                    break

            finally:
                current_db.close()
                db_generator.close()

            await asyncio.sleep(5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream"
    )


# -------------------------
# PAYMENT WEBHOOK
# -------------------------

@app.post("/api/payments/webhook")
async def payment_webhook(
    request: Request,
    x_signature: str = Header(None, alias="X-Signature"),
    db: Session = Depends(get_db)
):
    secret = os.getenv("PAYMENT_WEBHOOK_SECRET")

    if not secret:
        raise HTTPException(
            status_code=500,
            detail="Webhook secret is not configured"
        )

    if not x_signature:
        raise HTTPException(
            status_code=401,
            detail="Missing webhook signature"
        )

    try:
        signature_parts = dict(
            item.split("=", 1)
            for item in x_signature.split(",")
        )

        timestamp = signature_parts["t"]
        received_signature = signature_parts["v1"]

    except (ValueError, KeyError):
        raise HTTPException(
            status_code=401,
            detail="Invalid signature format"
        )

    try:
        timestamp_int = int(timestamp)
    except ValueError:
        raise HTTPException(
            status_code=401,
            detail="Invalid signature timestamp"
        )

    if abs(time.time() - timestamp_int) > 300:
        raise HTTPException(
            status_code=401,
            detail="Webhook timestamp expired"
        )

    raw_body = await request.body()

    signed_payload = timestamp.encode() + b"." + raw_body

    expected_signature = hmac.new(
        secret.encode(),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(
        expected_signature,
        received_signature
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid webhook signature"
        )

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Invalid JSON body"
        )

    if payload.get("type") != "payment.succeeded":
        raise HTTPException(
            status_code=400,
            detail="Unsupported payment event"
        )

    payment_id = payload.get("id")
    data = payload.get("data", {})

    order_id = data.get("order_id")
    amount = data.get("amount")

    if not payment_id or order_id is None or amount is None:
        raise HTTPException(
            status_code=400,
            detail="Missing payment information"
        )

    existing_payment = db.query(Payment).filter(
        Payment.webhook_id == payment_id
    ).first()

    if existing_payment:
        return {
            "message": "Webhook already processed",
            "order_id": existing_payment.order_id
        }

    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    try:
        payment_amount = float(amount)
        order_amount = float(order.total)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Invalid payment amount"
        )

    if not math.isfinite(payment_amount) or payment_amount < 0:
        raise HTTPException(
            status_code=400,
            detail="Invalid payment amount"
        )

    if abs(order_amount - payment_amount) > 0.01:
        raise HTTPException(
            status_code=400,
            detail="Payment amount does not match order total"
        )

    payment = Payment(
        webhook_id=payment_id,
        order_id=order_id,
        amount=amount,
        status="SUCCESS"
    )

    try:
        db.add(payment)
        db.commit()

    except Exception:
        db.rollback()

        existing_payment = db.query(Payment).filter(
            Payment.webhook_id == payment_id
        ).first()

        if existing_payment:
            return {
                "message": "Webhook already processed",
                "order_id": existing_payment.order_id
            }

        raise HTTPException(
            status_code=500,
            detail="Could not process payment"
        )

    return {
        "message": "Payment processed successfully",
        "order_id": order_id,
        "payment_status": "SUCCESS"
    }
