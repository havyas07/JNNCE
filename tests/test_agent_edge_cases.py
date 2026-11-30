from unittest.mock import MagicMock
import pytest

from app.agents.lead_collection import LeadCollectionAgent
from app.models.requests import AutonomousDiscoveryRequest, UrlScrapeRequest
from app.services.llm import LLMService
from app.services.search import MockSearchProvider, SearchService
from app.tools.crawler import WebsiteCrawler
from app.tools.data_validator import DataValidationTool
from app.tools.web_fetcher import FetchedPage


def test_agent_handles_empty_search_results():
    """Verify agent gracefully completes when search provider returns no results."""
    empty_search_service = SearchService(provider=MockSearchProvider(predefined_results=[]))
    agent = LeadCollectionAgent(
        llm_service=LLMService(api_key=""),
        search_service=empty_search_service,
        crawler=WebsiteCrawler(),
    )

    request = AutonomousDiscoveryRequest(
        organization_type="Rare Disease Biotechs",
        location="Antarctica",
        desired_number_of_leads=3,
    )

    response = agent.run_autonomous_discovery(request)
    # If live Groq key in env is rate-limited (429), success is False as expected by truthful status rules;
    # otherwise success is True. Either way, it must complete gracefully without crashing.
    assert response.summary.total_sources_discovered == 0
    assert response.summary.leads_collected == 0
    assert len(response.leads) == 0


def test_agent_handles_all_crawls_failing_or_blocked():
    """Verify agent records crawl errors and does not crash when all target sites block access."""
    mock_crawler = MagicMock(spec=WebsiteCrawler)
    mock_result = MagicMock()
    mock_result.visited_urls = []
    mock_result.combined_content = ""
    mock_result.total_pages_crawled = 0
    mock_result.errors = ["https://blocked-hospital.com: Target page returned anti-bot challenge or CAPTCHA."]
    mock_result.discovered_emails = []
    mock_result.discovered_phones = []
    mock_crawler.crawl_site.return_value = mock_result

    agent = LeadCollectionAgent(
        llm_service=LLMService(api_key=None),
        search_service=SearchService(provider=MockSearchProvider()),
        crawler=mock_crawler,
    )

    req = UrlScrapeRequest(url="https://blocked-hospital.com")
    response = agent.run_url_scraping(req)

    assert response.success is True
    assert len(response.leads) == 0
    assert len(response.errors) >= 1
    assert "anti-bot challenge" in response.errors[0]


def test_data_validator_handles_missing_fields():
    """Verify data validator calculates low completeness score when contact details are missing."""
    sparse_lead = LLMService(api_key=None)._heuristic_lead_extractor(
        website_url="https://unknown-clinic.org",
        content="Unknown clinic provides general consultations.",
        source_urls=["https://unknown-clinic.org"],
        hint_emails=[],
        hint_phones=[],
    )

    validated = DataValidationTool.validate_and_normalize(sparse_lead)
    assert validated.organization_name is not None
    assert validated.business_email is None
    assert validated.business_phone is None
    # Completeness should be penalized for missing email and phone
    assert validated.data_completeness_score < 0.8
    assert validated.completeness_breakdown["email"] is False
    assert validated.completeness_breakdown["phone"] is False
