import pytest
from app.models.lead import LeadRecord, DiscoverySource
from app.models.classification import LeadClassification, EntityType
from app.models.potential import LeadPotential, PriorityLevel
from app.models.assignment import LeadAssignment
from app.models.action import ActionRecommendation, ActionType, ActionUrgency
from app.models.prediction import OpportunityPrediction, ConversionCategory, LossRiskLevel
from app.agents.opportunity_prediction.prediction_engine import OpportunityPredictionEngine
from app.agents.opportunity_prediction.agent import OpportunityPredictionAgent
from app.agents.lead_collection.agent import LeadCollectionAgent


@pytest.fixture
def high_opportunity_lead():
    return LeadRecord(
        organization_name="Apex Oncology Research Center",
        organization_type="Hospital",
        website="https://www.apexoncology.com",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_email="partnerships@apexoncology.com",
        business_phone="+91-80-2345-6789",
        pharmaceutical_relevance="High",
        data_completeness_score=0.9,
        classification=LeadClassification(
            entity_type=EntityType.HOSPITAL,
            entity_subtype="Tertiary Cancer Center",
            confidence=0.92,
            reason="Dedicated cancer research hospital.",
            evidence=["Full clinical trial ward", "Oncology residency program"]
        ),
        potential=LeadPotential(
            overall_score=85,
            priority=PriorityLevel.HIGH,
            direct_potential_score=88,
            network_potential_score=82,
            confidence_score=0.88,
            value_summary="Tier-1 Oncology research institution with active clinical trials.",
            network_impact_assessment="Key anchor hospital for regional cancer care.",
            recommended_approach="High-touch strategic partnership.",
            opportunity_signals=["Active oncology clinical trials", "Major regional network"],
            risk_signals=[],
        ),
        assignment=LeadAssignment(
            assigned=True,
            representative_id="REP-001",
            representative_name="Dr. Rajesh Sharma",
            match_score=88,
            location_match_score=100,
            expertise_match_score=85,
            workload_score=80,
            assignment_explanation="Optimal Bengaluru oncology specialist."
        ),
        next_action=ActionRecommendation(
            action_type=ActionType.CALL,
            urgency=ActionUrgency.HIGH,
            recommended_timing="Within 24 hours",
            required_contact_method="Phone",
            confidence=0.9,
            reason="High priority oncology hospital with immediate clinical interest.",
            action_goal="Introduce oncology precision diagnostic portfolio.",
            talking_point="Discuss molecular profiling assay turn-around times."
        )
    )


@pytest.fixture
def uncontactable_high_potential_lead():
    """Lead has strong organization potential, but missing contact channels."""
    return LeadRecord(
        organization_name="Global Biotech Solutions",
        organization_type="Pharmaceutical Company",
        website="https://www.globalbiotechsol.com",
        city="Bengaluru",
        state="Karnataka",
        country="India",
        business_email=None,
        business_phone=None,
        pharmaceutical_relevance="High",
        data_completeness_score=0.6,
        classification=LeadClassification(
            entity_type=EntityType.PHARMACEUTICAL_COMPANY,
            entity_subtype="Formulations",
            confidence=0.85,
            reason="Commercial pharmaceutical manufacturing company.",
        ),
        potential=LeadPotential(
            overall_score=80,
            priority=PriorityLevel.HIGH,
            direct_potential_score=82,
            network_potential_score=75,
            confidence_score=0.8,
            value_summary="Large formulations producer.",
            network_impact_assessment="Supplies regional pharmacies.",
            recommended_approach="Direct corporate procurement engagement."
        ),
        assignment=LeadAssignment(
            assigned=True,
            representative_id="REP-001",
            representative_name="Dr. Rajesh Sharma",
            match_score=75,
            assignment_explanation="Bengaluru match."
        ),
        next_action=ActionRecommendation(
            action_type=ActionType.RESEARCH_FIRST,
            urgency=ActionUrgency.NORMAL,
            recommended_timing="Within 3–5 business days",
            required_contact_method="Desk Research",
            confidence=0.7,
            reason="Missing both phone and email contact details.",
            action_goal="Find verified key procurement contacts.",
            talking_point="Gather contact details from public business registry.",
            research_tasks=["Search corporate website for sales directory"]
        )
    )


@pytest.fixture
def low_relevance_lead():
    """Unknown entity or irrelevant institution like space/satellite lab."""
    return LeadRecord(
        organization_name="National Space Observatories",
        organization_type="Other",
        website="https://www.space-obs.org",
        city="Bengaluru",
        pharmaceutical_relevance="Low",
        data_completeness_score=0.3,
        classification=LeadClassification(
            entity_type=EntityType.UNKNOWN,
            confidence=0.2,
            reason="Aerospace and satellite tracking facility.",
        ),
        potential=LeadPotential(
            overall_score=25,
            priority=PriorityLevel.LOW,
            direct_potential_score=20,
            network_potential_score=15,
            confidence_score=0.3,
            value_summary="Non-pharmaceutical space facility.",
            network_impact_assessment="No known pharmaceutical network links.",
            recommended_approach="Disqualify or deprioritize."
        ),
        assignment=LeadAssignment(
            assigned=False,
            representative_name="Unassigned (Requires Manual Review)",
            match_score=25,
            assignment_explanation="Failed relevance gate."
        ),
        next_action=ActionRecommendation(
            action_type=ActionType.RESEARCH_FIRST,
            urgency=ActionUrgency.LOW,
            recommended_timing="Next sprint / Low priority",
            required_contact_method="Desk Research",
            confidence=0.3,
            reason="Non-pharmaceutical entity.",
            action_goal="Confirm whether entity operates any life-sciences units.",
            talking_point="Review public documentation for bio-medical applications."
        )
    )


