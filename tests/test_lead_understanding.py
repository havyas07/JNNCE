from unittest.mock import MagicMock, patch
import pytest

from app.agents.lead_understanding import LeadUnderstandingAgent
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.services.llm import LLMService


def test_agent2_all_categories_heuristic_classification():
    """Verify Agent 2 accurately classifies all 12 supported entity categories."""
    agent = LeadUnderstandingAgent(llm_service=LLMService(api_key=""))

    test_cases = [
        (
            LeadRecord(
                organization_name="Manipal Hospitals",
                organization_type="Hospital",
                description="Tertiary multi-specialty healthcare and hospital center.",
                services=["Inpatient Care", "Surgeries", "Emergency"],
            ),
            EntityType.HOSPITAL,
        ),
        (
            LeadRecord(
                organization_name="Dr. Arvind Kumar Clinic",
                organization_type="Doctor",
                description="Consultant cardiologist and private physician.",
            ),
            EntityType.DOCTOR,
        ),
        (
            LeadRecord(
                organization_name="Aster Outpatient Clinic",
                organization_type="Clinic",
                description="Specialty polyclinic providing outpatient consultations.",
            ),
            EntityType.CLINIC,
        ),
        (
            LeadRecord(
                organization_name="Thyrocare Diagnostic Laboratory",
                organization_type="Laboratory",
                description="Clinical pathology testing and molecular diagnostics lab.",
            ),
            EntityType.DIAGNOSTIC_LABORATORY,
        ),
        (
            LeadRecord(
                organization_name="Apollo Pharmacy",
                organization_type="Retailer",
                description="Community retail pharmacy and drug store dispensing medicines.",
            ),
            EntityType.PHARMACY,
        ),
        (
            LeadRecord(
                organization_name="Medline Pharma Distributor",
                organization_type="Distributor",
                description="Pharmaceutical supply chain distribution and logistics partner.",
            ),
            EntityType.DISTRIBUTOR,
        ),
        (
            LeadRecord(
                organization_name="Bharat Bulk Drug Wholesaler",
                organization_type="Wholesaler",
                description="B2B wholesale medicine and bulk pharmaceutical stockist.",
            ),
            EntityType.WHOLESALER,
        ),
        (
            LeadRecord(
                organization_name="Sun Pharmaceutical Industries Ltd",
                organization_type="Pharma",
                description="Global pharmaceutical company developing generic drugs and APIs.",
            ),
            EntityType.PHARMACEUTICAL_COMPANY,
        ),
        (
            LeadRecord(
                organization_name="Syngene International Research Institute",
                organization_type="CRO",
                description="Contract research organization and drug discovery institute.",
            ),
            EntityType.RESEARCH_INSTITUTION_CRO,
        ),
        (
            LeadRecord(
                organization_name="Bangalore Medical College and Research Institute",
                organization_type="College",
                description="Premier government medical college and teaching hospital.",
            ),
            EntityType.MEDICAL_COLLEGE,
        ),
        (
            LeadRecord(
                organization_name="HealthTech Cloud Solutions",
                organization_type="Software",
                description="Enterprise billing and EHR software for hospitals.",
            ),
            EntityType.OTHER,
        ),
        (
            LeadRecord(
                organization_name="Generic Entity XYZ",
                organization_type="",
                description="",
            ),
            EntityType.UNKNOWN,
        ),
    ]

    for lead, expected_type in test_cases:
        enriched = agent.classify_and_enrich_lead(lead)
        assert enriched.classification is not None
        assert enriched.classification.entity_type == expected_type
        assert isinstance(enriched.classification.confidence, float)
        assert len(enriched.classification.reason) > 0


def test_agent2_ambiguous_and_unknown_handling():
    """Verify Agent 2 returns EntityType.UNKNOWN with low confidence when evidence is missing or ambiguous."""
    agent = LeadUnderstandingAgent(llm_service=LLMService(api_key=""))

    empty_lead = LeadRecord(
        organization_name="",
        organization_type="",
    )
    classification = agent.classify_lead(empty_lead)
    assert classification.entity_type == EntityType.UNKNOWN
    assert classification.confidence <= 0.1

    unclear_lead = LeadRecord(
        organization_name="Nexus Holdings",
        organization_type="Organization",
        description="A diversified enterprise.",
    )
    unclear_res = agent.classify_lead(unclear_lead)
    assert unclear_res.entity_type == EntityType.UNKNOWN
    assert unclear_res.confidence <= 0.5


def test_agent2_single_and_batch_classification():
    """Verify single and batch enrichment methods operate correctly on lead lists."""
    agent = LeadUnderstandingAgent(llm_service=LLMService(api_key=""))

    leads = [
        LeadRecord(
            organization_name="Fortis Hospital",
            organization_type="Hospital",
        ),
        LeadRecord(
            organization_name="Dr. Lal PathLabs",
            organization_type="Diagnostic Laboratory",
        ),
    ]

    enriched = agent.classify_and_enrich_leads(leads)
    assert len(enriched) == 2
    assert enriched[0].classification.entity_type == EntityType.HOSPITAL
    assert enriched[1].classification.entity_type == EntityType.DIAGNOSTIC_LABORATORY
    # Original data preserved
    assert enriched[0].organization_name == "Fortis Hospital"
    assert enriched[1].organization_name == "Dr. Lal PathLabs"


def test_agent2_structured_llm_invocation_mocked():
    """Verify Agent 2 invokes Groq structured chain and returns parsed LeadClassification."""
    mock_classification = LeadClassification(
        entity_type=EntityType.PHARMACEUTICAL_COMPANY,
        entity_subtype="Oncology Therapeutics Biotech",
        confidence=0.95,
        reason="Entity develops novel cancer therapies and monoclonal antibodies.",
        evidence=["Monoclonal antibodies", "Phase I oncology pipeline"],
    )

    service = LLMService(api_key="gsk-fake-key")
    with patch.object(service, "_invoke_structured_chain", return_value=mock_classification):
        agent = LeadUnderstandingAgent(llm_service=service)
        lead = LeadRecord(
            organization_name="Apex BioTherapeutics",
            organization_type="Biotech",
            services=["Monoclonal antibodies"],
        )
        result = agent.classify_lead(lead)
        assert result.entity_type == EntityType.PHARMACEUTICAL_COMPANY
        assert result.entity_subtype == "Oncology Therapeutics Biotech"
        assert result.confidence == 0.95
        assert len(result.evidence) == 2


def test_agent2_failure_handling_graceful():
    """Verify that if LLMService throws an unexpected error, agent returns a fallback unknown classification without crashing."""
    service = LLMService(api_key="gsk-fake-key")
    with patch.object(service, "classify_lead_entity", side_effect=Exception("Groq network timeout")):
        agent = LeadUnderstandingAgent(llm_service=service)
        lead = LeadRecord(organization_name="Test Entity", organization_type="Unknown")
        result = agent.classify_lead(lead)
        assert result.entity_type == EntityType.UNKNOWN
        assert result.confidence == 0.0
        assert "timeout" in result.reason.lower()
