from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import CollectionSummary, LeadCollectionResponse

client = TestClient(app)


def test_provider_status_endpoint():
    """Verify GET /api/v1/leads/status returns configuration and provider health."""
    response = client.get("/api/v1/leads/status")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "groq_configured" in data
    assert "groq_model" in data
    assert "gemini_configured" in data
    assert "search_provider" in data
    assert data["ssrf_protection_enabled"] is True
    assert "autonomous_discovery" in data["supported_modes"]


def test_api_ssrf_protection_on_scrape_url():
    """Verify that POST /api/v1/leads/scrape-url blocks private / local IP targets with 400 Bad Request."""
    payload = {
        "url": "http://127.0.0.1:8000/internal",
        "max_pages": 3,
    }
    response = client.post("/api/v1/leads/scrape-url", json=payload)
    assert response.status_code == 400
    assert "security policies" in response.json()["detail"]

    # Test cloud metadata IP
    payload2 = {
        "url": "http://169.254.169.254/latest/meta-data",
        "max_pages": 1,
    }
    response2 = client.post("/api/v1/leads/scrape-url", json=payload2)
    assert response2.status_code == 400


def test_api_discover_leads_endpoint():
    """Verify POST /api/v1/leads/discover executes workflow and returns LeadCollectionResponse."""
    mock_lead = LeadRecord(
        organization_name="Memorial Cancer Center",
        organization_type="Hospital",
        website="https://www.memorialcancer.org",
        business_email="trials@memorialcancer.org",
        services=["Oncology Clinical Trials"],
        pharmaceutical_relevance="High",
        relevance_summary="Conducts phase I-III oncology clinical trials.",
    )
    mock_response = LeadCollectionResponse(
        success=True,
        summary=CollectionSummary(
            mode="autonomous",
            total_sources_discovered=3,
            websites_explored=1,
            pages_crawled=2,
            leads_collected=1,
            search_queries_used=["cancer research hospitals Boston"],
            execution_time_seconds=1.2,
        ),
        leads=[mock_lead],
        sources=[
            DiscoverySource(
                query="cancer research hospitals Boston",
                title="Memorial Cancer Center",
                url="https://www.memorialcancer.org",
            )
        ],
    )

    with patch("app.agents.lead_collection.LeadCollectionAgent.run_autonomous_discovery", return_value=mock_response):
        payload = {
            "organization_type": "Hospitals",
            "location": "Boston, MA",
            "desired_number_of_leads": 1,
        }
        res = client.post("/api/v1/leads/discover", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert len(data["leads"]) == 1
        assert data["leads"][0]["organization_name"] == "Memorial Cancer Center"
        assert data["summary"]["mode"] == "autonomous"
