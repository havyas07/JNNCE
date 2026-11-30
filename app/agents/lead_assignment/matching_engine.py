"""Deterministic matching and scoring engine for Agent 4."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple
from app.models.assignment import LeadAssignment, RepAvailability, SalesRepresentative
from app.models.lead import LeadRecord

logger = logging.getLogger(__name__)


# Regional territory mapping for Indian life-sciences pharma sales
REGION_TERRITORY_MAP = {
    "South India": ["bengaluru", "bangalore", "karnataka", "mysuru", "chennai", "tamil nadu", "coimbatore", "kochi", "cochin", "kerala", "hyderabad", "telangana", "andhra pradesh"],
    "North India": ["delhi", "new delhi", "ncr", "noida", "gurugram", "gurgaon", "chandigarh", "punjab", "haryana", "jaipur", "rajasthan", "lucknow", "uttar pradesh"],
    "West India": ["mumbai", "bombay", "maharashtra", "pune", "ahmedabad", "gujarat", "vadodara", "surat", "goa"],
    "East India": ["kolkata", "calcutta", "west bengal", "bhubaneswar", "odisha", "guwahati", "assam", "bihar", "patna", "jharkhand", "ranchi"],
}


class MatchingEngine:
    """
    Deterministic matching and scoring engine using weighted multi-factor scoring:
      - Location Match:  35%
      - Expertise Match: 35%
      - Workload Balance: 20%
      - Availability:    10%
    """

    WEIGHT_LOCATION = 0.35
    WEIGHT_EXPERTISE = 0.35
    WEIGHT_WORKLOAD = 0.20
    WEIGHT_AVAILABILITY = 0.10

    @classmethod
    def calculate_location_score(
        cls, lead: LeadRecord, rep: SalesRepresentative
    ) -> Tuple[int, Optional[str]]:
        """
        Calculates location match score (0-100) and returns matched territory.
        - Exact city match: 100
        - State match: 80
        - Broad regional territory coverage: 60
        - No location info in lead: 30 (neutral partial score for flexible outreach)
        - Definite mismatch: 0
        """
        lead_city = (lead.city or "").lower().strip()
        lead_state = (lead.state or "").lower().strip()
        rep_territories = [t.lower().strip() for t in rep.assigned_territories]

        # If lead has no city or state specified
        if not lead_city and not lead_state:
            return 30, "National / Flexible Coverage"

        # 1. Exact city match
        for territory in rep_territories:
            if lead_city and (lead_city in territory or territory in lead_city):
                return 100, territory.title()

        # 2. State match
        for territory in rep_territories:
            if lead_state and (lead_state in territory or territory in lead_state):
                return 80, territory.title()

        # 3. Regional match via mapping
        for territory in rep_territories:
            for region_name, loc_list in REGION_TERRITORY_MAP.items():
                if territory == region_name.lower():
                    if (lead_city and any(loc in lead_city or lead_city in loc for loc in loc_list)) or \
                       (lead_state and any(loc in lead_state or lead_state in loc for loc in loc_list)):
                        return 60, region_name

        return 0, None

    @classmethod
    def calculate_expertise_score(
        cls, lead: LeadRecord, rep: SalesRepresentative
    ) -> Tuple[int, List[str]]:
        """
        Calculates expertise match score (0-100) based on entity_type, entity_subtype,
        services, departments, and products.
        Returns match score and list of matched expertise tags.
        """
        matched_tags: List[str] = []
        lead_terms = set()

        if lead.organization_type:
            lead_terms.add(lead.organization_type.lower())
        if lead.classification:
            if lead.classification.entity_type:
                lead_terms.add(lead.classification.entity_type.value.lower())
            if lead.classification.entity_subtype:
                lead_terms.add(lead.classification.entity_subtype.lower())

        for s in lead.services:
            lead_terms.add(s.lower())
        for d in lead.departments:
            lead_terms.add(d.lower())
        for p in lead.products_or_technologies:
            lead_terms.add(p.lower())

        for exp in rep.expertise:
            exp_lower = exp.lower().strip()
            # Match against lead terms
            matched = False
            for term in lead_terms:
                if exp_lower in term or term in exp_lower:
                    matched = True
                    break
            if matched:
                matched_tags.append(exp)

        match_count = len(matched_tags)
        if match_count >= 3:
            score = 100
        elif match_count == 2:
            score = 80
        elif match_count == 1:
            score = 60
        else:
            score = 10  # Baseline minimal score if general healthcare

        return score, matched_tags

    @classmethod
    def calculate_workload_score(cls, rep: SalesRepresentative) -> int:
        """
        Calculates workload score (0-100) favoring reps with more available capacity.
        - available_capacity / max_capacity * 100
        """
        if rep.max_capacity <= 0:
            return 0
        capacity_ratio = rep.available_capacity / rep.max_capacity
        return int(round(capacity_ratio * 100))

    @classmethod
    def calculate_availability_score(cls, rep: SalesRepresentative) -> int:
        """
        Calculates availability score (0-100):
        - Available: 100
        - Busy: 40
        - Unavailable: 0
        """
        if rep.availability == RepAvailability.AVAILABLE:
            return 100
        elif rep.availability == RepAvailability.BUSY:
            return 40
        return 0

    @classmethod
    def score_representative(
        cls, lead: LeadRecord, rep: SalesRepresentative
    ) -> Tuple[int, int, int, int, int, Optional[str], List[str]]:
        """
        Evaluates a single representative against a lead.
        Returns:
          (overall_match_score, loc_score, exp_score, work_score, avail_score, matched_territory, matched_expertise)
        """
        loc_score, matched_terr = cls.calculate_location_score(lead, rep)
        exp_score, matched_exp = cls.calculate_expertise_score(lead, rep)
        work_score = cls.calculate_workload_score(rep)
        avail_score = cls.calculate_availability_score(rep)

        # Weighted calculation:
        # Location (35%) + Expertise (35%) + Workload (20%) + Availability (10%)
        weighted_score = (
            cls.WEIGHT_LOCATION * loc_score
            + cls.WEIGHT_EXPERTISE * exp_score
            + cls.WEIGHT_WORKLOAD * work_score
            + cls.WEIGHT_AVAILABILITY * avail_score
        )

        overall = int(round(weighted_score))
        overall = max(0, min(100, overall))

        return overall, loc_score, exp_score, work_score, avail_score, matched_terr, matched_exp
