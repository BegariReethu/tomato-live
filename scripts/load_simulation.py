
import sys
import math
import time
import uuid
import threading

from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from unittest.mock import patch
from datetime import datetime, timezone

# Make project root importable
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.database import engine, SessionLocal
from app.redis_client import redis_client, update_rider_location
from app.models import (
    Customer,
    Restaurant,
    Rider,
    Order,
    Payment,
    RiderOffer,
    RiderLocation,
)
from app.dispatch_tasks import dispatch_order_task


# -----------------------------
# SAFETY CHECKS
# -----------------------------

if engine.url.database != "tomato_live_test":
    raise RuntimeError(
        f"STOP! Wrong database: {engine.url.database}. "
        "Only tomato_live_test is allowed."
    )

if "--confirm-test-db" not in sys.argv:
    raise RuntimeError(
        "Run with: python scripts/load_simulation.py --confirm-test-db"
    )

if not redis_client.ping():
    raise RuntimeError("Redis is not connected.")

print("Database:", engine.url.database)
print("Redis: connected")
print("Preparing 200 orders and 100 riders...")


# -----------------------------
# SIMULATION SETTINGS
# -----------------------------

RUN_ID = uuid.uuid4().hex[:8]

RIDER_COUNT = 100
ORDER_COUNT = 200
WORKERS = 10

RESTAURANT_LAT = 17.3850
RESTAURANT_LON = 78.4867

customer_ids = []
restaurant_ids = []
rider_ids = []
order_ids = []

db = SessionLocal()

stop_refresh = threading.Event()
refresh_thread = None


