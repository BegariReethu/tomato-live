
from fastapi.testclient import TestClient

from app.main import app
from app.eval import create_token
from app.database import SessionLocal
from app.models import Rider

client = TestClient(app)


def test_location_update_requires_authentication():
    response = client.post(
        "/api/riders/15/location",
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 401


def test_customer_cannot_update_rider_location():
    token = create_token(1, "customer")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 403


def test_rider_cannot_update_another_riders_location():
    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/16/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 403


def test_invalid_location_coordinates():
    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 200,
            "longitude": 300
        }
    )

    assert response.status_code == 422


def test_nonexistent_rider_location_returns_404():
    token = create_token(999999, "rider")

    response = client.post(
        "/api/riders/999999/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Rider not found"


def test_rider_successfully_updates_location(monkeypatch):
    redis_calls = []

    def fake_redis_update(rider_id, latitude, longitude):
        redis_calls.append((rider_id, latitude, longitude))

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        fake_redis_update
    )

    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Rider location updated successfully"
    assert response.json()["rider_id"] == 15
    assert response.json()["latitude"] == 17.3855
    assert response.json()["longitude"] == 78.487

    assert len(redis_calls) == 1
    assert redis_calls[0][0] == 15


def test_redis_failure_returns_503(monkeypatch):
    def fake_redis_failure(*args, **kwargs):
        raise Exception("Redis unavailable")

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        fake_redis_failure
    )

    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.386,
            "longitude": 78.488
        }
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Rider location saved in database but Redis update failed"
    )

def test_nonexistent_rider_location_returns_404():
    token = create_token(999999, "rider")

    response = client.post(
        "/api/riders/999999/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Rider not found"


def test_rider_successfully_updates_location(monkeypatch):
    redis_calls = []

    def fake_redis_update(rider_id, latitude, longitude):
        redis_calls.append((rider_id, latitude, longitude))

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        fake_redis_update
    )

    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.3855,
            "longitude": 78.487
        }
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Rider location updated successfully"
    assert response.json()["rider_id"] == 15
    assert len(redis_calls) == 1


def test_redis_failure_returns_503(monkeypatch):
    def fake_redis_failure(*args, **kwargs):
        raise Exception("Redis unavailable")

    monkeypatch.setattr(
        "app.main.save_rider_location_to_redis",
        fake_redis_failure
    )

    token = create_token(15, "rider")

    response = client.post(
        "/api/riders/15/location",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "latitude": 17.386,
            "longitude": 78.488
        }
    )

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Rider location saved in database but Redis update failed"
    )
