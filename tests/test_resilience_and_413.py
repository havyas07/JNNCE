"""Tests for DDGS search timeout resilience, LLM 413 context reduction, and graceful discovery."""

from unittest.mock import MagicMock
from ddgs.exceptions import TimeoutException
from fastapi.testclient import TestClient

from app.agents.lead_collection.agent import LeadCollectionAgent
from app.main import app
from app.models.requests import AutonomousDiscoveryRequest
from app.services.llm import LLMService
from app.services.search.ddgs_provider import DDGSSearchProvider
from app.services.search.service import SearchService
from app.tools.crawler import CrawlResult


def test_ddgs_single_query_timeout_does_not_exhaust_provider():
    """1. One DDGS query times out on first backend, fallback backend succeeds."""
    mock_client = MagicMock()
    mock_client.text.side_effect = [
        TimeoutException("mojeek timed out"),
        [{"title": "Apollo Hospital", "href": "https://apollohospitals.com", "body": "Oncology care"}],
    ]
    provider = DDGSSearchProvider(timeout=5.0, client=mock_client)
    sources = provider.search("oncology hospital bengaluru", max_results=3)

    assert len(sources) == 1
    assert sources[0].url == "https://apollohospitals.com"
    assert provider.is_search_exhausted is False


def test_ddgs_all_backends_timeout_once_allows_next_query():
    """2. One query times out across all backends, but next query still runs and succeeds."""
    mock_client = MagicMock()
    mock_client.text.side_effect = [
        TimeoutException("timeout 1"),
        TimeoutException("timeout 2"),
        TimeoutException("timeout 3"),
        [{"title": "Manipal Hospital", "href": "https://manipalhospitals.com", "body": "Tertiary care"}],
    ]
    provider = DDGSSearchProvider(timeout=5.0, client=mock_client)

    res1 = provider.search("failing query")
    assert res1 == []
    assert provider.is_search_exhausted is False

    res2 = provider.search("working query")
    assert len(res2) == 1
    assert res2[0].url == "https://manipalhospitals.com"
    assert provider._consecutive_timeouts == 0


def test_all_searches_fail_returns_failed_status_without_crash():
    """3. All searches fail -> graceful failed status, no crash, no fake leads."""
    mock_client = MagicMock()
    mock_client.text.side_effect = TimeoutException("network timeout")
    provider = DDGSSearchProvider(timeout=2.0, client=mock_client)
    search_service = SearchService(provider=provider)
    llm_service = LLMService(api_key="")  # heuristic mode

    agent = LeadCollectionAgent(llm_service=llm_service, search_service=search_service)
    resp = agent.run_autonomous_discovery(
        AutonomousDiscoveryRequest(
            organization_type="Hospitals",
            location="Bengaluru",
            desired_number_of_leads=2,
        )
    )
    assert resp.success is False
    assert resp.status == "failed"
    assert resp.leads == []
    assert len(resp.errors) >= 1


def test_llm_context_budget_reduction():
    """4 & 5. Oversized website/search context is reduced to stay within safe budget."""
    llm = LLMService(api_key="")
    huge_text = "Oncology clinical trials and hospital services. " * 500  # ~23,000 chars
    reduced = llm._reduce_inputs_context({"user_prompt": huge_text}, max_chars=4500)
    assert len(reduced["user_prompt"]) <= 4500
    assert "context truncated for size" in reduced["user_prompt"]


def test_llm_413_reduces_context_and_retries_once():
    """6. An oversized LLM input (413) is reduced before retrying once."""
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda

    llm = LLMService(api_key="")
    calls = []

    def fake_primary(inp):
        calls.append(inp)
        if len(calls) == 1:
            raise Exception("Error code: 413 - Request too large")
        return '{"queries": ["oncology hospital bengaluru"]}'

    llm._primary_llm = RunnableLambda(fake_primary)
    llm.model = "openai/gpt-oss-120b"

    prompt = ChatPromptTemplate.from_messages([("human", "{user_prompt}")])
    res = llm._invoke_structured_chain(prompt, {"user_prompt": "A" * 5000}, StrOutputParser())

    assert res is not None
    assert len(calls) == 2
    assert llm.is_quota_exhausted is False


