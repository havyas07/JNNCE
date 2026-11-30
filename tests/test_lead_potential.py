"""Tests for AI Agent 3: Lead Potential & Network Intelligence."""

import pytest
from app.agents.lead_potential import LeadPotentialAgent
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.services.llm import LLMService


@pytest.fixture
def hospital_lead():
    return LeadRecord(
        organization_name="Manipal Health Enterprises Network",
        organization_type="Hospital",
        description="A premier multi-specialty quaternary care hospital network operating multiple clinical trial sites and advanced oncology centers.",
        website="https://www.manipalhospitals.com",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        public_contact_person="Dr. H. Sudarshan Ballal",
        designation="Chairman",
        business_email="info@manipalhospitals.com",
        business_phone="+91-80-2502-4444",
        services=["Clinical Trials", "Oncology", "Cardiology", "Organ Transplant", "Inpatient Care"],
        departments=["Medical Oncology", "Surgical Oncology", "Clinical Research", "Cardiology", "Nephrology"],
        products_or_technologies=["Linear Accelerator", "Robotic Surgery Da Vinci"],
        pharmaceutical_relevance="High",
        relevance_summary="Major tertiary research hospital chain conducting global phase II-IV clinical trials.",
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Care Hospital Network",
            confidence=0.95,
            reason="Large hospital system with multiple tertiary campuses.",
            evidence=["Manipal Health Enterprises Network"],
        ),
    )


@pytest.fixture
def small_clinic_lead():
    return LeadRecord(
        organization_name="Care First Poly Clinic",
        organization_type="Clinic",
        description="Local polyclinic providing outpatient consultations and general health checkups.",
        website="https://carefirstclinic.example.com",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        public_contact_person=None,
        designation=None,
        business_email=None,
        business_phone="+91-80-11223344",
        services=["General Consultation"],
        departments=["General Medicine"],
        products_or_technologies=[],
        pharmaceutical_relevance="Low",
        relevance_summary="Small outpatient facility with minimal pharma bulk purchasing.",
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Outpatient Polyclinic",
            confidence=0.80,
            reason="Local medical dispensary and outpatient clinic.",
            evidence=["Care First Poly Clinic"],
        ),
    )


def test_heuristic_lead_scorer_high_potential(hospital_lead):
    """Verifies that high-capacity hospital networks receive high priority scoring and network extraction."""
    llm = LLMService(api_key="mock_key")
    potential = llm._heuristic_lead_scorer(hospital_lead)

    assert isinstance(potential, LeadPotential)
    # Conservative fallback scoring without verified external relationships
    assert potential.overall_score >= 50
    assert potential.priority in (PriorityLevel.HIGH, PriorityLevel.MEDIUM)
    assert potential.direct_potential_score >= 60
    # In absence of verified external search connections, network potential is capped at baseline
    assert potential.network_potential_score <= 45
    assert potential.confidence_score >= 0.7

    # Should detect network signals ("network" in name/desc)
    assert len(potential.positive_signals) > 0
    assert any("network" in sig.lower() or "scale" in sig.lower() for sig in potential.positive_signals)

    # Check network connections (internal branch detected from 'Network' in org name)
    assert len(potential.network_connections) > 0
    conn = potential.network_connections[0]
    assert isinstance(conn, NetworkConnection)
    assert conn.relationship_type in (NetworkRelationshipType.HOSPITAL_NETWORK, NetworkRelationshipType.INTERNAL_BRANCH)


def test_heuristic_lead_scorer_clinic(small_clinic_lead):
    """Verifies that small clinics receive appropriate calibrated lower scores and risk signals."""
    llm = LLMService(api_key="mock_key")
    potential = llm._heuristic_lead_scorer(small_clinic_lead)

    assert isinstance(potential, LeadPotential)
    assert potential.priority in (PriorityLevel.MEDIUM, PriorityLevel.LOW)
    # Should identify missing email or contact person in risk signals or missing info
    assert len(potential.risk_signals) > 0 or len(potential.missing_information) > 0


def test_agent_analyze_lead_and_enrichment(hospital_lead):
    """Tests Agent 3 analyze_lead and analyze_and_enrich_leads methods."""
    agent = LeadPotentialAgent(llm_service=LLMService(api_key="mock_key"))
    
    # Single lead enrichment
    enriched = agent.analyze_and_enrich_lead(hospital_lead)
    assert enriched.potential is not None
    assert enriched.potential.overall_score > 0
    assert enriched.potential.value_summary != ""

    # Batch enrichment
    batch = agent.analyze_and_enrich_leads([hospital_lead])
    assert len(batch) == 1
    assert batch[0].potential is not None


def test_agent_error_resilience(hospital_lead):
    """Tests that Agent 3 falls back gracefully if LLMService encounters an unhandled exception."""
    class FailingLLMService(LLMService):
        def analyze_lead_potential(self, lead, context=None):
            raise RuntimeError("Forced simulation failure")

    agent = LeadPotentialAgent(llm_service=FailingLLMService())
    result = agent.analyze_lead(hospital_lead)

    assert isinstance(result, LeadPotential)
    assert result.priority == PriorityLevel.MEDIUM
    assert any("error" in r.lower() or "forced" in r.lower() for r in result.risk_signals)


def test_lead_record_schema_includes_potential(hospital_lead):
    """Verifies that LeadRecord schema and serialization handles potential correctly."""
    hospital_lead.potential = LeadPotential(
        overall_score=88,
        priority=PriorityLevel.HIGH,
        direct_potential_score=90,
        network_potential_score=85,
        confidence_score=0.92,
        positive_signals=["Extensive clinical trials footprint"],
        risk_signals=[],
        network_connections=[
            NetworkConnection(
                entity_name="Manipal Education and Medical Group",
                relationship_type=NetworkRelationshipType.PARENT_ORGANIZATION,
                verified=True,
                evidence="Parent entity of Manipal Hospitals",
                evidence_url="https://www.manipalhospitals.com",
            )
        ],
        value_summary="Tier-1 healthcare enterprise with multi-city reach.",
        identified_opportunities=["Centralized formulary listing"],
        network_impact_assessment="Ecosystem node providing statewide distribution.",
        missing_information=[],
        recommended_approach="Engage medical director for oncology trial inclusion.",
    )

    data = hospital_lead.model_dump()
    assert "potential" in data
    assert data["potential"]["overall_score"] == 88
    assert data["potential"]["priority"] == "High"
    assert len(data["potential"]["network_connections"]) == 1
    assert data["potential"]["network_connections"][0]["relationship_type"] == "Parent Organization"
