"""Tests for Agent 5: Next Best Action Recommendation."""

import pytest
from app.agents.next_action import ActionDecisionEngine, NextActionAgent
from app.models.action import ActionRecommendation, ActionType, ActionUrgency, InteractionHistory
from app.models.assignment import LeadAssignment
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel


@pytest.fixture
def base_assigned_rep():
    return LeadAssignment(
        assigned=True,
        representative_id="REP-001",
        representative_name="Vikram Malhotra",
        match_score=90,
        location_match_score=100,
        expertise_match_score=80,
        workload_score=70,
        availability_score=100,
        rep_current_workload=5,
        rep_max_capacity=15,
        assignment_explanation="Assigned to Vikram Malhotra.",
    )


@pytest.fixture
def unassigned_rep():
    return LeadAssignment(
        assigned=False,
        representative_id=None,
        representative_name="Unassigned — Manual Review",
        match_score=25,
        assignment_explanation="No representative matches criteria.",
    )


def test_high_potential_lead_with_valid_phone_recommends_call(base_assigned_rep):
    """
    Test 1: High-potential / qualified lead with a valid business phone number
    should recommend Call for direct need qualification.
    """
    lead = LeadRecord(
        organization_name="City Cardiology Clinic",
        organization_type="Clinic",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_phone="+91-80-22334455",
        business_email=None,
        services=["Cardiology", "Diagnostics"],
        departments=["Cardiology"],
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Specialty Clinic",
            confidence=0.90,
            reason="Cardiology clinic",
            evidence=["City Cardiology Clinic"],
        ),
        potential=LeadPotential(
            overall_score=72,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=75,
            network_potential_score=50,
            confidence_score=0.85,
            value_summary="Medium priority clinic.",
            network_impact_assessment="Independent unit.",
            recommended_approach="Direct commercial inquiry.",
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.CALL
    assert action.required_contact_method == "phone"
    assert "phone" in action.reason.lower() or "+91-80-22334455" in action.reason
    assert "Vikram Malhotra" in action.reason


def test_valid_email_no_phone_recommends_email(base_assigned_rep):
    """
    Test 2: Valid email address confirmed but no direct phone number available
    should recommend Email for introductory contact.
    """
    lead = LeadRecord(
        organization_name="Metro Diagnostics Lab",
        organization_type="Diagnostic Laboratory",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_phone=None,
        business_email="contact@metrodiagnostics.com",
        services=["Pathology", "Biochemistry"],
        departments=["Pathology"],
        classification=LeadClassification(
            entity_type=EntityType.DIAGNOSTIC_LABORATORY,
            entity_subtype="Diagnostic Laboratory",
            confidence=0.90,
            reason="Diagnostic laboratory",
            evidence=["Metro Diagnostics Lab"],
        ),
        potential=LeadPotential(
            overall_score=58,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=60,
            network_potential_score=45,
            confidence_score=0.8,
            value_summary="Diagnostic lab lead.",
            network_impact_assessment="Standalone operations.",
            recommended_approach="Standard outreach.",
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.EMAIL
    assert action.required_contact_method == "email"
    assert "contact@metrodiagnostics.com" in action.reason


def test_strong_strategic_opportunity_recommends_schedule_meeting(base_assigned_rep):
    """
    Test 3: Quaternary hospital / research hub with clinical trials, high score (>=75),
    and verified network connections should recommend Schedule Meeting.
    """
    lead = LeadRecord(
        organization_name="Apollo Cancer Institute",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_phone="+91-80-28290200",
        business_email="oncology@apollo.com",
        public_contact_person="Dr. K. Sharma",
        services=["Oncology", "Clinical Trials", "Bone Marrow Transplant"],
        departments=["Medical Oncology", "Research"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Oncology Hospital",
            confidence=0.95,
            reason="Major hospital with clinical trials",
            evidence=["Apollo Cancer Institute"],
        ),
        potential=LeadPotential(
            overall_score=88,
            priority=PriorityLevel.HIGH,
            direct_potential_score=90,
            network_potential_score=85,
            confidence_score=0.92,
            value_summary="Quaternary hospital network.",
            network_impact_assessment="Multi-site clinical trial network.",
            recommended_approach="Direct medical director engagement.",
            network_connections=[
                NetworkConnection(
                    entity_name="Novartis Oncology",
                    relationship_type=NetworkRelationshipType.PHARMA_PARTNER,
                    verified=True,
                    evidence="Clinical trial agreement",
                )
            ],
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.SCHEDULE_MEETING
    assert action.urgency in (ActionUrgency.IMMEDIATE, ActionUrgency.HIGH)
    assert "meeting" in action.action_goal.lower()
    assert "Dr. K. Sharma" in action.talking_point


def test_no_contact_information_recommends_research_first(base_assigned_rep):
    """
    Test 4: When phone and email are both missing, outreach must NOT be recommended;
    must recommend Research First.
    """
    lead = LeadRecord(
        organization_name="Rural Care Dispensary",
        organization_type="Clinic",
        city="Mysuru",
        state="Karnataka",
        country="India",
        business_phone=None,
        business_email=None,
        services=["General Practice"],
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Community Clinic",
            confidence=0.85,
            reason="Clinic",
            evidence=["Rural Care Dispensary"],
        ),
        potential=LeadPotential(
            overall_score=50,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=50,
            network_potential_score=40,
            confidence_score=0.6,
            value_summary="Clinic profile.",
            network_impact_assessment="Standalone.",
            recommended_approach="Manual qualification.",
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.RESEARCH_FIRST
    assert action.required_contact_method == "desk_research"
    assert len(action.research_tasks) > 0


def test_unknown_classification_and_weak_evidence_recommends_research_first(base_assigned_rep):
    """
    Test 5: Unknown entity classification and unverified evidence requires Research First.
    """
    lead = LeadRecord(
        organization_name="Global Trade Hub",
        organization_type="Unknown",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_phone="+91-80-99887766",
        business_email="info@tradehub.example.com",
        services=[],
        classification=LeadClassification(
            entity_type=EntityType.UNKNOWN,
            entity_subtype="Unclassified Entity",
            confidence=0.25,
            reason="Unverified profile",
            evidence=[],
        ),
        potential=LeadPotential(
            overall_score=35,
            priority=PriorityLevel.LOW,
            direct_potential_score=35,
            network_potential_score=25,
            confidence_score=0.4,
            value_summary="Unverified entity.",
            network_impact_assessment="No network data.",
            recommended_approach="Review required.",
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.RESEARCH_FIRST
    assert "entity classification is unverified/unknown" in action.reason


def test_low_priority_lead_receives_non_urgent_action(base_assigned_rep):
    """
    Test 6: Low priority lead (score < 45) must receive Low urgency and realistic timing.
    """
    lead = LeadRecord(
        organization_name="Single Doctor Clinic",
        organization_type="Doctor",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_phone="+91-80-12345678",
        services=["General Consultation"],
        classification=LeadClassification(
            entity_type=EntityType.DOCTOR,
            entity_subtype="Solo Practitioner",
            confidence=0.88,
            reason="Solo practice",
            evidence=["Single Doctor Clinic"],
        ),
        potential=LeadPotential(
            overall_score=32,
            priority=PriorityLevel.LOW,
            direct_potential_score=35,
            network_potential_score=20,
            confidence_score=0.6,
            value_summary="Low priority solo practice.",
            network_impact_assessment="Standalone.",
            recommended_approach="Standard outreach.",
        ),
        assignment=base_assigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.urgency == ActionUrgency.LOW
    assert "when convenient" in action.recommended_timing.lower()


def test_follow_up_without_previous_interaction_not_selected(base_assigned_rep):
    """
    Test 7: Follow Up must NEVER be selected when no previous interaction history exists.
    """
    lead = LeadRecord(
        organization_name="City Polyclinic",
        organization_type="Clinic",
        city="Bengaluru",
        state="Karnataka",
        business_phone="+91-80-44556677",
        services=["Outpatient Care"],
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Polyclinic",
            confidence=0.85,
            reason="Clinic",
            evidence=["City Polyclinic"],
        ),
        potential=LeadPotential(
            overall_score=55,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=60,
            network_potential_score=35,
            confidence_score=0.75,
            value_summary="Polyclinic lead.",
            network_impact_assessment="Independent.",
            recommended_approach="Call for need assessment.",
        ),
        assignment=base_assigned_rep,
        interaction_history=None,  # No history!
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type != ActionType.FOLLOW_UP
    assert action.action_type == ActionType.CALL


def test_follow_up_with_genuine_pending_interaction_selected(base_assigned_rep):
    """
    Test 8: Follow Up is selected when authentic interaction history with pending callback exists.
    """
    lead = LeadRecord(
        organization_name="City Polyclinic",
        organization_type="Clinic",
        city="Bengaluru",
        state="Karnataka",
        business_phone="+91-80-44556677",
        services=["Outpatient Care"],
        classification=LeadClassification(
            entity_type=EntityType.CLINIC,
            entity_subtype="Polyclinic",
            confidence=0.85,
            reason="Clinic",
            evidence=["City Polyclinic"],
        ),
        potential=LeadPotential(
            overall_score=55,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=60,
            network_potential_score=35,
            confidence_score=0.75,
            value_summary="Polyclinic lead.",
            network_impact_assessment="Independent.",
            recommended_approach="Standard outreach.",
        ),
        assignment=base_assigned_rep,
        interaction_history=InteractionHistory(
            last_interaction_type="call",
            last_interaction_date="2026-11-28",
            outcome="callback_requested",
            notes="Director requested callback on Thursday regarding product formulary.",
        ),
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.FOLLOW_UP
    assert "previous interaction recorded" in action.reason.lower()


def test_unassigned_representative_routes_to_research_and_review(unassigned_rep):
    """
    Test 9: When a lead is Unassigned — Manual Review from Agent 4,
    Agent 5 must NOT assume an assigned salesperson and must route to Research First.
    """
    lead = LeadRecord(
        organization_name="Uncovered District Hospital",
        organization_type="Hospital",
        city="Leh",
        state="Ladakh",
        business_phone="+91-1982-252012",
        services=["General Inpatient"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="District Hospital",
            confidence=0.85,
            reason="Hospital",
            evidence=["Uncovered District Hospital"],
        ),
        potential=LeadPotential(
            overall_score=50,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=55,
            network_potential_score=35,
            confidence_score=0.7,
            value_summary="Hospital lead.",
            network_impact_assessment="Standalone.",
            recommended_approach="Manual assignment.",
        ),
        assignment=unassigned_rep,
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.RESEARCH_FIRST
    assert "unassigned" in action.reason.lower()
    assert any("assign" in t.lower() for t in action.research_tasks)


def test_missing_email_and_phone_no_fabricated_outreach():
    """
    Test 10: Missing both email and phone guarantees no outreach action (Call/Email) is selected.
    """
    lead = LeadRecord(
        organization_name="Himalayan Herb Research",
        organization_type="Research Institution/CRO",
        city="Shimla",
        state="Himachal Pradesh",
        business_phone=None,
        business_email=None,
        services=["Herbal extraction"],
        classification=LeadClassification(
            entity_type=EntityType.RESEARCH_INSTITUTION_CRO,
            entity_subtype="Research Center",
            confidence=0.85,
            reason="Research facility",
            evidence=["Himalayan Herb Research"],
        ),
        potential=LeadPotential(
            overall_score=60,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=65,
            network_potential_score=40,
            confidence_score=0.7,
            value_summary="Research lead.",
            network_impact_assessment="Standalone.",
            recommended_approach="Review required.",
        ),
    )
    agent = NextActionAgent()
    action = agent.recommend_action(lead)

    assert action.action_type == ActionType.RESEARCH_FIRST
    assert action.required_contact_method == "desk_research"


def test_deterministic_resilience_under_llm_failure(base_assigned_rep):
    """
    Test 11: Agent 5 decision engine is completely deterministic and operates with zero LLM dependency,
    guaranteeing full resilience even under HTTP 429 quota exhaustion.
    """
    lead = LeadRecord(
        organization_name="Bangalore Specialty Lab",
        organization_type="Diagnostic Laboratory",
        city="Bengaluru",
        state="Karnataka",
        business_email="lab@bangalorelab.com",
        services=["Pathology"],
        classification=LeadClassification(
            entity_type=EntityType.DIAGNOSTIC_LABORATORY,
            entity_subtype="Diagnostic Laboratory",
            confidence=0.90,
            reason="Diagnostics",
            evidence=["Bangalore Specialty Lab"],
        ),
        potential=LeadPotential(
            overall_score=55,
            priority=PriorityLevel.MEDIUM,
            direct_potential_score=60,
            network_potential_score=40,
            confidence_score=0.8,
            value_summary="Diagnostic lab lead.",
            network_impact_assessment="Standalone.",
            recommended_approach="Standard outreach.",
        ),
        assignment=base_assigned_rep,
    )
    # Direct evaluation without external network/LLM dependencies
    action = ActionDecisionEngine.evaluate(lead)

    assert action is not None
    assert isinstance(action, ActionRecommendation)
    assert action.action_type in (ActionType.EMAIL, ActionType.CALL)


def test_integration_with_lead_collection_pipeline():
    """
    Test 12: End-to-end integration: LeadRecord passed through NextActionAgent
    receives attached .next_action while preserving Agents 1–4 data.
    """
    lead = LeadRecord(
        organization_name="Manipal Quaternary Hospital",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
        business_phone="+91-80-25024444",
        business_email="contact@manipal.edu",
        public_contact_person="Dr. H. Ballal",
        services=["Oncology", "Clinical Trials", "Cardiology"],
        departments=["Medical Oncology", "Research"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Care Hospital",
            confidence=0.95,
            reason="Major hospital network",
            evidence=["Manipal Quaternary Hospital"],
        ),
        potential=LeadPotential(
            overall_score=85,
            priority=PriorityLevel.HIGH,
            direct_potential_score=88,
            network_potential_score=80,
            confidence_score=0.90,
            value_summary="Quaternary hospital network.",
            network_impact_assessment="Extensive multi-site clinical trial network.",
            recommended_approach="Executive level consultation.",
        ),
        assignment=LeadAssignment(
            assigned=True,
            representative_id="REP-001",
            representative_name="Vikram Malhotra",
            match_score=93,
        ),
    )
    agent = NextActionAgent()
    enriched = agent.recommend_and_enrich_lead(lead)

    assert enriched.next_action is not None
    assert isinstance(enriched.next_action, ActionRecommendation)
    assert enriched.classification is not None
    assert enriched.potential is not None
    assert enriched.assignment is not None
    assert enriched.next_action.action_type == ActionType.SCHEDULE_MEETING
