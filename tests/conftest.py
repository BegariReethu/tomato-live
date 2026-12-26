
from app.database import Base, engine, SessionLocal
from app.models import (
    Customer,
    Restaurant,
    Rider,
    Order,
)


# Create tables in the selected test database.
Base.metadata.create_all(bind=engine)


def seed_test_data():
    db = SessionLocal()

    try:
        # Customer ID 1
        if not db.query(Customer).filter(Customer.id == 1).first():
            db.add(Customer(
                id=1,
                name="Test Customer",
                phone="9000000001"
            ))

        # Restaurant ID 1
        if not db.query(Restaurant).filter(Restaurant.id == 1).first():
            db.add(Restaurant(
                id=1,
                name="Test Restaurant",
                address="Hyderabad",
                latitude=17.385,
                longitude=78.4867
            ))

        # Restaurant ID 10
        if not db.query(Restaurant).filter(Restaurant.id == 10).first():
            db.add(Restaurant(
                id=10,
                name="Dispatch Test Restaurant",
                address="Hyderabad",
                latitude=17.385,
                longitude=78.4867
            ))

        # Riders 15 and 16
        for rider_id in [15, 16]:
            if not db.query(Rider).filter(
                Rider.id == rider_id
            ).first():
                db.add(Rider(
                    id=rider_id,
                    name=f"Test Rider {rider_id}",
                    phone=f"90000000{rider_id:02d}",
                    latitude=17.3855,
                    longitude=78.487,
                    is_available=1,
                    capacity=2
                ))

        db.commit()

        # Order 18 belongs to restaurant 10.
        if not db.query(Order).filter(Order.id == 18).first():
            db.add(Order(
                id=18,
                customer_id=1,
                restaurant_id=10,
                total=250,
                status="PLACED"
            ))

        # Order 21 belongs to customer 1 and restaurant 1.
        if not db.query(Order).filter(Order.id == 21).first():
            db.add(Order(
                id=21,
                customer_id=1,
                restaurant_id=1,
                total=400,
                status="PLACED"
            ))

        db.commit()

    finally:
        db.close()


seed_test_data()
