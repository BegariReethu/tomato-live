
from pydantic import BaseModel, Field, ConfigDict
from typing import Optional


class OrderCreate(BaseModel):
    customer_id: int
    restaurant_id: int
    total: float = Field(gt=0)

    delivery_latitude: Optional[float] = Field(
        default=None, ge=-90, le=90
    )
    delivery_longitude: Optional[float] = Field(
        default=None, ge=-180, le=180
    )


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    restaurant_id: int
    rider_id: Optional[int] = None
    status: str
    total: float
    delivery_latitude: Optional[float] = None
    delivery_longitude: Optional[float] = None


class OrderStatusUpdate(BaseModel):
    status: str


class RiderLocationCreate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
