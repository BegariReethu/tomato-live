
import os
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from jose import jwt

from app.database import get_db
from app.models import Customer, Restaurant, Rider


router = APIRouter()

JWT_SECRET = os.getenv("JWT_SECRET_KEY", "tomato-live-dev-secret")
JWT_ALGORITHM = "HS256"


class NearLocation(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class EvalActorsRequest(BaseModel):
    riders: int = Field(ge=0, le=100)
    restaurants: int = Field(ge=0, le=100)
    customers: int = Field(ge=0, le=100)
    near: NearLocation
    rider_capacity: int = Field(default=2, ge=1, le=10)


def create_token(actor_id: int, role: str):
    return jwt.encode(
        {
            "sub": str(actor_id),
            "role": role,
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )


@router.post("/api/eval/actors")
def create_eval_actors(
    data: EvalActorsRequest,
    db: Session = Depends(get_db)
):
    if os.getenv("ENABLE_EVAL_ENDPOINTS", "false").lower() not in (
        "true", "1", "yes"
    ):
        raise HTTPException(
            status_code=404,
            detail="Evaluation endpoints are disabled"
        )

    riders_result = []
    restaurants_result = []
    customers_result = []

    try:
        for i in range(data.riders):
            unique = uuid.uuid4().hex[:12]
            rider = Rider(
                name=f"Eval Rider {unique}",
                phone=f"9{unique[:9]}",
                latitude=data.near.lat,
                longitude=data.near.lng,
                is_available=1,
                capacity=data.rider_capacity
            )
            db.add(rider)
            db.flush()

            riders_result.append({
                "id": rider.id,
                "token": create_token(rider.id, "rider"),
                "capacity": rider.capacity
            })

        for i in range(data.restaurants):
            unique = uuid.uuid4().hex[:12]
            restaurant = Restaurant(
                name=f"Eval Restaurant {unique}",
                address="Evaluation Test Location",
                latitude=data.near.lat,
                longitude=data.near.lng
            )
            db.add(restaurant)
            db.flush()

            restaurants_result.append({
                "id": restaurant.id,
                "token": create_token(restaurant.id, "restaurant")
            })

        for i in range(data.customers):
            unique = uuid.uuid4().hex[:12]
            customer = Customer(
                name=f"Eval Customer {unique}",
                phone=f"8{unique[:9]}"
            )
            db.add(customer)
            db.flush()

            customers_result.append({
                "id": customer.id,
                "token": create_token(customer.id, "customer")
            })

        db.commit()

        return {
            "riders": riders_result,
            "restaurants": restaurants_result,
            "customers": customers_result
        }

    except Exception:
        db.rollback()
        raise
