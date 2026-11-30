from unittest.mock import MagicMock
import pytest

from app.agents.lead_collection import LeadCollectionAgent
from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import AutonomousDiscoveryRequest, UrlScrapeRequest
from app.services.llm import LLMService
from app.services.search import MockSearchProvider, SearchService
from app.tools.crawler import CrawlResult, WebsiteCrawler


def test_agent_autonomous_discovery_workflow():
    """Verify autonomous discovery planning, searching, crawling, and structured lead extraction."""
    # 1. Mock search provider
    mock_sources = [
        DiscoverySource(
            query="test",
            title="Boston Molecular Pathology Center",
            url="https://www.bostonpathology.org",
            snippet="CAP accredited pathology lab specializing in genomics.",
        ),
        DiscoverySource(
            query="test",
            title="Cambridge Clinical Trial Institute",
            url="https://www.cambridgeclinical.org",
            snippet="Phase I-IV oncology clinical trials institute.",
        ),
    ]
    search_service = SearchService(provider=MockSearchProvider(predefined_results=mock_sources))

    # 2. Mock website crawler
    mock_crawler = MagicMock(spec=WebsiteCrawler)
    def crawl_side_effect(url, max_pages=5):
        return CrawlResult(
            root_url=url,
            visited_urls=[url, f"{url}/services", f"{url}/contact"],
            page_titles=["Home", "Services", "Contact"],
            combined_content=f"Welcome to {url}. We specialize in Clinical Trials and Molecular Diagnostics. Contact: contact@{url.split('//')[1]}",
            discovered_emails=[f"contact@{url.split('//')[1]}"],
            discovered_phones=["+1 617-555-0100"],
            total_pages_crawled=3,
        )
    mock_crawler.crawl_site.side_effect = crawl_side_effect

    # 3. Initialize Agent with mocked components
    llm_service = LLMService(api_key="")  # Empty key forces deterministic offline fallback heuristic
    agent = LeadCollectionAgent(
        llm_service=llm_service,
        search_service=search_service,
        crawler=mock_crawler,
    )

    request = AutonomousDiscoveryRequest(
        organization_type="Pathology Laboratories",
        location="Boston, MA",
        keywords=["molecular", "oncology"],
        desired_number_of_leads=2,
    )

    response = agent.run_autonomous_discovery(request)

    assert response.success is True
    assert response.summary.mode == "autonomous"
    assert len(response.leads) >= 1
    assert response.summary.websites_explored >= 1
    assert response.summary.pages_crawled >= 1
    assert len(response.summary.search_queries_used) >= 1

    first_lead: LeadRecord = response.leads[0]
    assert first_lead.organization_name
    assert first_lead.website
    assert first_lead.data_completeness_score > 0.0
    assert first_lead.pharmaceutical_relevance in ["High", "Medium", "Low"]


def test_agent_url_scraping_mode():
    """Verify targeted URL scraping mode explores relevant pages and builds lead record."""
    mock_crawler = MagicMock(spec=WebsiteCrawler)
    mock_crawler.crawl_site.return_value = CrawlResult(
        root_url="https://www.baystate-pharma.org",
        visited_urls=["https://www.baystate-pharma.org", "https://www.baystate-pharma.org/clinical-services"],
        page_titles=["Baystate Pharma Logistics", "Services"],
        combined_content="Baystate Pharma provides cold chain biologics storage and pharmaceutical distribution across New England. Email: leads@baystate-pharma.org",
        discovered_emails=["leads@baystate-pharma.org"],
        discovered_phones=["+1 413-555-0188"],
        total_pages_crawled=2,
    )

    agent = LeadCollectionAgent(
        llm_service=LLMService(api_key=""),
        search_service=SearchService(provider=MockSearchProvider()),
        crawler=mock_crawler,
    )

    req = UrlScrapeRequest(
        url="https://www.baystate-pharma.org",
        max_pages=3,
    )

    response = agent.run_url_scraping(req)

    assert response.success is True
    assert response.summary.mode == "url_scraping"
    assert len(response.leads) == 1
    lead = response.leads[0]
    assert "baystate" in lead.website.lower()
    assert lead.business_email == "leads@baystate-pharma.org"
    assert lead.data_completeness_score >= 0.5
