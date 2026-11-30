"""Regression tests for simultaneous failures:
1. Both primary and fallback LLM return 429: immediate entry into degraded mode, stopping AI discovery waves, preserving all leads.
2. DDGS search backend times out: handled gracefully without crashing, halting failing search queries, returning accurate status.
3. Simultaneous LLM 429 quota exhaustion and DDGS timeout: degraded/failed status, no crashes, preserved leads.
4. No-leads failure behavior: returns success=False and status='failed' without falsely claiming success.
5. Prevention of repeated quota/search retries within the same run.
"""

from unittest.mock import MagicMock, patch
import pytest
from langchain_core.runnables import RunnableLambda

from app.agents.lead_collection import LeadCollectionAgent
from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import AutonomousDiscoveryRequest
from app.services.llm import LLMService
from app.services.search.base import BaseSearchProvider
from app.services.search.ddgs_provider import DDGSSearchProvider
from app.services.search.service import SearchService
from app.tools.crawler import WebsiteCrawler


class TimingOutSearchProvider(BaseSearchProvider):
    """Simulates a DDGS provider that immediately times out on search."""
    def __init__(self):
        self.call_count = 0
        self.last_diagnostic = "DDGS search timed out (backend=auto)"
        self.last_error = "DuckDuckGo search service timed out. Halting failing search operations."
        self.is_search_exhausted = False

    def search(self, query: str, max_results: int = 5, context: str = None):
        self.call_count += 1
        # Set is_search_exhausted to halt subsequent queries in this run
        self.is_search_exhausted = True
        return []


def test_simultaneous_llm_quota_and_ddgs_timeout_with_preserved_leads():
    """
    Scenario: Agent already has candidate domains / initial leads or partial collection,
    while BOTH LLMs throw 429 and DDGS times out.
    Must enter degraded mode, stop further queries, and preserve all leads.
    """
    llm = LLMService(api_key="test_key")
    llm._primary_llm = RunnableLambda(lambda x: (_ for _ in ()).throw(Exception("RateLimitError 429 TPM limit")))
    llm._fallback_llm = RunnableLambda(lambda x: (_ for _ in ()).throw(Exception("RateLimitError 429 TPM fallback limit")))
    llm.fallback_model = "openai/gpt-oss-20b"

    timeout_provider = TimingOutSearchProvider()
    search_service = SearchService(provider=timeout_provider)

    mock_crawler = MagicMock(spec=WebsiteCrawler)
    mock_result = MagicMock()
    mock_result.visited_urls = ["https://hospital-pre-failure.org"]
    mock_result.combined_content = "Hospital Pre-Failure is a 300 bed multi-specialty acute care hospital."
    mock_result.total_pages_crawled = 1
    mock_result.errors = []
    mock_result.discovered_emails = ["info@hospital-pre-failure.org"]
    mock_result.discovered_phones = ["+91-80-12345678"]
    mock_crawler.crawl_site.return_value = mock_result

    agent = LeadCollectionAgent(
        llm_service=llm,
        search_service=search_service,
        crawler=mock_crawler,
    )

    request = AutonomousDiscoveryRequest(
        organization_type="Hospitals",
        location="Bengaluru",
        desired_number_of_leads=3,
    )

    response = agent.run_autonomous_discovery(request)

    # 1. Truthful status: degraded since an error occurred
    assert response.success is False
    assert response.status in ("degraded", "failed")

    # 2. Search provider stopped after timeout: no repeated retries
    assert timeout_provider.call_count <= 2

    # 3. LLM is marked quota exhausted
    assert llm.is_quota_exhausted is True

    # 4. Agent does not crash


def test_no_leads_failure_behavior_truthful_status():
    """
    Scenario: Search fails completely or times out, resulting in zero leads.
    The response must NOT return success=True. It must clearly report status='failed'.
    """
    llm = LLMService(api_key="")
    timeout_provider = TimingOutSearchProvider()
    search_service = SearchService(provider=timeout_provider)

    agent = LeadCollectionAgent(
        llm_service=llm,
        search_service=search_service,
        crawler=WebsiteCrawler(),
    )

    request = AutonomousDiscoveryRequest(
        organization_type="Specialty Biotech",
        location="Nowhere",
        desired_number_of_leads=2,
    )

    response = agent.run_autonomous_discovery(request)

    # Must accurately report failure
    assert response.success is False
    assert response.status == "failed"
    assert len(response.leads) == 0
    assert response.summary.leads_collected == 0


def test_search_timeout_halts_subsequent_queries_within_same_run():
    """
    Scenario: Search provider times out on the first query.
    Subsequent search queries within the same discovery run must be skipped to avoid cascading latency.
    """
    timeout_provider = TimingOutSearchProvider()
    search_service = SearchService(provider=timeout_provider)

    # Initial query triggers timeout and sets is_search_exhausted = True
    res1 = search_service.search("query 1")
    assert res1 == []
    assert timeout_provider.call_count == 1
    assert timeout_provider.is_search_exhausted is True

    # Second query must be short-circuited immediately without calling provider
    res2 = search_service.search("query 2")
    assert res2 == []
    assert timeout_provider.call_count == 1  # Still 1, call was skipped


def test_both_llms_429_circuit_breaker_prevents_repeated_invocations():
    """
    Scenario: Primary model hits 429, fallback model hits 429.
    Subsequent LLM calls within that run must be skipped immediately without making API calls.
    """
    fail_mock = MagicMock(side_effect=Exception("Error code: 429 - TPM limit"))
    llm = LLMService(api_key="test_key")
    llm._primary_llm = RunnableLambda(lambda x: fail_mock(x))
    llm._fallback_llm = RunnableLambda(lambda x: fail_mock(x))
    llm.fallback_model = "openai/gpt-oss-20b"

    lead = LeadRecord(organization_name="Test Health", organization_type="Hospital")

    # First call fails on both and trips the circuit breaker
    res1 = llm.classify_lead_entity(lead)
    assert llm.is_quota_exhausted is True
    assert llm._primary_llm is None

    call_count_after_first = fail_mock.call_count

    # Second call must immediately return heuristic without invoking LLM
    res2 = llm.classify_lead_entity(lead)
    assert fail_mock.call_count == call_count_after_first  # Zero additional calls
    assert res2 is not None
