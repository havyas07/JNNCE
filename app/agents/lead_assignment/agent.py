"""AI Agent 4: Lead Assignment & Sales Representative Matching."""

from __future__ import annotations

import logging
from typing import List, Optional
from app.agents.lead_assignment.matching_engine import MatchingEngine
from app.agents.lead_assignment.repository import (
    SAMPLE_SALES_REPRESENTATIVES,
    SalesRepresentativeRepository,
)
from app.models.assignment import LeadAssignment, SalesRepresentative
from app.models.lead import LeadRecord

logger = logging.getLogger(__name__)


class LeadAssignmentAgent:
    """
    Agent 4: Lead Assignment & Sales Representative Matching.
    Deterministically evaluates eligible sales representatives for each lead
    based on Location (35%), Expertise (35%), Workload Balance (20%), and Availability (10%).
    Balances workload across multiple leads and handles unassigned fallbacks.
    """

    def __init__(self, repository: Optional[SalesRepresentativeRepository] = None):
        self.repository = repository or SalesRepresentativeRepository()

    def assign_lead(
        self,
        lead: LeadRecord,
        update_workload: bool = True,
    ) -> LeadAssignment:
        """
        Assigns the best matching eligible sales representative to a single lead.
        If no eligible representative exists or all candidates have 0 match, returns Unassigned.
        """
        eligible_reps = self.repository.get_eligible_reps()

        if not eligible_reps:
            return LeadAssignment(
                assigned=False,
                representative_id=None,
                representative_name="Unassigned — Manual Review",
                match_score=0,
                location_match_score=0,
                expertise_match_score=0,
                workload_score=0,
                availability_score=0,
                assignment_explanation="No eligible sales representatives currently available (all representatives are unavailable or at maximum capacity).",
            )

        best_rep: Optional[SalesRepresentative] = None
        best_scores = None
        highest_score = -1

        # Check entity classification relevance: An 'Unknown' entity type lacks verified business domain context
        entity_type_val = ""
        if lead.classification and lead.classification.entity_type:
            entity_type_val = (
                lead.classification.entity_type.value
                if hasattr(lead.classification.entity_type, "value")
                else str(lead.classification.entity_type)
            ).lower()
        elif lead.organization_type:
            entity_type_val = lead.organization_type.lower()
        is_unknown_entity = entity_type_val in ("unknown", "unclassified")

        for rep in eligible_reps:
            (
                overall,
                loc_s,
                exp_s,
                work_s,
                avail_s,
                m_terr,
                m_exp,
            ) = MatchingEngine.score_representative(lead, rep)

            # Relevance Gate:
            # 1. Unknown classification must never be assigned on location alone (requires genuine domain expertise > 10).
            # 2. Genuine relevance requires: verified location match (loc_s > 30) OR genuine domain expertise match (exp_s > 10).
            # 3. If entity classification is Unknown, location-only matching cannot justify automatic assignment.
            if is_unknown_entity and exp_s <= 10:
                has_meaningful_relevance = False
            else:
                has_meaningful_relevance = (loc_s > 30 or exp_s > 10)

            if has_meaningful_relevance and overall > highest_score:
                highest_score = overall
                best_rep = rep
                best_scores = (overall, loc_s, exp_s, work_s, avail_s, m_terr, m_exp)

        # Minimum assignment cutoff: must achieve at least 40% overall score and clear relevance gate
        MINIMUM_ASSIGNMENT_SCORE = 40
        if not best_rep or highest_score < MINIMUM_ASSIGNMENT_SCORE:
            explanation = "No representative matches both territory coverage and required life-sciences domain expertise."
            if is_unknown_entity and (not best_scores or best_scores[2] <= 10):
                explanation = "Lead entity type or classification is unverified/unknown; manual domain qualification required before representative assignment."
            elif best_scores and best_scores[1] <= 30 and best_scores[2] <= 10:
                explanation = "Insufficient territory and domain expertise match for automatic sales representative assignment."

            return LeadAssignment(
                assigned=False,
                representative_id=None,
                representative_name="Unassigned — Manual Review",
                match_score=max(0, highest_score) if highest_score > 0 else 0,
                location_match_score=best_scores[1] if best_scores else 0,
                expertise_match_score=best_scores[2] if best_scores else 0,
                workload_score=best_scores[3] if best_scores else 0,
                availability_score=best_scores[4] if best_scores else 0,
                assignment_explanation=explanation,
            )

        overall, loc_s, exp_s, work_s, avail_s, m_terr, m_exp = best_scores

        # Build concise 1-2 sentence assignment explanation
        reasons = []
        if m_terr:
            reasons.append(f"territory alignment ({m_terr})")
        if m_exp:
            reasons.append(f"expertise in {', '.join(m_exp[:2])}")
        capacity_info = f"{best_rep.available_capacity} slots open ({best_rep.current_workload}/{best_rep.max_capacity} capacity)"

        if reasons:
            explanation = (
                f"Assigned to {best_rep.name} based on {' and '.join(reasons)} with {capacity_info}."
            )
        else:
            explanation = f"Assigned to {best_rep.name} with {capacity_info}."

        assignment = LeadAssignment(
            assigned=True,
            representative_id=best_rep.id,
            representative_name=best_rep.name,
            match_score=overall,
            location_match_score=loc_s,
            expertise_match_score=exp_s,
            workload_score=work_s,
            availability_score=avail_s,
            rep_availability_status=best_rep.availability.value,
            rep_current_workload=best_rep.current_workload + (1 if update_workload else 0),
            rep_max_capacity=best_rep.max_capacity,
            assignment_explanation=explanation,
            matched_territory=m_terr,
            matched_expertise=m_exp,
        )

        if update_workload:
            self.repository.increment_workload(best_rep.id, 1)

        return assignment

    def assign_and_enrich_lead(
        self,
        lead: LeadRecord,
        update_workload: bool = True,
    ) -> LeadRecord:
        """Assigns representative and attaches the result directly to lead.assignment."""
        lead.assignment = self.assign_lead(lead, update_workload=update_workload)
        return lead

    def assign_and_enrich_leads(
        self,
        leads: List[LeadRecord],
        update_workload: bool = True,
    ) -> List[LeadRecord]:
        """
        Batch assigns sales representatives across multiple leads, updating workload
        iteratively so later leads balance across available representatives.
        """
        enriched: List[LeadRecord] = []
        for lead in leads:
            enriched.append(self.assign_and_enrich_lead(lead, update_workload=update_workload))
        return enriched
