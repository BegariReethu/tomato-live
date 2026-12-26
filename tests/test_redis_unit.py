
from unittest.mock import MagicMock

from app import redis_client as redis_module


def test_update_rider_location():
    redis_module.redis_client = MagicMock()

    redis_module.update_rider_location(5, 17.385, 78.4867)

    redis_module.redis_client.geoadd.assert_called_once_with(
        "riders:locations",
        (78.4867, 17.385, "5")
    )


def test_find_nearby_riders_default_radius():
    redis_module.redis_client = MagicMock()
    redis_module.redis_client.georadius.return_value = [
        ("5", 0.2)
    ]

    result = redis_module.find_nearby_riders(17.385, 78.4867)

    assert result == [("5", 0.2)]
    redis_module.redis_client.georadius.assert_called_once_with(
        "riders:locations",
        78.4867,
        17.385,
        5,
        unit="km",
        withdist=True,
        sort="ASC"
    )


def test_find_nearby_riders_custom_radius():
    redis_module.redis_client = MagicMock()
    redis_module.redis_client.georadius.return_value = []

    result = redis_module.find_nearby_riders(
        17.385,
        78.4867,
        radius_km=10
    )

    assert result == []


def test_find_nearby_riders_no_results():
    redis_module.redis_client = MagicMock()
    redis_module.redis_client.georadius.return_value = []

    result = redis_module.find_nearby_riders(17.385, 78.4867)

    assert result == []
