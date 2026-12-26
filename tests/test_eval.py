
from fastapi.testclient import TestClient
from jose import jwt

from app.main import app
from app.eval import JWT_SECRET, JWT_ALGORITHM

client = TestClient(app)


def test_eval_endpoint_disabled(monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "false")

    response = client.post(
        "/api/eval/actors",
        json={
            "riders": 1,
            "restaurants": 1,
            "customers": 1,
            "near": {"lat": 17.385, "lng": 78.4867}
        }
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Evaluation endpoints are disabled"


def test_eval_creates_actors_and_tokens(monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "true")

    response = client.post(
        "/api/eval/actors",
        json={
            "riders": 1,
            "restaurants": 1,
            "customers": 1,
            "near": {"lat": 17.385, "lng": 78.4867},
            "rider_capacity": 3
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert len(data["riders"]) == 1
    assert len(data["restaurants"]) == 1
    assert len(data["customers"]) == 1
    assert data["riders"][0]["capacity"] == 3

    for role in ["rider", "restaurant", "customer"]:
        actor = data[f"{role}s"][0]
        claims = jwt.decode(
            actor["token"],
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM]
        )

        assert claims["role"] == role
        assert claims["sub"] == str(actor["id"])


def test_eval_accepts_zero_actors(monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "true")

    response = client.post(
        "/api/eval/actors",
        json={
            "riders": 0,
            "restaurants": 0,
            "customers": 0,
            "near": {"lat": 17.385, "lng": 78.4867}
        }
    )

    assert response.status_code == 200
    assert response.json() == {
        "riders": [],
        "restaurants": [],
        "customers": []
    }


def test_eval_rejects_invalid_actor_count(monkeypatch):
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "true")

    response = client.post(
        "/api/eval/actors",
        json={
            "riders": 101,
            "restaurants": 1,
            "customers": 1,
            "near": {"lat": 17.385, "lng": 78.4867}
        }
    )

    assert response.status_code == 422
