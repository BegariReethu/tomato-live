from app.database import engine, Base
from app import models
from sqlalchemy import text

Base.metadata.create_all(bind=engine)

with engine.connect() as connection:
    connection.execute(text("""
        ALTER TABLE orders
        ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(100) UNIQUE
    """))

    connection.execute(text("""
        ALTER TABLE rider_offers
        ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP WITH TIME ZONE
    """))

    connection.commit()

print("Database schema updated successfully!")