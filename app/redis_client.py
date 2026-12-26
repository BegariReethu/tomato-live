
import os
import redis


REDIS_URL = os.getenv(
    "REDIS_URL",
    "redis://localhost:6379"
)

# Support both Redis URLs with and without a database number.
if REDIS_URL.rstrip("/").endswith(":6379"):
    REDIS_URL = f"{REDIS_URL.rstrip('/')}/0"


redis_client = redis.Redis.from_url(
    REDIS_URL,
    decode_responses=True,
    socket_connect_timeout=5,
    socket_timeout=5,
    health_check_interval=30
)


RIDER_LOCATIONS_KEY = "riders:locations"


def update_rider_location(
    rider_id: int,
    latitude: float,
    longitude: float
):
    """Add or update a rider's position in Redis GEO."""

    if rider_id <= 0:
        raise ValueError("Invalid rider ID")

    if not -90 <= latitude <= 90:
        raise ValueError("Invalid latitude")

    if not -180 <= longitude <= 180:
        raise ValueError("Invalid longitude")

    return redis_client.geoadd(
        RIDER_LOCATIONS_KEY,
        (longitude, latitude, str(rider_id))
    )


def find_nearby_riders(
    latitude: float,
    longitude: float,
    radius_km: float = 5
):
    """Find nearby riders, sorted by distance."""

    if not -90 <= latitude <= 90:
        raise ValueError("Invalid latitude")

    if not -180 <= longitude <= 180:
        raise ValueError("Invalid longitude")

    if radius_km <= 0:
        raise ValueError("Radius must be greater than zero")

    return redis_client.georadius(
        RIDER_LOCATIONS_KEY,
        longitude,
        latitude,
        radius_km,
        unit="km",
        withdist=True,
        sort="ASC"
    )


def remove_rider_location(rider_id: int):
    """Remove a rider from Redis GEO."""

    return redis_client.zrem(
        RIDER_LOCATIONS_KEY,
        str(rider_id)
    )


def check_redis_connection():
    """Check whether Redis is reachable."""

    return redis_client.ping()
