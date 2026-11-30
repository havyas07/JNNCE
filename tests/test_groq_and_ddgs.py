from unittest.mock import MagicMock, patch
import pytest

from app.agents.lead_collection import LeadCollectionAgent
from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import AutonomousDiscoveryRequest
from app.services.llm import LLMService, SearchQueryList
from app.services.search.ddgs_provider import DDGSSearchProvider
from app.services.search.service import SearchService
from app.tools.crawler import WebsiteCrawler


def test_groq_provider_initialization():
    """Verify LLMService initializes with Groq as primary provider and default models."""
    service = LLMService(
        api_key="gsk-test-key",
        model="openai/gpt-oss-120b",
        fallback_model="openai/gpt-oss-20b",
    )
    assert service.groq_api_key == "gsk-test-key"
    assert service.model == "openai/gpt-oss-120b"
    assert service.fallback_model == "openai/gpt-oss-20b"
    assert service.provider_name == "groq"
    assert service.is_available is True


def test_groq_missing_api_key_handling():
    """Verify LLMService gracefully defaults to heuristic mode when API keys are absent."""
    service = LLMService(api_key="")
    assert service.provider_name == "none"
    assert service.is_available is False

    req = AutonomousDiscoveryRequest(
        organization_type="Clinical Research Centers",
        location="Boston, MA",
    )
    queries = service.generate_search_queries(req)
    assert len(queries) >= 1
    assert "Boston, MA" in queries[0]


def test_groq_structured_query_generation_mocked():
    """Verify structured output parsing for search query generation."""
    service = LLMService(api_key="gsk-test-key")

    mock_result = SearchQueryList(
        queries=[
            "top oncology hospitals Boston MA official website",
            "pathology clinical trial labs Boston directory",
        ]
    )

    with patch.object(service, "_invoke_structured_chain", return_value=mock_result):
        req = AutonomousDiscoveryRequest(
            organization_type="Hospitals",
            location="Boston",
        )
        queries = service.generate_search_queries(req)
        assert len(queries) == 2
        assert "Boston" in queries[0]


def test_groq_structured_lead_extraction_mocked():
    """Verify structured output parsing for lead record extraction."""
    service = LLMService(api_key="gsk-test-key")

    mock_lead = LeadRecord(
        organization_name="Cambridge Molecular Labs",
        organization_type="Diagnostic & Pathology Laboratory",
        website="https://www.cambridgemol.com",
        business_email="contact@cambridgemol.com",
        business_phone="+1 617-555-0199",
        services=["Molecular Diagnostics", "Oncology Assays"],
        pharmaceutical_relevance="High",
        relevance_summary="Clinical diagnostics for pharma trials.",
    )

    with patch.object(service, "_invoke_structured_chain", return_value=mock_lead):
        lead = service.extract_lead_from_content(
            website_url="https://www.cambridgemol.com",
            content="Sample website content about clinical trials. Comprehensive diagnostic laboratory services.",
            source_urls=["https://www.cambridgemol.com"],
        )
        assert lead.organization_name == "Cambridge Molecular Labs"
        assert lead.business_email == "contact@cambridgemol.com"
        assert lead.data_completeness_score > 0.5


def test_groq_429_fallback_to_secondary_model():
    """Verify that when primary model hits 429, fallback model is automatically invoked and sticky fallback is activated."""
    service = LLMService(api_key="gsk-test-key")

    expected_obj = SearchQueryList(queries=["fallback query 1", "fallback query 2"])

    class MockPrompt:
        def __or__(self, llm):
            return llm

    class MockParser:
        pass

    class FailLLM:
        def __or__(self, parser):
            class FailChain:
                def invoke(self, inputs):
                    raise Exception("Error code: 429 - Rate limit reached on primary")
            return FailChain()

    class SuccessLLM:
        def __or__(self, parser):
            class SuccessChain:
                def invoke(self, inputs):
                    return expected_obj
            return SuccessChain()

    service._primary_llm = FailLLM()
    service._fallback_llm = SuccessLLM()

    result = service._invoke_structured_chain(MockPrompt(), {}, MockParser())
    assert result == expected_obj
    assert service.is_quota_exhausted is False
    # Sticky fallback verification: primary is now updated to the fallback model and _fallback_llm is cleared
    assert service.model == "openai/gpt-oss-20b"
    assert service._fallback_llm is None


