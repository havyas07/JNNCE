"""Comprehensive tests for Evidence-Based Network Intelligence in Agent 3."""

import pytest
from unittest.mock import MagicMock
from app.agents.lead_potential import LeadPotentialAgent
from app.models.classification import EntityType, LeadClassification
from app.models.lead import DiscoverySource, LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.services.llm import LLMService
from app.services.search.base import BaseSearchProvider
from app.services.search.service import SearchService
from app.tools.network_discovery import NetworkRelationshipDiscovery


class MockNetworkSearchProvider(BaseSearchProvider):
    """Provides canned search results simulating partner discoveries."""
    def __init__(self, canned_results=None):
        self.canned_results = canned_results or []
        self.last_query = ""

    def search(self, query: str, max_results: int = 5, context=None):
        self.last_query = query
        return self.canned_results


@pytest.fixture
def base_lead():
    return LeadRecord(
        organization_name="Apex Oncology Research Hospital",
        organization_type="Hospital",
        description="Tertiary cancer care and research institute.",
        website="https://www.apexoncology.org",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=["Clinical Trials", "Oncology", "Immunotherapy"],
        departments=["Medical Oncology", "Clinical Research"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Oncology Specialty Hospital",
            confidence=0.92,
            reason="Specialized cancer research institute",
            evidence=["Apex Oncology Research Hospital"],
        ),
    )


def test_network_queries_generation(base_lead):
    """Verifies targeted queries are constructed with lead name, context, and cross-leads."""
    other_lead = LeadRecord(
        organization_name="Novartis Healthcare India",
        organization_type="Pharmaceutical Company",
        website="https://www.novartis.in",
    )
    discovery = NetworkRelationshipDiscovery(search_service=SearchService(provider=MockNetworkSearchProvider()))
    queries = discovery.generate_network_queries(base_lead, other_leads=[other_lead])

    assert len(queries) <= 3
    assert any("partnership" in q.lower() or "collaboration" in q.lower() for q in queries)
    assert any("Novartis Healthcare India" in q for q in queries)


def test_verified_relationship_extraction(base_lead):
    """Verifies that authentic partnerships are extracted with verified=True and source URLs."""
    canned = [
        DiscoverySource(
            query="test",
            title="AstraZeneca announces clinical collaboration with Apex Oncology Research Hospital",
            url="https://www.astrazeneca.com/press-releases/apex-partnership.html",
            snippet="AstraZeneca signed agreement in partnership with Apex Oncology Research Hospital for Phase III oncology clinical trials.",
        )
    ]
    search_service = SearchService(provider=MockNetworkSearchProvider(canned))
    discovery = NetworkRelationshipDiscovery(search_service=search_service, llm_service=LLMService(api_key=""))
    connections = discovery.discover_relationships(base_lead, max_searches=1)

    assert len(connections) >= 1
    partner_conn = next((c for c in connections if "AstraZeneca" in c.entity_name), None)
    assert partner_conn is not None
    assert partner_conn.relationship_type in (NetworkRelationshipType.PHARMA_PARTNER, NetworkRelationshipType.RESEARCH_COLLABORATOR)
    assert partner_conn.verified is True
    assert partner_conn.evidence_url == "https://www.astrazeneca.com/press-releases/apex-partnership.html"
    assert "AstraZeneca" in partner_conn.evidence or "partnership" in partner_conn.evidence.lower()


def test_unverified_potential_relationship_handling(base_lead):
    """Verifies that casual or directory mentions are categorized as unverified potential relationships."""
    canned = [
        DiscoverySource(
            query="test",
            title="Local Healthcare Directory",
            url="https://www.healthcaredirectory.in/listings/apex",
            snippet="Apex Oncology Research Hospital is collaborating with City Diagnostics Center on local pathology referrals.",
        )
    ]
    search_service = SearchService(provider=MockNetworkSearchProvider(canned))
    discovery = NetworkRelationshipDiscovery(search_service=search_service, llm_service=LLMService(api_key=""))
    connections = discovery.discover_relationships(base_lead, max_searches=1)

    assert len(connections) >= 1
    conn = connections[0]
    # Without strong confirmation keywords, unverified relationship remains verified=False
    assert conn.verified is False
    assert "City Diagnostics" in conn.entity_name or "Diagnostics" in conn.entity_name


def test_no_relationship_found_returns_empty(base_lead):
    """Verifies that when searches find no connections, no false connections are fabricated."""
    canned = [
        DiscoverySource(
            query="test",
            title="Apex Oncology - General Visiting Hours",
            url="https://www.apexoncology.org/visiting-hours",
            snippet="Visiting hours are 10 AM to 6 PM daily for patient family members.",
        )
    ]
    search_service = SearchService(provider=MockNetworkSearchProvider(canned))
    discovery = NetworkRelationshipDiscovery(search_service=search_service, llm_service=LLMService(api_key=""))
    connections = discovery.discover_relationships(base_lead, max_searches=1)

    assert len(connections) == 0


