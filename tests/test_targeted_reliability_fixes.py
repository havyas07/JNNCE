"""Targeted unit tests for final reliability fixes across PharmaLead AI:
1. Classification validation (preventing hospital vs CRO mismatch)
2. Network intelligence (rejecting WHO, generic text, irrelevant snippets)
3. Confidence calibration (reducing confidence for weak/indirect evidence)
4. Conservative fallback scoring (no automatic high priority without verified proof)
5. Strict score and priority badge consistency
"""

import pytest
from app.models.classification import EntityType, LeadClassification
from app.models.lead import DiscoverySource, LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.services.llm import LLMService
from app.services.search.service import SearchService
from app.tools.network_discovery import NetworkRelationshipDiscovery


@pytest.fixture
def hospital_cro_mismatch_lead():
    """A hospital with clinical trial services that could be erroneously misclassified as a CRO."""
    return LeadRecord(
        organization_name="Apollo Multi-Specialty Hospital Bangalore",
        organization_type="Hospital",
        description="A 500-bed tertiary care multi-specialty hospital conducting Phase II/III clinical trials alongside emergency surgery and inpatient care.",
        website="https://www.apollohospitals.example.com",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=["Inpatient Care", "Emergency Trauma", "Cardiology", "Clinical Trial Execution"],
        departments=["Cardiology", "Emergency Medicine", "Clinical Research Unit"],
    )


def test_classification_validation_prevents_hospital_cro_mismatch(hospital_cro_mismatch_lead):
    """
    Failure Case 1: An LLM returns RESEARCH_INSTITUTION_CRO for a clear hospital entity.
    Validation must correct this to HOSPITAL.
    """
    llm = LLMService(api_key="")
    # Simulated erroneous LLM classification
    erroneous_classification = LeadClassification(
        entity_type=EntityType.RESEARCH_INSTITUTION_CRO,
        entity_subtype="Clinical Research Site",
        confidence=0.88,
        reason="Conducts Phase II/III clinical trials.",
        evidence=["Clinical Trial Execution"],
    )

    validated = llm._validate_and_sanitize_classification(hospital_cro_mismatch_lead, erroneous_classification)
    assert validated.entity_type == EntityType.HOSPITAL
    assert "Hospital" in validated.entity_subtype or "Multi-Specialty" in validated.entity_subtype
    assert "Apollo Multi-Specialty Hospital Bangalore" in validated.evidence


def test_network_intelligence_rejects_who_and_unrelated_text():
    """
    Failure Case 2: Scraped text contains WHO collaboration center or generic webpage footer terms.
    Network discovery must reject WHO or generic fragments from being marked as verified external partnerships.
    """
    lead = LeadRecord(
        organization_name="Care Hospital",
        organization_type="Hospital",
        website="https://www.carehospital.org",
    )
    sources = [
        DiscoverySource(
            query="test",
            title="World Health Organization Collaborating Centre",
            url="https://who.int/collaborating-centre",
            snippet="General healthcare guidelines published by World Health Organization in collaboration with global health initiatives.",
        ),
        DiscoverySource(
            query="test",
            title="Terms of Use and Privacy Policy",
            url="https://carehospital.org/terms",
            snippet="All rights reserved. Terms of use and privacy policy for Care Hospital department services.",
        )
    ]

    discovery = NetworkRelationshipDiscovery(search_service=None, llm_service=LLMService(api_key=""))
    connections = discovery._extract_with_heuristics(lead, sources)
    clean_connections = discovery._deduplicate_connections(connections, lead)

    # Must NOT contain WHO or privacy policy/terms as partners
    partner_names = [c.entity_name.lower() for c in clean_connections]
    assert not any("who" in p or "world health" in p or "privacy" in p for p in partner_names)
    assert not any(c.verified for c in clean_connections)