def test_relevant_content_extraction_reduces_size():
    """Verify that _extract_relevant_content_sections limits size to ~4000 chars and keeps priority sections."""
    service = LLMService(api_key="gsk-test-key")

    large_content = (
        "About Us: We are a global clinical diagnostics and research laboratory specializing in oncology trials.\n\n"
        + "General fluff: " + ("irrelevant website filler text " * 300) + "\n\n"
        + "Services: Molecular diagnostics, NGS sequencing, biomarker validation.\n\n"
        + "Contact: 100 Main St, Boston MA. Email: info@diagnostics.org, Phone: 617-555-0100."
    )

    extracted = service._extract_relevant_content_sections(large_content, max_chars=4000)
    assert len(extracted) <= 4000
    assert "About Us" in extracted
    assert "Services" in extracted
    assert "Contact" in extracted


def test_exploration_stops_when_quota_exhausted():
    """Verify that _node_explore_and_extract breaks loop when is_quota_exhausted is True."""
    mock_llm_service = MagicMock(spec=LLMService)
    mock_llm_service.is_quota_exhausted = True

    mock_crawler = MagicMock(spec=WebsiteCrawler)

    agent = LeadCollectionAgent(
        llm_service=mock_llm_service,
        search_service=MagicMock(spec=SearchService),
        crawler=mock_crawler,
    )

    state = {
        "mode": "autonomous",
        "discovery_request": None,
        "url_request": None,
        "generated_queries": [],
        "executed_queries": [],
        "discovered_sources": [],
        "candidate_domains": ["https://site1.com", "https://site2.com", "https://site3.com"],
        "crawled_domains": [],
        "leads": [],
        "errors": [],
        "notes": [],
        "search_iteration": 0,
        "max_search_iterations": 3,
        "target_lead_count": 5,
        "total_pages_crawled": 0,
        "start_time": 0.0,
    }

    result = agent._node_explore_and_extract(state)
    # Because quota is exhausted, crawler should not crawl candidate websites
    assert mock_crawler.crawl_site.call_count == 0
    assert len(result["crawled_domains"]) == 0


def test_truthful_api_success_flag():
    """Verify that agent reports success=False when quota is exhausted and no leads were collected."""
    mock_llm_service = MagicMock(spec=LLMService)
    mock_llm_service.is_quota_exhausted = True
    mock_llm_service.last_error = "Groq quota / rate limit exhausted (HTTP 429)"

    agent = LeadCollectionAgent(
        llm_service=mock_llm_service,
        search_service=MagicMock(spec=SearchService),
        crawler=MagicMock(spec=WebsiteCrawler),
    )

    with patch.object(agent.workflow, "invoke", return_value={
        "discovered_sources": [],
        "crawled_domains": [],
        "total_pages_crawled": 0,
        "leads": [],
        "executed_queries": [],
        "notes": ["Execution concluded early because AI provider rate limit was reached."],
        "errors": ["Groq quota / rate limit exhausted (HTTP 429)"],
    }):
        req = AutonomousDiscoveryRequest()
        resp = agent.run_autonomous_discovery(req)
        assert resp.success is False
        assert len(resp.errors) >= 1
        assert "quota" in resp.errors[0].lower()


def test_groq_429_quota_exhaustion_circuit_breaker():
    """Verify that when both primary and fallback models hit 429, quota exhausted flag is set."""
    service = LLMService(api_key="gsk-test-key")

    class MockPrompt:
        def __or__(self, llm):
            return llm

    class MockParser:
        pass

    class FailLLM:
        def __or__(self, parser):
            class FailChain:
                def invoke(self, inputs):
                    raise Exception("Error code: 429 - Rate limit reached")
            return FailChain()

    service._primary_llm = FailLLM()
    service._fallback_llm = FailLLM()

    result = service._invoke_structured_chain(MockPrompt(), {}, MockParser())
    assert result is None
    assert service.is_quota_exhausted is True
    assert "429" in service.last_error


