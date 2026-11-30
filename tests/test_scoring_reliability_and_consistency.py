"""Tests for Agent 3 Scoring Reliability & Evidence Consistency."""

import pytest
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.services.llm import LLMService
from app.tools.network_discovery import NetworkRelationshipDiscovery


@pytest.fixture
def standalone_lead():
    """Lead with zero external partnerships and minimal details."""
    return LeadRecord(
        organization_name="Green Valley Outpatient Clinic",
        organization_type="Clinic",
        description="Local neighborhood clinic offering primary healthcare consultations.",
        website="https://www.greenvalleyclinic.org",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=["General Practice", "Routine Health Checkup"],
        departments=["General Outpatient"],
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Outpatient Clinic",
            confidence=0.85,
            reason="Primary clinic facility",
            evidence=["Green Valley Outpatient Clinic"],
        ),
    )


def test_zero_verified_external_relationships_consistency(standalone_lead):
    """
    Verifies that when zero verified relationships exist:
    - Network Impact text explicitly states no verified external relationships.
    - Network potential score is kept at baseline (<= 45).
    - Confidence score reflects absence of verified relationships.
    """
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=[])

    assert potential.network_potential_score <= 45
    assert "No verified external business relationships discovered" in potential.network_impact_assessment
    assert "0 verified" in potential.confidence_basis or "zero verified" in potential.confidence_basis
    assert potential.score_breakdown is not None
    assert f"Overall Score {potential.overall_score}/100" in potential.score_breakdown


def test_internal_branches_distinguished_from_external_relationships(standalone_lead):
    """
    Verifies that internal campuses/branches are not counted as verified external partnerships,
    and Network Impact text distinguishes them.
    """
    discovery = NetworkRelationshipDiscovery(search_service=None)
    branch_conn = NetworkConnection(
        entity_name="Green Valley Outpatient Clinic Indiranagar Branch",
        relationship_type=NetworkRelationshipType.HOSPITAL_NETWORK,
        verified=True,
        evidence="New branch opened in Indiranagar",
        evidence_url="https://www.greenvalleyclinic.org/branches",
    )

    deduped = discovery._deduplicate_connections([branch_conn], standalone_lead)
    assert len(deduped) == 1
    assert deduped[0].relationship_type == NetworkRelationshipType.INTERNAL_BRANCH
    assert deduped[0].verified is False

    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=deduped)

    # Internal branch must not increase verified network score
    assert potential.network_potential_score <= 45
    assert "internal branch/satellite location" in potential.network_impact_assessment
    assert "0 verified external" in potential.network_impact_assessment


def test_unverified_only_relationships_do_not_inflate_score(standalone_lead):
    """
    Verifies that unverified connections do not increase verified network potential.
    """
    llm = LLMService(api_key="")
    unverified_conn = NetworkConnection(
        entity_name="Regional Diagnostic Network",
        relationship_type=NetworkRelationshipType.HOSPITAL_NETWORK,
        verified=False,
        evidence="Directory listing co-mention",
        evidence_url="https://directory.com",
    )

    base_potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=[])
    unverified_potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=[unverified_conn])

    assert unverified_potential.network_potential_score == base_potential.network_potential_score
    assert unverified_potential.overall_score == base_potential.overall_score
    assert "No verified external business relationships discovered" in unverified_potential.network_impact_assessment


def test_verified_relationships_award_score_and_impact_text(standalone_lead):
    """
    Verifies verified relationships increase network score and update Network Impact text accurately.
    """
    llm = LLMService(api_key="")
    verified_partner = NetworkConnection(
        entity_name="Novartis Oncology",
        relationship_type=NetworkRelationshipType.PHARMA_PARTNER,
        verified=True,
        evidence="Official Phase II clinical research alliance",
        evidence_url="https://www.novartis.com/press",
    )

    potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=[verified_partner])

    assert potential.network_potential_score >= 50
    assert "Novartis Oncology" in potential.network_impact_assessment
    assert "1 verified external network relationship(s)" in potential.network_impact_assessment
    assert "1 verified external relationship" in potential.confidence_basis


def test_confidence_calibration_with_weak_incomplete_evidence():
    """
    Verifies confidence is calibrated downward when website, phone, email, and services are missing.
    """
    sparse_lead = LeadRecord(
        organization_name="Unknown Medical Facility",
        organization_type="Clinic",
        website=None,
        business_email=None,
        business_phone=None,
        services=[],
        departments=[],
    )
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(sparse_lead, external_connections=[])

    # Calibrated confidence should reflect sparse evidence
    assert potential.confidence_score <= 0.35
    assert "missing official website" in potential.confidence_basis
    assert "no direct contact channels" in potential.confidence_basis


def test_score_breakdown_matches_actual_formula(standalone_lead):
    """
    Verifies that score_breakdown exactly matches Overall = Direct*0.6 + Network*0.4.
    """
    llm = LLMService(api_key="")
    potential = llm._heuristic_lead_scorer(standalone_lead, external_connections=[])

    expected_overall = int(round(0.6 * potential.direct_potential_score + 0.4 * potential.network_potential_score))
    expected_overall = max(15, min(95, expected_overall))

    assert potential.overall_score == expected_overall
    expected_formula_str = (
        f"Overall Score {expected_overall}/100 = (Direct Potential {potential.direct_potential_score} × 60%) + "
        f"(Network Potential {potential.network_potential_score} × 40%)"
    )
    assert potential.score_breakdown == expected_formula_str