try:
    # -------------------------
    # CREATE TEST DATA
    # -------------------------

    customer = Customer(
        name=f"Load Test Customer {RUN_ID}",
        phone=f"LC{RUN_ID}",
    )

    restaurant = Restaurant(
        name=f"Load Test Restaurant {RUN_ID}",
        address="Hyderabad",
        latitude=RESTAURANT_LAT,
        longitude=RESTAURANT_LON,
    )

    db.add_all([customer, restaurant])
    db.flush()

    customer_ids.append(customer.id)
    restaurant_ids.append(restaurant.id)

    riders = []
    locations = []

    now = datetime.now(timezone.utc)

    for i in range(RIDER_COUNT):
        angle = (2 * math.pi * i) / RIDER_COUNT

        latitude = (
            RESTAURANT_LAT + 0.015 * math.cos(angle)
        )

        longitude = (
            RESTAURANT_LON + 0.015 * math.sin(angle)
        )

        rider = Rider(
            name=f"Load Rider {RUN_ID}-{i}",
            phone=f"LR{RUN_ID}{i:03d}",
            latitude=latitude,
            longitude=longitude,
            is_available=1,
            capacity=2,
        )

        riders.append(rider)

    db.add_all(riders)
    db.flush()

    rider_ids.extend(rider.id for rider in riders)

    for rider in riders:
        locations.append(
            RiderLocation(
                rider_id=rider.id,
                latitude=rider.latitude,
                longitude=rider.longitude,
                created_at=now,
            )
        )

    db.add_all(locations)

    orders = []

    for i in range(ORDER_COUNT):
        order = Order(
            customer_id=customer.id,
            restaurant_id=restaurant.id,
            status="READY",
            total=250.0,
            delivery_latitude=RESTAURANT_LAT + 0.005,
            delivery_longitude=RESTAURANT_LON + 0.005,
            idempotency_key=f"loadsim-{RUN_ID}-{i}",
        )

        orders.append(order)

    db.add_all(orders)
    db.flush()

    order_ids.extend(order.id for order in orders)

    payments = [
        Payment(
            webhook_id=f"loadsim-{RUN_ID}-{i}",
            order_id=order.id,
            amount=250.0,
            status="SUCCESS",
        )
        for i, order in enumerate(orders)
    ]

    db.add_all(payments)
    db.commit()

    # -------------------------
    # ADD RIDERS TO REDIS GEO
    # -------------------------

    for rider in riders:
        update_rider_location(
            rider.id,
            rider.latitude,
            rider.longitude,
        )

    print(f"Created {RIDER_COUNT} riders.")
    print(f"Created {ORDER_COUNT} paid, ready orders.")
    print("Starting concurrent dispatch...")

    # -------------------------
    # CONTINUOUS RIDER MOVEMENT
    # -------------------------

    def refresh_rider_locations():
        movement_step = 0

        while not stop_refresh.is_set():
            refresh_db = SessionLocal()

            try:
                current_time = datetime.now(timezone.utc)
                movement_step += 1

                for i, rider in enumerate(riders):
                    angle = (
                        2 * math.pi * i / RIDER_COUNT
                    ) + (movement_step * 0.02)

                    latitude = (
                        RESTAURANT_LAT
                        + 0.015 * math.cos(angle)
                    )

                    longitude = (
                        RESTAURANT_LON
                        + 0.015 * math.sin(angle)
                    )

                    refresh_db.add(
                        RiderLocation(
                            rider_id=rider.id,
                            latitude=latitude,
                            longitude=longitude,
                            created_at=current_time,
                        )
                    )

                    update_rider_location(
                        rider.id,
                        latitude,
                        longitude,
                    )

                refresh_db.commit()

            except Exception as exc:
                refresh_db.rollback()
                print("Location refresh error:", exc)

            finally:
                refresh_db.close()

            stop_refresh.wait(10)

    refresh_thread = threading.Thread(
        target=refresh_rider_locations,
        daemon=True,
    )

    refresh_thread.start()

    # -------------------------
    # RUN ACTUAL DISPATCH TASKS
    # -------------------------

    def run_dispatch(order_id):
        try:
            result = dispatch_order_task.run(order_id)
            return order_id, result, None

        except Exception as exc:
            return order_id, None, str(exc)

    start_time = time.perf_counter()

    results = []
    exceptions = []

    # Suppress delayed Celery retries.
    # This test measures one concurrent dispatch wave.

    try:
        with patch.object(
            dispatch_order_task,
            "apply_async",
            return_value=None,
        ):
            with ThreadPoolExecutor(
                max_workers=WORKERS
            ) as executor:

                futures = [
                    executor.submit(run_dispatch, order_id)
                    for order_id in order_ids
                ]

                for future in as_completed(futures):
                    order_id, result, error = future.result()

                    results.append((order_id, result))

                    if error:
                        exceptions.append(
                            (order_id, error)
                        )

    finally:
        stop_refresh.set()

        if refresh_thread:
            refresh_thread.join(timeout=15)

    elapsed = time.perf_counter() - start_time

    # -------------------------
    # COLLECT RESULTS
    # -------------------------

    db.expire_all()

    offers = (
        db.query(RiderOffer)
        .filter(
            RiderOffer.order_id.in_(order_ids)
        )
        .all()
    )

    now = datetime.now(timezone.utc)

    all_offers = offers

    active_pending_offers = []
    expired_pending_offers = []

    for offer in all_offers:
        expiry = offer.expires_at

        if expiry and expiry.tzinfo is None:
            expiry = expiry.replace(
                tzinfo=timezone.utc
            )

        if (
            offer.status == "PENDING"
            and expiry is not None
            and expiry > now
        ):
            active_pending_offers.append(offer)

        elif (
            offer.status == "PENDING"
            and (
                expiry is None
                or expiry <= now
            )
        ):
            expired_pending_offers.append(offer)

    # -------------------------
    # RIDER OFFER COUNTS
    # -------------------------

    active_offers_per_rider = {}

    for offer in active_pending_offers:
        active_offers_per_rider[offer.rider_id] = (
            active_offers_per_rider.get(
                offer.rider_id, 0
            ) + 1
        )

    all_offers_per_rider = {}

    for offer in all_offers:
        all_offers_per_rider[offer.rider_id] = (
            all_offers_per_rider.get(
                offer.rider_id, 0
            ) + 1
        )

    # -------------------------
    # ORDER COUNTS
    # -------------------------

    orders_with_any_offer = len({
        offer.order_id for offer in all_offers
    })

    orders_with_active_offer = len({
        offer.order_id
        for offer in active_pending_offers
    })

    orders_without_offer = (
        ORDER_COUNT - orders_with_any_offer
    )

    # -------------------------
    # ERROR BREAKDOWN
    # -------------------------

    returned_errors = [
        (order_id, result)
        for order_id, result in results
        if isinstance(result, dict)
        and "error" in result
    ]

    error_reasons = Counter(
        str(result.get("error", "Unknown error"))
        for _, result in returned_errors
    )

    exception_reasons = Counter(
        str(error)
        for _, error in exceptions
    )

    total_errors = (
        len(exceptions) + len(returned_errors)
    )

    # -------------------------
    # PRINT RESULTS
    # -------------------------

    print("\n========== LOAD TEST RESULTS ==========")

    print(f"Orders submitted:             {ORDER_COUNT}")
    print(f"Riders created:               {RIDER_COUNT}")
    print(f"Total offers created:         {len(all_offers)}")

    print(
        f"Currently active offers:      "
        f"{len(active_pending_offers)}"
    )

    print(
        f"Expired but still PENDING:    "
        f"{len(expired_pending_offers)}"
    )

    print(
        f"Orders with any offer:        "
        f"{orders_with_any_offer}"
    )

    print(
        f"Orders with active offer:     "
        f"{orders_with_active_offer}"
    )

    print(
        f"Orders without offer:         "
        f"{orders_without_offer}"
    )

    print(f"Dispatch errors:              {total_errors}")

    print(
        f"Riders with active offers:    "
        f"{len(active_offers_per_rider)}"
    )

    print(
        f"Riders receiving any offer:   "
        f"{len(all_offers_per_rider)}"
    )

    print(
        "Max active offers per rider: ",
        max(active_offers_per_rider.values(), default=0),
    )

    print(
        "Max total offers per rider:  ",
        max(all_offers_per_rider.values(), default=0),
    )

    print(
        f"Dispatch execution:           "
        f"{elapsed:.2f} seconds"
    )

    if elapsed > 0:
        print(
            f"Throughput:                   "
            f"{ORDER_COUNT / elapsed:.2f} orders/second"
        )

    # -------------------------
    # ERROR DETAILS
    # -------------------------

    print("\n========== ERROR BREAKDOWN ==========")

    print("Returned application errors:")

    if error_reasons:
        for reason, count in error_reasons.most_common():
            print(f"  {reason}: {count}")
    else:
        print("  None")

    print("\nPython exceptions:")

    if exception_reasons:
        for reason, count in exception_reasons.most_common():
            print(f"  {reason}: {count}")
    else:
        print("  None")

    if returned_errors:
        print("\nFirst 10 returned errors:")

        for order_id, result in returned_errors[:10]:
            print(f"Order {order_id}: {result}")

    if exceptions:
        print("\nFirst 10 exceptions:")

        for order_id, error in exceptions[:10]:
            print(f"Order {order_id}: {error}")

    print("=======================================")

