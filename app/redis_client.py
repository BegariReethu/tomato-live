import os
import redis

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

redis_client = redis.Redis.from_url(
    f"{REDIS_URL}/0",
    decode_responses=True
)


def update_rider_location(rider_id: int, latitude: float, longitude: float):
    redis_client.geoadd(
        "riders:locations",
        (longitude, latitude, str(rider_id))
    )


def find_nearby_riders(latitude: float, longitude: float, radius_km: float = 5):
    return redis_client.georadius(
        "riders:locations",
        longitude,
        latitude,
        radius_km,
        unit="km",
        withdist=True,
        sort="ASC"
    )