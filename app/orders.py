
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.dispatch_tasks import dispatch_order_task
from app.database import get_db
from app.models import Order
from app.schemas import OrderCreate, OrderResponse, OrderStatusUpdate
from app.auth import require_roles


router = APIRouter(prefix="/api/orders", tags=["Orders"])


ALLOWED_TRANSITIONS = {
    "PLACED": ["ACCEPTED", "CANCELLED"],
    "ACCEPTED": ["READY", "CANCELLED"],
    "READY": ["PICKED_UP"],
    "PICKED_UP": ["DELIVERED"],
    "DELIVERED": [],
    "CANCELLED": []
}


def check_order_access(order, actor):
    role = actor["role"]
    actor_id = actor["id"]

    if role == "customer" and order.customer_id == actor_id:
        return

    if role == "restaurant" and order.restaurant_id == actor_id:
        return

    if role == "rider" and order.rider_id == actor_id:
        return

    raise HTTPException(
        status_code=403,
        detail="You do not have access to this order"
    )


@router.post("", response_model=OrderResponse)
def create_order(
    order_data: OrderCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer"))
):
    if not idempotency_key.strip():
        raise HTTPException(
            status_code=400,
            detail="Idempotency-Key cannot be empty"
        )

    if order_data.customer_id != actor["id"]:
        raise HTTPException(
            status_code=403,
            detail="You can only create orders for yourself"
        )

    existing_order = db.query(Order).filter(
        Order.idempotency_key == idempotency_key
    ).first()

    if existing_order:
        check_order_access(existing_order, actor)
        return existing_order

    new_order = Order(
        customer_id=order_data.customer_id,
        restaurant_id=order_data.restaurant_id,
        total=order_data.total,
        delivery_latitude=order_data.delivery_latitude,
        delivery_longitude=order_data.delivery_longitude,
        status="PLACED",
        idempotency_key=idempotency_key
    )

    try:
        db.add(new_order)
        db.commit()
        db.refresh(new_order)
        return new_order

    except IntegrityError:
        db.rollback()

        existing_order = db.query(Order).filter(
            Order.idempotency_key == idempotency_key
        ).first()

        if existing_order:
            check_order_access(existing_order, actor)
            return existing_order

        raise HTTPException(
            status_code=400,
            detail="Invalid customer or restaurant ID"
        )


@router.post("/{order_id}/status")
def update_order_status(
    order_id: int,
    status_data: OrderStatusUpdate,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("restaurant", "rider"))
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

    new_status = status_data.status.upper()

    if actor["role"] == "restaurant" and new_status not in (
        "ACCEPTED", "READY"
    ):
        raise HTTPException(
            status_code=403,
            detail="Restaurant can only accept orders or mark them READY"
        )

    if actor["role"] == "rider" and new_status not in (
        "PICKED_UP", "DELIVERED"
    ):
        raise HTTPException(
            status_code=403,
            detail="Rider can only update pickup and delivery status"
        )

    if new_status not in ALLOWED_TRANSITIONS.get(order.status, []):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status transition: {order.status} to {new_status}"
        )

    order.status = new_status

    db.commit()
    db.refresh(order)

    # Trigger asynchronous rider dispatch when food is READY.
    if new_status == "READY":
        dispatch_order_task.apply_async(args=[order.id])

    return {
        "message": "Order status updated successfully",
        "order_id": order.id,
        "status": order.status
    }


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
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

    return order


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer"))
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

    if "CANCELLED" not in ALLOWED_TRANSITIONS.get(order.status, []):
        raise HTTPException(
            status_code=400,
            detail=f"Order cannot be cancelled from {order.status}"
        )

    order.status = "CANCELLED"

    db.commit()
    db.refresh(order)

    return {
        "message": "Order cancelled successfully",
        "order_id": order.id,
        "status": order.status
    }
