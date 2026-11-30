"""Tests for Agent 4: Lead Assignment & Sales Representative Matching."""

import pytest
from app.agents.lead_assignment import (
    LeadAssignmentAgent,
    MatchingEngine,
    SalesRepresentativeRepository,
)
from app.models.assignment import LeadAssignment, RepAvailability, SalesRepresentative
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, PriorityLevel


@pytest.fixture
def clean_repo():
    """Provides a fresh repository with sample representatives."""
    repo = SalesRepresentativeRepository()
    repo.reset()
    return repo


@pytest.fixture
def bengaluru_hospital_lead():
    return LeadRecord(
        organization_name="Narayana Health City",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=["Oncology", "Cardiology", "Clinical Trials", "Organ Transplant"],
        departments=["Cardiac Sciences", "Cancer Institute", "Clinical Research"],
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Quaternary Care Hospital",
            confidence=0.95,
            reason="Large hospital system.",
            evidence=["Narayana Health City"],
        ),
        potential=LeadPotential(
            overall_score=85,
            priority=PriorityLevel.HIGH,
            direct_potential_score=88,
            network_potential_score=80,
            confidence_score=0.9,
            value_summary="High-priority hospital.",
            network_impact_assessment="Extensive multi-site clinical trial and oncology network access.",
            recommended_approach="Engage medical director for oncology formulary review.",
        ),
    )


@pytest.fixture
def mumbai_lab_lead():
    return LeadRecord(
        organization_name="Metropolis Healthcare Lab",
        organization_type="Diagnostic Laboratory",
        city="Mumbai",
        state="Maharashtra",
        country="India",
        services=["Pathology", "Molecular Diagnostics", "Genomics", "Biochemistry"],
        departments=["Clinical Pathology", "Molecular Biology"],
        classification=LeadClassification(
            entity_type=EntityType.DIAGNOSTIC_LABORATORY,
            entity_subtype="Diagnostic & Pathology Laboratory Chain",
            confidence=0.92,
            reason="Diagnostic laboratory chain.",
            evidence=["Metropolis Healthcare"],
        ),
    )


@pytest.fixture
def delhi_pharma_distributor_lead():
    return LeadRecord(
        organization_name="North India Drug Distributors",
        organization_type="Distributor",
        city="New Delhi",
        state="Delhi",
        country="India",
        services=["Wholesale Supply", "Pharma Distribution", "Cold Chain Logistics"],
        departments=["Supply Chain", "Warehouse Operations"],
        classification=LeadClassification(
            entity_type=EntityType.DISTRIBUTOR,
            entity_subtype="Pharmaceutical Wholesaler & Distributor",
            confidence=0.90,
            reason="Pharma distributor.",
            evidence=["North India Drug Distributors"],
        ),
    )


def test_strong_location_and_expertise_match(clean_repo, bengaluru_hospital_lead):
    """
    Test 1: Strong location (Bengaluru) and expertise (Hospital, Oncology, Clinical Trials)
    should strongly match Vikram Malhotra (REP-001).
    """
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(bengaluru_hospital_lead, update_workload=False)

    assert assignment.assigned is True
    assert assignment.representative_id == "REP-001"
    assert assignment.representative_name == "Vikram Malhotra"
    assert assignment.location_match_score == 100
    assert assignment.expertise_match_score >= 80
    assert assignment.match_score >= 80
    assert "Vikram Malhotra" in assignment.assignment_explanation


def test_mumbai_diagnostic_lab_match(clean_repo, mumbai_lab_lead):
    """
    Test 2: Mumbai diagnostic laboratory should match Priya Sengupta (REP-002)
    who covers Mumbai/Maharashtra with Pathology/Genomics/Diagnostic Laboratory expertise.
    """
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(mumbai_lab_lead, update_workload=False)

    assert assignment.assigned is True
    assert assignment.representative_id == "REP-002"
    assert assignment.representative_name == "Priya Sengupta"
    assert assignment.location_match_score == 100
    assert assignment.expertise_match_score >= 80


def test_location_mismatch(clean_repo):
    """
    Test 3: Location mismatch: A lead in an uncovered remote city (e.g., Leh, Ladakh)
    with Hospital expertise should still evaluate reps with 0 location score,
    or drop back to manual review if overall < 30.
    """
    remote_lead = LeadRecord(
        organization_name="Remote Mountain Health Center",
        organization_type="Clinic",
        city="Leh",
        state="Ladakh",
        country="India",
        services=["Basic First Aid"],
        departments=["Outpatient"],
    )
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(remote_lead, update_workload=False)

    # Since location score is 0 and clinic expertise match is weak, overall score is low
    assert assignment.location_match_score == 0


