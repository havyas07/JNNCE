"""Tests for Agent 3 Final Reliability Fix."""

import pytest
from unittest.mock import MagicMock
from app.agents.lead_potential import LeadPotentialAgent
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.services.llm import LLMService


@pytest.fixture
def mock_lead():
    return LeadRecord(
        organization_name="Metro Healthcare Network",
        organization_type="Hospital",
        description="Quaternary medical network with tertiary oncology care and clinical research.",
        website="https://www.metrohealthcare.org",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        public_contact_person="Dr. Rajesh Kumar",
        designation="Medical Director",
        business_email="contact@metrohealthcare.org",
        business_phone="+91-80-2222-3333",
        services=["Oncology", "Cardiology", "Clinical Trials"],
        departments=["Medical Oncology", "Clinical Research"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Healthcare Network",
            confidence=0.95,
            reason="Large multi-specialty network",
            evidence=["Metro Healthcare Network"],
        ),
    )


def test_primary_and_fallback_models_both_rate_limited(mock_lead):
    """
    Verifies that when primary hits 429 and fallback also hits 429,
    quota exhaustion circuit breaker activates immediately and clean fallback is returned.
    """
    from langchain_core.runnables import RunnableLambda

    def fail_fn(x):
        raise Exception("429 RateLimitError: TPM exceeded")

    llm = LLMService(api_key="mock_key")
    llm._primary_llm = RunnableLambda(fail_fn)
    llm._fallback_llm = RunnableLambda(fail_fn)

    # Run analysis
    potential = llm.analyze_lead_potential(mock_lead)

    assert isinstance(potential, LeadPotential)
    assert potential.analysis_source == "Fallback"
    assert llm.is_quota_exhausted is True
    assert llm._primary_llm is None
    assert "rate limit" in llm.last_error.lower()


def test_no_repeated_llm_calls_after_quota_exhaustion(mock_lead):
    """
    Verifies that once is_quota_exhausted is True, no further LLM calls are made
    and results are generated seamlessly via deterministic heuristics.
    """
    llm = LLMService(api_key="mock_key")
    llm.is_quota_exhausted = True

    mock_llm = MagicMock()
    llm._primary_llm = mock_llm

    potential = llm.analyze_lead_potential(mock_lead)

    # _primary_llm should never have been invoked because quota was exhausted
    assert mock_llm.__or__.call_count == 0
    assert potential.analysis_source == "Fallback"
    assert potential.overall_score > 0


def test_lead_preserved_on_llm_failure(mock_lead):
    """
    Verifies that even if the underlying LLM raises an unhandled exception,
    the lead record is preserved and enriched with fallback analysis.
    """
    agent = LeadPotentialAgent(llm_service=LLMService(api_key=""))
    enriched = agent.analyze_and_enrich_lead(mock_lead)

    assert enriched.potential is not None
    assert enriched.organization_name == "Metro Healthcare Network"
    assert enriched.potential.analysis_source == "Fallback"
    assert enriched.potential.overall_score >= 15


def test_low_evidence_leads_to_lower_confidence():
    """
    Verifies that sparse leads with no website, phone, email, or services receive low confidence.
    """
    sparse_lead = LeadRecord(
        organization_name="Sparse Clinic",
        organization_type="Clinic",
        website=None,
        business_email=None,
        business_phone=None,
        services=[],
        departments=[],
    )
    llm = LLMService(api_key="")
    calibrated_score, basis = llm.calibrate_confidence(
        lead=sparse_lead, verified_connections_count=0, unverified_connections_count=0
    )

    assert calibrated_score <= 0.35
    assert "missing official website" in basis
    assert "no direct contact channels" in basis


def test_strong_evidence_leads_to_high_confidence(mock_lead):
    """
    Verifies that leads with verified domains, direct leadership contact, multiple services,
    and verified partnerships receive high, calibrated confidence (<= 0.95).
    """
    llm = LLMService(api_key="")
    calibrated_score, basis = llm.calibrate_confidence(
        lead=mock_lead, verified_connections_count=2, unverified_connections_count=0
    )

    assert calibrated_score >= 0.80
    assert calibrated_score <= 0.95  # Capped realistically
    assert "verified official domain" in basis
    assert "independently verified external business relationships" in basis


def test_no_verified_relationships_no_artificial_network_boost(mock_lead):
    """
    Verifies that zero verified external partnerships does not award an artificial network boost.
    """
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(mock_lead, external_connections=[])

    assert potential.network_potential_score <= 40
    assert ("0 verified external" in potential.network_impact_assessment or
            "No verified external" in potential.network_impact_assessment)


def test_internal_branches_do_not_increase_external_network_score(mock_lead):
    """
    Verifies that internal clinics/branches do not increase external network score.
    """
    internal_conn = NetworkConnection(
        entity_name="Metro Healthcare Network Whitefield Clinic",
        relationship_type=NetworkRelationshipType.INTERNAL_BRANCH,
        verified=False,
        evidence="Internal clinic branch",
    )
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(mock_lead, external_connections=[internal_conn])

    assert potential.network_potential_score <= 40
    assert "internal branch/satellite location" in potential.network_impact_assessment


def test_formula_and_priority_badge_consistency(mock_lead):
    """
    Verifies that Overall Score equals 60% Direct + 40% Network and priority aligns with thresholds.
    """
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(mock_lead, external_connections=[])

    expected = int(round(0.6 * potential.direct_potential_score + 0.4 * potential.network_potential_score))
    expected = max(15, min(95, expected))

    assert potential.overall_score == expected
    if potential.overall_score >= 75:
        assert potential.priority == PriorityLevel.HIGH
    elif potential.overall_score >= 45:
        assert potential.priority == PriorityLevel.MEDIUM
    else:
        assert potential.priority == PriorityLevel.LOW
