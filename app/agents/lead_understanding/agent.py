import logging
from typing import List, Optional, Union
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.services.llm import LLMService

logger = logging.getLogger(__name__)


class LeadUnderstandingAgent:
    """
    AI Agent 2: Lead Understanding & Classification.
    Analyzes leads collected by Agent 1, identifies the type of entity,
    and enriches leads with entity_type, entity_subtype, confidence, reason, and evidence.
    """

    def __init__(self, llm_service: Optional[LLMService] = None):
        self.llm_service = llm_service or LLMService()

    def classify_lead(self, lead: LeadRecord) -> LeadClassification:
        """
        Analyzes a single LeadRecord and returns its LeadClassification.
        Gracefully handles errors without throwing exceptions.
        """
        try:
            return self.llm_service.classify_lead_entity(lead)
        except Exception as e:
            logger.warning("Classification failed for lead '%s': %s", lead.organization_name, e)
            return LeadClassification(
                entity_type=EntityType.UNKNOWN,
                entity_subtype="Classification Failed",
                confidence=0.0,
                reason=f"Classification encountered an error: {str(e)[:100]}",
                evidence=[],
            )

    def classify_and_enrich_lead(self, lead: LeadRecord) -> LeadRecord:
        """
        Classifies a lead and attaches the classification directly to lead.classification.
        """
        classification = self.classify_lead(lead)
        lead.classification = classification
        return lead

    def classify_and_enrich_leads(self, leads: List[LeadRecord]) -> List[LeadRecord]:
        """
        Analyzes multiple leads in sequence, attaching classifications to each.
        Preserves original lead data intact.
        """
        enriched_leads = []
        for lead in leads:
            enriched_leads.append(self.classify_and_enrich_lead(lead))
        return enriched_leads