finally:
    # -------------------------
    # STOP REFRESH THREAD
    # -------------------------

    stop_refresh.set()

    if refresh_thread and refresh_thread.is_alive():
        refresh_thread.join(timeout=15)

    # -------------------------
    # CLEAN UP ONLY OUR DATA
    # -------------------------

    db.rollback()

    try:
        if order_ids:
            db.query(RiderOffer).filter(
                RiderOffer.order_id.in_(order_ids)
            ).delete(synchronize_session=False)

            db.query(Payment).filter(
                Payment.order_id.in_(order_ids)
            ).delete(synchronize_session=False)

            db.query(Order).filter(
                Order.id.in_(order_ids)
            ).delete(synchronize_session=False)

        if rider_ids:
            db.query(RiderLocation).filter(
                RiderLocation.rider_id.in_(rider_ids)
            ).delete(synchronize_session=False)

            db.query(Rider).filter(
                Rider.id.in_(rider_ids)
            ).delete(synchronize_session=False)

        if restaurant_ids:
            db.query(Restaurant).filter(
                Restaurant.id.in_(restaurant_ids)
            ).delete(synchronize_session=False)

        if customer_ids:
            db.query(Customer).filter(
                Customer.id.in_(customer_ids)
            ).delete(synchronize_session=False)

        db.commit()

        if rider_ids:
            redis_client.zrem(
                "riders:locations",
                *rider_ids,
            )

        print("\nSimulation data cleanup completed.")

    except Exception as cleanup_error:
        db.rollback()

        print("\nCLEANUP ERROR:", cleanup_error)
        print(
            "Please report this error before "
            "running another simulation."
        )

    finally:
        db.close()