def test_llm_primary_fails_invokes_fallback():
    """7. Primary LLM fails with 429/413 and fallback model is invoked."""
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda

    llm = LLMService(api_key="")
    fb_calls = []

    def fake_primary(inp):
        raise Exception("Error code: 429 - rate_limit_exceeded")

    def fake_fallback(inp):
        fb_calls.append(inp)
        return '{"ok": true}'

    llm._primary_llm = RunnableLambda(fake_primary)
    llm._fallback_llm = RunnableLambda(fake_fallback)
    llm.model = "openai/gpt-oss-120b"
    llm.fallback_model = "openai/gpt-oss-20b"

    prompt = ChatPromptTemplate.from_messages([("human", "{user_prompt}")])
    res = llm._invoke_structured_chain(prompt, {"user_prompt": "test"}, StrOutputParser())

    assert res == '{"ok": true}'
    assert len(fb_calls) == 1


def test_llm_both_models_fail_gracefully():
    """8. Both primary and fallback models fail without crashing."""
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda

    llm = LLMService(api_key="")

    def fake_fail(inp):
        raise Exception("Error code: 429 - rate_limit")

    llm._primary_llm = RunnableLambda(fake_fail)
    llm._fallback_llm = RunnableLambda(fake_fail)
    llm.model = "openai/gpt-oss-120b"
    llm.fallback_model = "openai/gpt-oss-20b"

    prompt = ChatPromptTemplate.from_messages([("human", "{user_prompt}")])
    res = llm._invoke_structured_chain(prompt, {"user_prompt": "test"}, StrOutputParser())

    assert res is None
    assert llm.is_quota_exhausted is True


def test_partial_lead_discovery_preserves_successful_leads():
    """9 & 10. Successful leads are preserved when another lead/domain fails."""
    mock_crawler = MagicMock()
    mock_crawler.crawl_site.side_effect = [
        CrawlResult(
            root_url="https://goodhospital.com",
            visited_urls=["https://goodhospital.com"],
            combined_content="Good Hospital offers oncology and clinical trials in Bengaluru.",
            total_pages_crawled=1,
        ),
        RuntimeError("Simulated crawl crash on bad domain"),
    ]

    mock_search = MagicMock(spec=SearchService)
    mock_search.provider = MagicMock(is_search_exhausted=False)
    mock_search.diagnostic_messages = []
    mock_search.diagnostic_errors = []
    from app.models.lead import DiscoverySource
    mock_search.search.return_value = [
        DiscoverySource(query="q", title="Good Hospital", url="https://goodhospital.com"),
        DiscoverySource(query="q", title="Bad Hospital", url="https://badhospital.com"),
    ]

    agent = LeadCollectionAgent(
        llm_service=LLMService(api_key=""),
        search_service=mock_search,
        crawler=mock_crawler,
    )
    resp = agent.run_autonomous_discovery(
        AutonomousDiscoveryRequest(
            organization_type="Hospitals",
            location="Bengaluru",
            desired_number_of_leads=2,
        )
    )

    assert len(resp.leads) == 1
    assert resp.leads[0].website == "https://goodhospital.com"
    assert any("badhospital.com" in e for e in resp.errors)


def test_api_ssrf_security_and_response_compatibility():
    """11 & 12. Existing SSRF security protections and API response structure remain intact."""
    client = TestClient(app)
    res = client.post(
        "/api/v1/leads/scrape-url",
        json={"url": "http://127.0.0.1:8000/admin", "max_pages": 1},
    )
    assert res.status_code == 400
    assert "security" in res.json()["detail"].lower()
