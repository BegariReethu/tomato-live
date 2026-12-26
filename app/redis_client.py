import redis

redis_client = redis.Redis(
    host="localhost",
    port=6379,
    db=0,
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