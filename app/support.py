
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Order, Rider
from app.auth import require_roles

router = APIRouter(prefix="/api/support", tags=["AI Support"])


class SupportAskRequest(BaseModel):
    order_id: int
    question: str = Field(min_length=3, max_length=500)


# Check whether customer owns the order
def get_customer_order(order_id: int, db: Session, actor):
    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order.customer_id != actor["id"]:
        raise HTTPException(
            status_code=403,
            detail="Access denied"
        )

    return order


# Tool 1: Get actual order status
def get_order_status(order_id: int, db: Session):
    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    return {
        "tool": "get_order_status",
        "order_id": order.id,
        "status": order.status,
        "rider_id": order.rider_id,
        "total": float(order.total)
    }


# Tool 2: Classify order delay
def classify_order_delay(order_id: int, db: Session):
    order = db.query(Order).filter(
        Order.id == order_id
    ).first()

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    if order.status in ["DELIVERED", "CANCELLED"]:
        classification = "COMPLETED"
        message = "Order is no longer in progress."

    elif order.status == "PLACED":
        classification = "AWAITING_DISPATCH"
        message = "Order is waiting for rider assignment."

    elif order.status == "ACCEPTED":
        classification = "PREPARATION"
        message = (
            "Rider has accepted the order. "
            "Restaurant preparation may be in progress."
        )

    elif order.status == "READY":
        classification = "AWAITING_PICKUP"
        message = "Order is ready and waiting for rider pickup."

    elif order.status == "PICKED_UP":
        classification = "IN_TRANSIT"
        message = "Order has been picked up and is in transit."

    else:
        classification = "UNKNOWN"
        message = "Order status requires investigation."

    rider = None

    if order.rider_id:
        rider = db.query(Rider).filter(
            Rider.id == order.rider_id
        ).first()

    return {
        "tool": "classify_order_delay",
        "order_id": order.id,
        "status": order.status,
        "classification": classification,
        "message": message,
        "rider_available": rider is not None
    }


# Tool API: Order status
@router.get("/tools/order-status/{order_id}")
def order_status_tool(
    order_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer"))
):
    get_customer_order(order_id, db, actor)

    return get_order_status(order_id, db)


# Tool API: Delay classification
@router.get("/tools/delay/{order_id}")
def delay_tool(
    order_id: int,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer"))
):
    get_customer_order(order_id, db, actor)

    return classify_order_delay(order_id, db)


# Main AI support endpoint
@router.post("/ask")
def ask_support(
    request: SupportAskRequest,
    db: Session = Depends(get_db),
    actor=Depends(require_roles("customer"))
):
    order = get_customer_order(
        request.order_id,
        db,
        actor
    )

    question = request.question.lower()

    if any(word in question for word in [
        "late", "delay", "why", "slow"
    ]):
        result = classify_order_delay(
            request.order_id,
            db
        )

        answer = (
            f"Your order is currently {result['status']}. "
            f"{result['message']}"
        )

        tool = "classify_order_delay"

    else:
        result = get_order_status(
            request.order_id,
            db
        )

        if result["rider_id"] is not None:
            answer = (
                f"Your order status is {result['status']}. "
                f"Rider {result['rider_id']} has been assigned."
            )
        else:
            answer = (
                f"Your order status is {result['status']}. "
                "A rider has not yet been assigned."
            )

        tool = "get_order_status"

    return {
        "order_id": order.id,
        "question": request.question,
        "answer": answer,
        "tool_used": tool,
        "data": result
    }
