import logging
from typing import List, Optional

from app.models.lead import LeadRecord
from app.models.prediction import OpportunityPrediction
from app.agents.opportunity_prediction.prediction_engine import OpportunityPredictionEngine

logger = logging.getLogger(__name__)


class OpportunityPredictionAgent:
    """
    Agent 6: Business Opportunity Prediction.
    Evaluates commercial conversion likelihood, pipeline status, and loss risks
    synthesizing outputs from Agents 1 through 5.
    """

    def __init__(self, engine: Optional[OpportunityPredictionEngine] = None):
        self.engine = engine or OpportunityPredictionEngine()

    def predict_opportunity(self, lead: LeadRecord) -> OpportunityPrediction:
        """
        Predict business opportunity conversion likelihood, category,
        loss risk, positive/risk factors, and sales focus for a single lead.
        """
        logger.info("Predicting opportunity for lead: %s", lead.organization_name)
        if hasattr(self.engine, "predict"):
            return self.engine.predict(lead)
        return self.engine.evaluate(lead)

    def predict_and_enrich_lead(self, lead: LeadRecord) -> LeadRecord:
        """
        Predict opportunity and attach the prediction to the lead record.
        """
        prediction = self.predict_opportunity(lead)
        lead.opportunity_prediction = prediction
        return lead

    def predict_and_enrich_leads(self, leads: List[LeadRecord]) -> List[LeadRecord]:
        """
        Process a list of leads, generating and attaching opportunity predictions to each.
        """
        logger.info("Predicting opportunities for %d leads", len(leads))
        for lead in leads:
            try:
                self.predict_and_enrich_lead(lead)
            except Exception as e:
                logger.error("Opportunity prediction failed for lead %s: %s", lead.organization_name, e)
        return leads
