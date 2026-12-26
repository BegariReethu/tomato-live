
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

load_dotenv()

# Prefer hosted DATABASE_URL.
# If it is not configured, use the local PostgreSQL settings.
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    password = os.getenv("DB_PASSWORD")

    if not password:
        raise RuntimeError(
            "Set DATABASE_URL or DB_PASSWORD in your environment"
        )

    database_name = os.getenv("DATABASE_NAME", "tomato_live")

    DATABASE_URL = (
        f"postgresql+psycopg://postgres:{quote_plus(password)}"
        f"@localhost:5432/{database_name}"
    )

# Normalize common PostgreSQL hosting URL formats for psycopg 3.
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://",
        "postgresql+psycopg://",
        1
    )
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg://",
        1
    )

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()
