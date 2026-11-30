"""AI Agent 5: Next Best Action Recommendation."""

from __future__ import annotations

import logging
from typing import List, Optional
from app.agents.next_action.decision_engine import ActionDecisionEngine
from app.models.action import ActionRecommendation
from app.models.lead import LeadRecord

logger = logging.getLogger(__name__)


class NextActionAgent:
    """
    AI Agent 5: Next Best Action Recommendation.
    Evaluates each lead after Agent 1 (Discovery), Agent 2 (Classification),
    Agent 3 (Potential & Network), and Agent 4 (Sales Rep Assignment) to
    determine the single most appropriate, evidence-based next action:
      - Call
      - Email
      - Schedule Meeting
      - Follow Up
      - Research First
    Deterministic, reliable under rate limits, and grounded strictly in verified data.
    """

    def __init__(self):
        pass

    def recommend_action(self, lead: LeadRecord) -> ActionRecommendation:
        """
        Determines the single best next action for a LeadRecord.
        Gracefully handles missing data, unassigned reps, and rate-limits.
        """
        try:
            return ActionDecisionEngine.evaluate(lead)
        except Exception as e:
            logger.warning("Agent 5 decision engine encountered an error: %s", e)
            # Safe heuristic fallback
            from app.models.action import ActionType, ActionUrgency
            return ActionRecommendation(
                action_type=ActionType.RESEARCH_FIRST,
                urgency=ActionUrgency.LOW,
                recommended_timing="When convenient / after further qualification",
                reason=f"Evaluation encountered a non-fatal error: {str(e)[:100]}. Desk research recommended.",
                action_goal="Gather missing contact details and verify institutional relevance before initiating outreach",
                talking_point="Verify organization contact and profile details before outreach.",
                confidence=0.5,
                required_contact_method="desk_research",
                research_tasks=["Review organization profile manually"],
            )

    def recommend_and_enrich_lead(self, lead: LeadRecord) -> LeadRecord:
        """Recommends next action and attaches the result directly to lead.next_action."""
        lead.next_action = self.recommend_action(lead)
        return lead

    def recommend_and_enrich_leads(self, leads: List[LeadRecord]) -> List[LeadRecord]:
        """Batch recommends next action across multiple leads."""
        return [self.recommend_and_enrich_lead(lead) for lead in leads]
