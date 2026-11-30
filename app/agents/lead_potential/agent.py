"""AI Agent 3: Lead Potential & Network Intelligence."""

from __future__ import annotations

import logging
from typing import List, Optional

from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, PriorityLevel
from app.services.llm import LLMService
from app.services.search.service import SearchService
from app.tools.network_discovery import NetworkRelationshipDiscovery

logger = logging.getLogger(__name__)


class LeadPotentialAgent:
    """
    AI Agent 3: Lead Potential & Network Intelligence.
    Analyzes leads collected by Agent 1 and classified by Agent 2 to determine
    their business potential, priority score (Low, Medium, High), and genuine
    evidence-based external business relationships.
    """

    def __init__(
        self,
        llm_service: Optional[LLMService] = None,
        search_service: Optional[SearchService] = None,
    ):
        self.llm_service = llm_service or LLMService()
        self.search_service = search_service or SearchService()
        self.network_discovery = NetworkRelationshipDiscovery(
            search_service=self.search_service,
            llm_service=self.llm_service,
        )

    def analyze_lead(
        self,
        lead: LeadRecord,
        context: Optional[str] = None,
        other_leads: Optional[List[LeadRecord]] = None,
        discover_external_network: bool = True,
    ) -> LeadPotential:
        """
        Analyzes a single LeadRecord and returns its LeadPotential evaluation.
        Performs genuine external relationship discovery using web search,
        incorporating verified partnerships into the network potential score.
        Gracefully handles errors and quota exhaustion without throwing exceptions.
        """
        external_connections = []
        if discover_external_network:
            try:
                external_connections = self.network_discovery.discover_relationships(
                    lead=lead, other_leads=other_leads, max_searches=2
                )
            except Exception as e:
                logger.warning("External network discovery failed for '%s': %s", lead.organization_name, e)

        try:
            return self.llm_service.analyze_lead_potential(
                lead, context=context, network_connections=external_connections
            )
        except Exception as e:
            logger.warning("Lead potential analysis failed for '%s': %s", lead.organization_name, e)
            return LeadPotential(
                overall_score=40,
                priority=PriorityLevel.MEDIUM,
                direct_potential_score=40,
                network_potential_score=30,
                confidence_score=0.2,
                confidence_basis="Default fallback score due to analysis error.",
                score_breakdown="Overall Score 40/100 = (Direct Potential 40 × 60%) + (Network Potential 30 × 40%) (Fallback)",
                analysis_source="Fallback",
                positive_signals=["Baseline profile recorded"],
                risk_signals=[f"Analysis encountered an error: {str(e)[:100]}"],
                network_connections=external_connections,
                value_summary=f"Automated evaluation completed with fallback heuristics for {lead.organization_name}.",
                identified_opportunities=["Review profile manually for targeted partnership"],
                network_impact_assessment="Network details could not be fully analyzed.",
                missing_information=["Full profile data verification required"],
                recommended_approach="Perform manual review of organization capabilities before outreach.",
            )

    def analyze_and_enrich_lead(
        self,
        lead: LeadRecord,
        context: Optional[str] = None,
        other_leads: Optional[List[LeadRecord]] = None,
        discover_external_network: bool = True,
    ) -> LeadRecord:
        """
        Analyzes lead potential and attaches the result directly to lead.potential.
        """
        lead.potential = self.analyze_lead(
            lead,
            context=context,
            other_leads=other_leads,
            discover_external_network=discover_external_network,
        )
        return lead

    def analyze_and_enrich_leads(
        self,
        leads: List[LeadRecord],
        context: Optional[str] = None,
        discover_external_network: bool = True,
    ) -> List[LeadRecord]:
        """
        Evaluates multiple leads in sequence, discovering external business relationships
        and attaching potential and network intelligence to each.
        Never drops or corrupts existing lead records.
        """
        enriched_leads = []
        for lead in leads:
            enriched = self.analyze_and_enrich_lead(
                lead,
                context=context,
                other_leads=leads,
                discover_external_network=discover_external_network,
            )
            enriched_leads.append(enriched)
        return enriched_leads
