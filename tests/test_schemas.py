import pytest
from pydantic import ValidationError
from app.schemas import OrderCreate, RiderLocationCreate
def test_order_rejects_zero_total():
    with pytest.raises(ValidationError):
        OrderCreate(
            customer_id=1,
            restaurant_id=1,
            total=0
        )
def test_order_rejects_negative_total():
    with pytest.raises(ValidationError):
        OrderCreate(
            customer_id=1,
            restaurant_id=1,
            total=-100
        )
def test_rider_location_rejects_invalid_latitude():
    with pytest.raises(ValidationError):
        RiderLocationCreate(
            latitude=200,
            longitude=78.487
        )
def test_rider_location_rejects_invalid_longitude():
    with pytest.raises(ValidationError):
        RiderLocationCreate(
            latitude=17.3855,
            longitude=200
        )