def test_confidence_calibration_penalizes_weak_and_indirect_evidence():
    """
    Failure Case 3: A sparse lead with no direct email/phone, minimal description,
    and zero verified relationships must NOT receive unjustified 85-95% confidence.
    """
    llm = LLMService(api_key="")
    sparse_lead = LeadRecord(
        organization_name="Sunrise Outpatient Desk",
        organization_type="Clinic",
        description="Local clinic desk.",  # Short / sparse
        website="https://sunrisedesk.example.com",
        services=[],
        departments=[],
        business_email=None,
        business_phone=None,
        public_contact_person=None,
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Outpatient Desk",
            confidence=0.50,
            reason="Sparse details",
            evidence=["Sunrise Outpatient Desk"],
        ),
    )

    conf, basis = llm.calibrate_confidence(sparse_lead, verified_connections_count=0, unverified_connections_count=1)
    # Must be reduced, definitely below 0.65
    assert conf <= 0.60
    assert "no direct contact channels" in basis
    assert "minimal capability details" in basis
    assert "zero verified external relationships" in basis


def test_fallback_scoring_conservative_and_no_unverified_boost():
    """
    Failure Case 4: When LLM quota is exhausted, fallback scoring must be conservative.
    A hospital with departments alone must not reach High priority (>= 75) without verified external proof.
    Unverified relationships must not inflate the score.
    """
    llm = LLMService(api_key="")
    hospital = LeadRecord(
        organization_name="General District Hospital",
        organization_type="Hospital",
        description="Large public hospital with numerous multi-specialty clinical departments and outpatient clinics.",
        website="https://districthospital.gov.in",
        business_email="admin@districthospital.gov.in",
        business_phone="+91-80-22223333",
        services=["General Surgery", "Internal Medicine", "Pediatrics", "Emergency Care"],
        departments=["Surgery", "Medicine", "Pediatrics", "Cardiology"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Public Hospital",
            confidence=0.90,
            reason="Hospital profile",
            evidence=["General District Hospital"],
        ),
    )

    unverified_conn = NetworkConnection(
        entity_name="Possible Regional Alliance",
        relationship_type=NetworkRelationshipType.HOSPITAL_NETWORK,
        verified=False,
        evidence="Directory mention",
        evidence_url="https://directory.com",
    )

    potential_zero = llm._heuristic_lead_scorer(hospital, external_connections=[])
    potential_unverified = llm._heuristic_lead_scorer(hospital, external_connections=[unverified_conn])

    # Unverified relationship must not boost network score or overall score
    assert potential_unverified.network_potential_score == potential_zero.network_potential_score
    assert potential_unverified.overall_score == potential_zero.overall_score

    # Without verified external partnerships, conservative score must be strictly Medium (not High)
    assert potential_zero.overall_score < 75
    assert potential_zero.priority == PriorityLevel.MEDIUM


def test_consistency_priority_badge_score_and_explanation():
    """
    Failure Case 5: Ensure strict agreement among priority level, numerical score, and explanation.
    High priority requires overall_score >= 75.
    Medium priority requires 45 <= overall_score < 75.
    Low priority requires overall_score < 45.
    """
    llm = LLMService(api_key="")
    small_clinic = LeadRecord(
        organization_name="Corner Medical Store",
        organization_type="Pharmacy",
        description="Small retail dispensing chemist shop.",
        website=None,
        business_email=None,
        business_phone=None,
        services=["Dispensing"],
        departments=[],
        classification=LeadClassification(
            entity_type=EntityType.PHARMACY,
            entity_subtype="Retail Pharmacy",
            confidence=0.80,
            reason="Chemist store",
            evidence=["Corner Medical Store"],
        ),
    )

    potential = llm._heuristic_lead_scorer(small_clinic)
    if potential.overall_score < 45:
        assert potential.priority == PriorityLevel.LOW
    elif potential.overall_score < 75:
        assert potential.priority == PriorityLevel.MEDIUM
    else:
        assert potential.priority == PriorityLevel.HIGH

    # Breakdown must match exactly
    assert f"Overall Score {potential.overall_score}/100" in potential.score_breakdown