def test_expertise_mismatch(clean_repo):
    """
    Test 4: Expertise mismatch: A veterinary or dental facility that has 0 life-sciences
    pharma expertise match should score low on expertise.
    """
    dental_lead = LeadRecord(
        organization_name="Bengaluru Dental Care",
        organization_type="Dental Clinic",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=["Teeth Whitening", "Root Canal"],
        departments=["Dentistry"],
    )
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(dental_lead, update_workload=False)

    # Location matches Bengaluru (100%), but expertise is baseline
    assert assignment.location_match_score == 100
    assert assignment.expertise_match_score <= 10


def test_busy_representative_can_be_assigned_with_lower_availability_score():
    """
    Test 5: Busy representative receives lower availability score (40) vs Available (100),
    disfavoring them in weighted scoring.
    """
    busy_rep = SalesRepresentative(
        id="REP-BUSY",
        name="Busy Rep",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=10,
        current_workload=8,
        availability=RepAvailability.BUSY,
    )
    avail_rep = SalesRepresentative(
        id="REP-AVAIL",
        name="Available Rep",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=10,
        current_workload=2,
        availability=RepAvailability.AVAILABLE,
    )
    repo = SalesRepresentativeRepository(initial_reps=[busy_rep, avail_rep])
    agent = LeadAssignmentAgent(repository=repo)

    lead = LeadRecord(
        organization_name="Bangalore General Hospital",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
    )
    assignment = agent.assign_lead(lead, update_workload=False)
    # Available rep with more open capacity should win over busy rep
    assert assignment.representative_id == "REP-AVAIL"


def test_unavailable_representative_never_assigned():
    """
    Test 6: Unavailable representatives must never be assigned under any condition.
    """
    unavail_rep = SalesRepresentative(
        id="REP-OFF",
        name="On Leave Rep",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=20,
        current_workload=0,
        availability=RepAvailability.UNAVAILABLE,
    )
    repo = SalesRepresentativeRepository(initial_reps=[unavail_rep])
    agent = LeadAssignmentAgent(repository=repo)

    lead = LeadRecord(
        organization_name="Bangalore Quaternary Hospital",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
    )
    assignment = agent.assign_lead(lead, update_workload=False)
    assert assignment.assigned is False
    assert assignment.representative_name == "Unassigned — Manual Review"


def test_maximum_capacity_reached_never_assigned():
    """
    Test 7: Representatives at max capacity (current_workload >= max_capacity) must not be assigned.
    """
    maxed_rep = SalesRepresentative(
        id="REP-FULL",
        name="Maxed Out Rep",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=5,
        current_workload=5,
        availability=RepAvailability.AVAILABLE,
    )
    repo = SalesRepresentativeRepository(initial_reps=[maxed_rep])
    agent = LeadAssignmentAgent(repository=repo)

    lead = LeadRecord(
        organization_name="Bangalore City Hospital",
        organization_type="Hospital",
        city="Bengaluru",
        state="Karnataka",
    )
    assignment = agent.assign_lead(lead, update_workload=False)
    assert assignment.assigned is False
    assert assignment.representative_name == "Unassigned — Manual Review"


def test_no_eligible_representatives_returns_unassigned():
    """
    Test 8: If the repository is empty or has zero eligible reps, returns unassigned manual review.
    """
    repo = SalesRepresentativeRepository(initial_reps=[])
    agent = LeadAssignmentAgent(repository=repo)

    lead = LeadRecord(
        organization_name="Any Medical Center",
        organization_type="Hospital",
        city="Chennai",
    )
    assignment = agent.assign_lead(lead)
    assert assignment.assigned is False
    assert assignment.representative_name == "Unassigned — Manual Review"
    assert "No eligible sales representatives currently available" in assignment.assignment_explanation


def test_multiple_lead_workload_balancing():
    """
    Test 9: When assigning multiple leads to the same region, workload balancing
    prevents assigning every lead to a single representative once capacity fills.
    """
    rep_a = SalesRepresentative(
        id="REP-A",
        name="Rep Alpha",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=2,
        current_workload=0,
        availability=RepAvailability.AVAILABLE,
    )
    rep_b = SalesRepresentative(
        id="REP-B",
        name="Rep Beta",
        assigned_territories=["Bengaluru"],
        expertise=["Hospital"],
        max_capacity=5,
        current_workload=1,
        availability=RepAvailability.AVAILABLE,
    )
    repo = SalesRepresentativeRepository(initial_reps=[rep_a, rep_b])
    agent = LeadAssignmentAgent(repository=repo)

    leads = [
        LeadRecord(organization_name=f"Hospital {i}", organization_type="Hospital", city="Bengaluru")
        for i in range(4)
    ]

    assigned_leads = agent.assign_and_enrich_leads(leads, update_workload=True)

    assigned_names = [l.assignment.representative_name for l in assigned_leads]
    # Both reps should receive assignments rather than rep_a taking all 4 (since max_capacity=2)
    assert "Rep Alpha" in assigned_names
    assert "Rep Beta" in assigned_names