def test_duplicate_relationship_removal(base_lead):
    """Verifies that identical or duplicate relationship entries are deduplicated."""
    conns = [
        NetworkConnection(
            entity_name="Pfizer Therapeutics",
            relationship_type=NetworkRelationshipType.PHARMA_PARTNER,
            verified=False,
            evidence="Pfizer mentioned in news",
            evidence_url="https://news1.com",
        ),
        NetworkConnection(
            entity_name="Pfizer Therapeutics",
            relationship_type=NetworkRelationshipType.PHARMA_PARTNER,
            verified=True,
            evidence="Official MoU signed with Pfizer Therapeutics",
            evidence_url="https://news2.com",
        ),
    ]
    discovery = NetworkRelationshipDiscovery(search_service=SearchService(provider=MockNetworkSearchProvider()))
    deduped = discovery._deduplicate_connections(conns, base_lead)

    assert len(deduped) == 1
    assert deduped[0].entity_name == "Pfizer Therapeutics"
    # Should upgrade to the verified entry
    assert deduped[0].verified is True


def test_invalid_and_internal_sources_rejected(base_lead):
    """Verifies that private IP, localhost, or malicious source URLs are filtered out."""
    canned = [
        DiscoverySource(
            query="test",
            title="Internal Leak",
            url="http://192.168.1.5/partner.html",  # Private SSRF IP
            snippet="Partnered with Secret Pharma Lab",
        ),
        DiscoverySource(
            query="test",
            title="Localhost Leak",
            url="http://127.0.0.1:8080/partner.html",  # Localhost SSRF IP
            snippet="Partnered with Test Corp",
        ),
    ]
    search_service = SearchService(provider=MockNetworkSearchProvider(canned))
    discovery = NetworkRelationshipDiscovery(search_service=search_service, llm_service=LLMService(api_key=""))
    connections = discovery.discover_relationships(base_lead, max_searches=1)

    assert len(connections) == 0


def test_verified_relationships_boost_network_potential_score(base_lead):
    """Verifies that verified relationships increase Network Potential score while preserving Direct Potential."""
    llm = LLMService(api_key="")

    # 1. Base scoring without external network connections
    base_potential = llm._heuristic_lead_scorer(base_lead, external_connections=[])
    initial_direct = base_potential.direct_potential_score
    initial_network = base_potential.network_potential_score

    # 2. Score with verified external connections
    verified_conn = NetworkConnection(
        entity_name="Roche Diagnostics Global",
        relationship_type=NetworkRelationshipType.PHARMA_PARTNER,
        verified=True,
        evidence="Global clinical trials agreement signed with Roche Diagnostics",
        evidence_url="https://www.roche.com/press",
    )
    boosted_potential = llm._heuristic_lead_scorer(base_lead, external_connections=[verified_conn])

    # Direct Potential must remain unchanged
    assert boosted_potential.direct_potential_score == initial_direct
    # Network Potential must increase
    assert boosted_potential.network_potential_score > initial_network
    # Overall score recalculated
    assert boosted_potential.overall_score >= base_potential.overall_score
    # Positive signals must record the verified relationship
    assert any("verified" in s.lower() for s in boosted_potential.positive_signals)


def test_unverified_relationships_do_not_increase_verified_network_score(base_lead):
    """Verifies that unverified connections do not inflate the network score."""
    llm = LLMService(api_key="")

    base_potential = llm._heuristic_lead_scorer(base_lead, external_connections=[])
    unverified_conn = NetworkConnection(
        entity_name="Possible Regional Clinic",
        relationship_type=NetworkRelationshipType.HOSPITAL_NETWORK,
        verified=False,
        evidence="Mentioned in shared directory",
        evidence_url="https://directory.com",
    )
    unverified_potential = llm._heuristic_lead_scorer(base_lead, external_connections=[unverified_conn])

    assert unverified_potential.network_potential_score == base_potential.network_potential_score
    assert unverified_potential.overall_score == base_potential.overall_score


def test_groq_quota_exhaustion_fallback(base_lead):
    """Verifies that when Groq quota is exhausted, discovery cleanly falls back to deterministic processing without failure."""
    llm = LLMService(api_key="mock_key")
    llm.is_quota_exhausted = True

    canned = [
        DiscoverySource(
            query="test",
            title="Bio-Rad partnerships",
            url="https://www.biorad.com/partners/apex",
            snippet="Apex Oncology Research Hospital partnered with Bio-Rad Laboratories for genomics.",
        )
    ]
    agent = LeadPotentialAgent(
        llm_service=llm,
        search_service=SearchService(provider=MockNetworkSearchProvider(canned)),
    )
    potential = agent.analyze_lead(base_lead)

    assert isinstance(potential, LeadPotential)
    assert potential.overall_score > 0
    # Search connection preserved via deterministic fallback
    assert len(potential.network_connections) >= 1
    assert "Bio-Rad" in potential.network_connections[0].entity_name