def test_zero_verified_partnerships_enforces_max_75_confidence():
    """
    Failure Case 6: Even for an established organization with website, email, phone, and leadership,
    if verified external relationships == 0, confidence score MUST NOT exceed 75% in any scoring path.
    """
    llm = LLMService(api_key="")
    lead = LeadRecord(
        organization_name="Manipal Tertiary Hospital",
        organization_type="Hospital",
        description="Comprehensive 600-bed multi-specialty quaternary care hospital offering clinical diagnostics, surgical oncology, cardiology, and inpatient care.",
        website="https://www.manipaltertiary.example.com",
        business_email="contact@manipaltertiary.example.com",
        business_phone="+91-80-44556677",
        public_contact_person="Dr. Rajesh Kumar",
        designation="Medical Director",
        services=["Oncology", "Cardiology", "Inpatient Care", "Trauma", "Nephrology"],
        departments=["Cardiology", "Surgical Oncology", "General Medicine"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Care Hospital",
            confidence=0.95,
            reason="Large hospital system",
            evidence=["Manipal Tertiary Hospital"],
        ),
    )

    # 1. Fallback scoring path
    pot_fallback = llm._heuristic_lead_scorer(lead, external_connections=[])
    assert pot_fallback.confidence_score <= 0.75

    # 2. Merged connections path with zero verified (only unverified)
    unverified = NetworkConnection(
        entity_name="Random Directory Reference",
        relationship_type=NetworkRelationshipType.HOSPITAL_NETWORK,
        verified=False,
        evidence="Casual online directory mention",
        evidence_url="https://directory.com",
    )
    pot_merged = llm._merge_discovered_connections(pot_fallback, [unverified], lead)
    assert pot_merged.confidence_score <= 0.75
    # Unverified connection must NOT boost network score
    assert pot_merged.network_potential_score <= 35


def test_who_collaboration_fragment_never_marked_verified():
    """
    Failure Case 7: Realistic UI screenshot example where a WHO page is found during search.
    Must never be extracted as a verified partner for the hospital.
    """
    lead = LeadRecord(
        organization_name="Bangalore Baptist Hospital",
        organization_type="Hospital",
        website="https://bbh.org.in",
    )
    sources = [
        DiscoverySource(
            query="Bangalore Baptist Hospital partnership",
            title="World Health Organization - Collaborating Centres",
            url="https://apps.who.int/whocc/default.aspx",
            snippet="The World Health Organization collaborating centre designation process and international public health guidelines in partnership with regional departments.",
        )
    ]
    discovery = NetworkRelationshipDiscovery(search_service=None, llm_service=LLMService(api_key=""))
    conns = discovery._extract_with_heuristics(lead, sources)
    clean = discovery._deduplicate_connections(conns, lead)

    # WHO must not appear as a verified partner
    assert not any(c.verified for c in clean)
    assert not any("who" in c.entity_name.lower() or "world health" in c.entity_name.lower() for c in clean)


def test_multispecialty_hospital_with_clinical_trials_classified_as_hospital():
    """
    Failure Case 8: Realistic UI screenshot example where Bangalore Baptist Hospital
    has clinical trials & research departments. It must be classified as Hospital, not Research Institution/CRO.
    """
    lead = LeadRecord(
        organization_name="Bangalore Baptist Hospital",
        organization_type="Hospital",
        description="A 340-bed multi-specialty tertiary care hospital with active clinical trials, research center, and outpatient departments.",
        website="https://bbh.org.in",
        services=["Clinical Trials", "Outpatient Care", "Emergency", "Inpatient Surgery"],
        departments=["Clinical Research", "General Medicine", "Pediatrics", "Cardiology"],
    )
    llm = LLMService(api_key="")

    # Even if LLM chain hallucinated CRO due to 'clinical trials' and 'research'
    erroneous = LeadClassification(
        entity_type=EntityType.RESEARCH_INSTITUTION_CRO,
        entity_subtype="Clinical Research Center",
        confidence=0.85,
        reason="Has active clinical trials and clinical research department.",
        evidence=["Clinical Research"],
    )
    validated = llm._validate_and_sanitize_classification(lead, erroneous)
    assert validated.entity_type == EntityType.HOSPITAL
    assert "Hospital" in validated.entity_subtype

    # Also test heuristic classification path
    heuristic_class = llm._heuristic_lead_classifier(lead)
    assert heuristic_class.entity_type == EntityType.HOSPITAL