class TestAgent6OpportunityPrediction:

    def test_high_opportunity_lead_prediction(self, high_opportunity_lead):
        agent = OpportunityPredictionAgent()
        pred = agent.predict_opportunity(high_opportunity_lead)

        assert isinstance(pred, OpportunityPrediction)
        assert pred.conversion_likelihood_score >= 75
        assert pred.conversion_category == ConversionCategory.LIKELY_TO_CONVERT
        assert pred.loss_risk == LossRiskLevel.LOW
        assert len(pred.positive_factors) >= 1
        assert len(pred.risk_factors) <= 3
        assert pred.recommended_sales_focus != ""

    def test_uncontactable_lead_reflects_friction_and_loss_risk(self, uncontactable_high_potential_lead):
        agent = OpportunityPredictionAgent()
        pred = agent.predict_opportunity(uncontactable_high_potential_lead)

        # High potential from Agent 3 should NOT guarantee Likely to Convert if contacts are missing
        assert pred.conversion_category in [ConversionCategory.POTENTIAL_OPPORTUNITY, ConversionCategory.UNCERTAIN]
        # Loss risk should be elevated due to contact blockage
        assert pred.loss_risk in [LossRiskLevel.MEDIUM, LossRiskLevel.HIGH]
        assert any("contact" in r.lower() or "channel" in r.lower() for r in pred.risk_factors)

    def test_low_relevance_lead_unlikely_to_convert(self, low_relevance_lead):
        agent = OpportunityPredictionAgent()
        pred = agent.predict_opportunity(low_relevance_lead)

        assert pred.conversion_likelihood_score < 40
        assert pred.conversion_category in [ConversionCategory.UNLIKELY_TO_CONVERT, ConversionCategory.UNCERTAIN]
        assert pred.loss_risk == LossRiskLevel.HIGH

    def test_predict_and_enrich_lead(self, high_opportunity_lead):
        agent = OpportunityPredictionAgent()
        enriched = agent.predict_and_enrich_lead(high_opportunity_lead)

        assert enriched.opportunity_prediction is not None
        assert enriched.opportunity_prediction.conversion_likelihood_score >= 70

    def test_predict_and_enrich_leads_batch(self, high_opportunity_lead, low_relevance_lead):
        agent = OpportunityPredictionAgent()
        enriched_list = agent.predict_and_enrich_leads([high_opportunity_lead, low_relevance_lead])

        assert len(enriched_list) == 2
        assert enriched_list[0].opportunity_prediction.conversion_likelihood_score > enriched_list[1].opportunity_prediction.conversion_likelihood_score

    def test_deterministic_scoring(self, high_opportunity_lead):
        engine = OpportunityPredictionEngine()
        pred1 = engine.predict(high_opportunity_lead)
        pred2 = engine.predict(high_opportunity_lead)

        assert pred1.conversion_likelihood_score == pred2.conversion_likelihood_score
        assert pred1.conversion_category == pred2.conversion_category
        assert pred1.loss_risk == pred2.loss_risk
        assert pred1.positive_factors == pred2.positive_factors

    def test_minimal_lead_graceful_handling(self):
        minimal_lead = LeadRecord(
            organization_name="New Startup Lab",
            organization_type="Other"
        )
        agent = OpportunityPredictionAgent()
        pred = agent.predict_opportunity(minimal_lead)

        assert 0 <= pred.conversion_likelihood_score <= 100
        assert pred.conversion_category in [ConversionCategory.UNLIKELY_TO_CONVERT, ConversionCategory.UNCERTAIN]
        assert pred.loss_risk == LossRiskLevel.HIGH

    def test_pipeline_integration(self):
        """Verify Agent 6 runs automatically in LeadCollectionAgent._node_finalize"""
        collection_agent = LeadCollectionAgent()
        raw_lead = LeadRecord(
            organization_name="Bangalore Specialty Hospital",
            organization_type="Hospital",
            website="https://bengaluruhospital.test",
            city="Bengaluru",
            business_email="contact@bengaluruhospital.test",
            pharmaceutical_relevance="High"
        )
        fake_state = {
            "mode": "url_scraping",
            "discovery_request": None,
            "url_request": None,
            "candidate_domains": [],
            "crawled_domains": [],
            "leads": [raw_lead],
            "errors": [],
            "notes": [],
            "search_iteration": 0,
            "max_search_iterations": 1,
            "total_pages_crawled": 1,
            "target_lead_count": 1,
            "generated_queries": [],
            "executed_queries": [],
            "discovered_sources": []
        }

        result = collection_agent._node_finalize(fake_state)
        final_leads = result["leads"]
        assert len(final_leads) == 1
        assert final_leads[0].opportunity_prediction is not None
        assert isinstance(final_leads[0].opportunity_prediction, OpportunityPrediction)
