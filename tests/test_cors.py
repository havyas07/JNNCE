"""Unit tests verifying CORS configuration and security behavior."""

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_cors_preflight_allowed_origin(client):
    """OPTIONS preflight from an allowed origin should succeed with CORS headers."""
    response = client.options(
        "/api/v1/leads/discover",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type,Authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "POST" in response.headers.get("access-control-allow-methods", "")
    assert "Content-Type" in response.headers.get("access-control-allow-headers", "")
    assert response.headers.get("access-control-allow-credentials") == "true"


def test_cors_preflight_vite_origin(client):
    """OPTIONS preflight from localhost:5173 should also succeed."""
    response = client.options(
        "/api/v1/leads/scrape-url",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cors_preflight_unapproved_origin_denied(client):
    """OPTIONS preflight from unapproved origin must not receive Access-Control-Allow-Origin."""
    response = client.options(
        "/api/v1/leads/discover",
        headers={
            "Origin": "https://unauthorized-attacker.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    # FastAPI CORSMiddleware returns 400 for preflights from origins not in allow_origins
    assert response.status_code == 400
    assert response.headers.get("access-control-allow-origin") is None


def test_cors_actual_request_allowed_origin(client):
    """Actual GET request from allowed origin returns Access-Control-Allow-Origin header."""
    response = client.get(
        "/api/v1/leads/status",
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"


def test_cors_actual_request_unapproved_origin(client):
    """Actual GET request from unapproved origin does NOT receive Access-Control-Allow-Origin header."""
    response = client.get(
        "/api/v1/leads/status",
        headers={"Origin": "https://unauthorized-attacker.com"},
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") is None