def test_workflow_halts_when_ai_quota_exhausted():
    """Verify LangGraph agent stops further search iterations when quota circuit breaker trips."""
    mock_llm_service = MagicMock(spec=LLMService)
    mock_llm_service.is_quota_exhausted = True
    mock_llm_service.last_error = "Groq quota exhausted (HTTP 429)"

    agent = LeadCollectionAgent(
        llm_service=mock_llm_service,
        search_service=MagicMock(spec=SearchService),
        crawler=MagicMock(spec=WebsiteCrawler),
    )

    state = {
        "mode": "autonomous",
        "discovery_request": None,
        "url_request": None,
        "generated_queries": [],
        "executed_queries": ["query 1"],
        "discovered_sources": [],
        "candidate_domains": [],
        "crawled_domains": [],
        "leads": [],
        "errors": [],
        "notes": [],
        "search_iteration": 1,
        "max_search_iterations": 3,
        "target_lead_count": 5,
        "total_pages_crawled": 0,
        "start_time": 0.0,
    }

    # Route sufficiency should route to finalize instead of refine_search
    next_step = agent._route_sufficiency(state)
    assert next_step == "finalize"

    # Finalize should record the quota error in errors and notes
    final_output = agent._node_finalize(state)
    assert any("quota" in err.lower() for err in final_output["errors"])


def test_ddgs_search_success_parsing():
    """Verify DDGSSearchProvider parses titles, URLs, and snippets from DDGS responses."""
    mock_ddgs_items = [
        {
            "title": "Biocon Limited",
            "href": "https://www.biocon.com/",
            "body": "Global biopharmaceutical company based in Bengaluru.",
        },
        {
            "title": "Strides Pharma Science",
            "href": "https://www.strides.com/",
            "body": "Global pharmaceutical manufacturer in Bengaluru.",
        },
    ]

    mock_client = MagicMock()
    mock_client.text.return_value = mock_ddgs_items
    provider = DDGSSearchProvider(client=mock_client)

    results = provider.search("Biocon pharmaceutical Bengaluru", max_results=5)
    assert len(results) == 2
    assert results[0].title == "Biocon Limited"
    assert results[0].url == "https://www.biocon.com/"
    assert "biopharmaceutical" in results[0].snippet


def test_ddgs_empty_results_handling():
    """Verify DDGS search provider handles empty result sets gracefully without exceptions."""
    from ddgs.exceptions import DDGSException

    mock_client = MagicMock()
    mock_client.text.return_value = []
    provider = DDGSSearchProvider(client=mock_client)

    # Test clean empty list
    results = provider.search("asdfqwerzxcvnonexistentquery", max_results=5)
    assert results == []

    # Test DDGSException("No results found.")
    mock_client2 = MagicMock()
    mock_client2.text.side_effect = DDGSException("No results found.")
    provider2 = DDGSSearchProvider(client=mock_client2)
    results2 = provider2.search("noresultsquery", max_results=5)
    assert results2 == []


def test_ddgs_rate_limit_and_timeout_handling():
    """Verify DDGS provider captures rate-limit and timeout diagnostics without crashing."""
    from ddgs.exceptions import RatelimitException, TimeoutException

    # Rate limit test
    mock_client1 = MagicMock()
    mock_client1.text.side_effect = RatelimitException("Rate limit 429")
    provider = DDGSSearchProvider(client=mock_client1)
    res = provider.search("rate limited query")
    assert res == []
    assert "rate limit" in provider.last_error.lower()

    # Timeout test
    mock_client2 = MagicMock()
    mock_client2.text.side_effect = TimeoutException("Connection timed out")
    provider2 = DDGSSearchProvider(client=mock_client2)
    res2 = provider2.search("timeout query")
    assert res2 == []
    assert "timed out" in provider2.last_diagnostic.lower()


def test_ddgs_invalid_url_filtering():
    """Verify that DDGS results containing non-HTTP or internal URLs are discarded."""
    mock_items = [
        {"title": "Valid Source", "href": "https://www.validpharma.com", "body": "Legitimate site"},
        {"title": "Localhost Attack", "href": "http://localhost:8000/admin", "body": "Attacker internal target"},
        {"title": "File Scheme", "href": "file:///etc/passwd", "body": "Malicious file target"},
        {"title": "Malformed URL", "href": "not-a-valid-url", "body": "Garbage"},
    ]

    mock_client = MagicMock()
    mock_client.text.return_value = mock_items
    provider = DDGSSearchProvider(client=mock_client)

    results = provider.search("pharma query", max_results=5)
    assert len(results) == 1
    assert results[0].url == "https://www.validpharma.com"