def test_matching_score_formula_weights(bengaluru_hospital_lead):
    """
    Test 10: Validates mathematical correctness of the 35% Location + 35% Expertise + 20% Workload + 10% Availability weights.
    """
    rep = SalesRepresentative(
        id="REP-MATH",
        name="Math Test Rep",
        assigned_territories=["Bengaluru"],  # 100%
        expertise=["Hospital", "Oncology", "Clinical Trials"],  # >=3 matches -> 100%
        max_capacity=10,
        current_workload=5,  # 5/10 available -> 50%
        availability=RepAvailability.AVAILABLE,  # 100%
    )
    # Expected: 0.35*100 + 0.35*100 + 0.20*50 + 0.10*100 = 35 + 35 + 10 + 10 = 90
    (
        overall,
        loc_s,
        exp_s,
        work_s,
        avail_s,
        _,
        _,
    ) = MatchingEngine.score_representative(bengaluru_hospital_lead, rep)

    assert loc_s == 100
    assert exp_s == 100
    assert work_s == 50
    assert avail_s == 100
    assert overall == 90


def test_integration_with_lead_collection_agent(bengaluru_hospital_lead):
    """
    Test 11: End-to-end integration: LeadRecord passed through Agent 4 receives
    attached .assignment and preserves Agent 2 classification and Agent 3 potential.
    """
    agent = LeadAssignmentAgent()
    enriched = agent.assign_and_enrich_lead(bengaluru_hospital_lead)

    assert enriched.assignment is not None
    assert isinstance(enriched.assignment, LeadAssignment)
    assert enriched.classification is not None
    assert enriched.potential is not None
    assert enriched.assignment.assigned is True


def test_isro_like_lead_unassigned_due_to_relevance_gate(clean_repo):
    """
    Test 12: ISRO-like lead (Location not specified -> 30%, Expertise -> 10%, Unknown classification)
    must NOT be assigned despite high availability/workload scores.
    """
    isro_lead = LeadRecord(
        organization_name="Indian Space Research Organisation",
        organization_type="Unknown",
        city=None,
        state=None,
        country="India",
        services=[],
        departments=[],
        classification=LeadClassification(
            entity_type=EntityType.UNKNOWN,
            entity_subtype="Unclassified",
            confidence=0.2,
            reason="Not a medical entity",
            evidence=[],
        ),
    )
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(isro_lead, update_workload=False)

    assert assignment.assigned is False
    assert assignment.representative_name == "Unassigned — Manual Review"
    assert "manual domain qualification required" in assignment.assignment_explanation.lower() or "unverified/unknown" in assignment.assignment_explanation.lower()


def test_unknown_classification_with_strong_location_unassigned(clean_repo):
    """
    Test 13: Lead with Unknown classification and weak expertise (<= 10) in a known location (Bengaluru)
    must NOT be automatically assigned based purely on location.
    """
    unknown_classified_lead = LeadRecord(
        organization_name="Global Biotech Analytics",
        organization_type="Unknown",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        services=[],
        departments=[],
        classification=LeadClassification(
            entity_type=EntityType.UNKNOWN,
            entity_subtype="Unclassified Entity",
            confidence=0.3,
            reason="Unverified operations",
            evidence=[],
        ),
    )
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(unknown_classified_lead, update_workload=False)

    assert assignment.assigned is False
    assert assignment.representative_name == "Unassigned — Manual Review"


def test_unknown_location_with_strong_expertise_can_be_assigned(clean_repo):
    """
    Test 14: Lead with unknown location but strong domain expertise (Genomics/Diagnostics >= 80%)
    clears the relevance gate (exp_s > 10) and reaches threshold (>= 40%), so it can be assigned.
    """
    genomics_lead = LeadRecord(
        organization_name="Apex Clinical Genomics Network",
        organization_type="Diagnostic Laboratory",
        city=None,
        state=None,
        country="India",
        services=["Genomics", "Molecular Diagnostics", "Pathology"],
        departments=["Genomics Research"],
        classification=LeadClassification(
            entity_type=EntityType.DIAGNOSTIC_LABORATORY,
            entity_subtype="Genomics Laboratory",
            confidence=0.90,
            reason="Diagnostic laboratory",
            evidence=["Apex Clinical Genomics"],
        ),
    )
    agent = LeadAssignmentAgent(repository=clean_repo)
    assignment = agent.assign_lead(genomics_lead, update_workload=False)

    assert assignment.assigned is True
    assert assignment.representative_name == "Priya Sengupta"
    assert assignment.location_match_score == 30
    assert assignment.expertise_match_score >= 80
    assert assignment.match_score >= 40
