"""Decision engine and rules for Agent 5: Next Best Action Recommendation."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple
from app.models.action import ActionRecommendation, ActionType, ActionUrgency
from app.models.lead import LeadRecord
from app.models.potential import PriorityLevel

logger = logging.getLogger(__name__)


class ActionDecisionEngine:
    """
    Deterministic decision engine for Agent 5: Next Best Action.
    Selects exactly one primary action:
      - Call
      - Email
      - Schedule Meeting
      - Follow Up
      - Research First
    Grounded in contact channel availability, priority, classification,
    strategic partnership signals, and interaction history.
    """

    @classmethod
    def evaluate(cls, lead: LeadRecord) -> ActionRecommendation:
        """
        Evaluates a LeadRecord (with Agent 2 classification, Agent 3 potential,
        and Agent 4 assignment) and produces a deterministic Next Best Action.
        """
        has_phone = bool(lead.business_phone and lead.business_phone.strip())
        has_email = bool(lead.business_email and lead.business_email.strip())
        is_assigned = bool(lead.assignment and lead.assignment.assigned)
        rep_name = lead.assignment.representative_name if lead.assignment else "Unassigned — Manual Review"

        # Classification context
        entity_type_str = ""
        classification_conf = 0.5
        if lead.classification:
            classification_conf = lead.classification.confidence
            if lead.classification.entity_type:
                entity_type_str = (
                    lead.classification.entity_type.value
                    if hasattr(lead.classification.entity_type, "value")
                    else str(lead.classification.entity_type)
                )
        is_unknown_classification = (
            not entity_type_str
            or entity_type_str.lower() in ("unknown", "unclassified")
            or classification_conf < 0.4
        )

        # Potential / Priority context
        priority = lead.potential.priority if lead.potential else PriorityLevel.MEDIUM
        overall_score = lead.potential.overall_score if lead.potential else 50
        verified_network_count = 0
        if lead.potential and lead.potential.network_connections:
            verified_network_count = sum(1 for c in lead.potential.network_connections if c.verified)

        # Check for strategic meeting indicators
        services_dept_text = " ".join((lead.services or []) + (lead.departments or [])).lower()
        has_clinical_trials = any(kw in services_dept_text for kw in ["clinical trial", "contract research", "cro", "oncology", "transplant", "genomics"])
        is_strategic_opportunity = (
            (priority == PriorityLevel.HIGH or overall_score >= 75)
            and (verified_network_count >= 1 or has_clinical_trials or entity_type_str in ("Hospital", "Research Institution/CRO", "Medical College"))
        )

        # Check interaction history for genuine Follow Up
        history = lead.interaction_history
        has_genuine_history = False
        if history and (history.last_interaction_type or history.outcome):
            outcome_lower = (history.outcome or "").lower()
            type_lower = (history.last_interaction_type or "").lower()
            if any(term in outcome_lower for term in ["pending", "requested", "completed", "follow", "callback"]) or \
               type_lower in ["email", "call", "meeting"]:
                has_genuine_history = True

        # =========================================================================
        # DECISION TREE
        # =========================================================================

        # Rule 1: Genuine Follow Up (Requires authentic previous interaction record)
        if has_genuine_history:
            return cls._build_follow_up(lead, priority, overall_score, is_assigned, rep_name)

        # Rule 2: Unassigned / Manual Review or Missing Contact Details or Unknown Classification -> Research First
        if not is_assigned or (not has_phone and not has_email) or is_unknown_classification:
            return cls._build_research_first(
                lead=lead,
                has_phone=has_phone,
                has_email=has_email,
                is_unknown_classification=is_unknown_classification,
                is_unassigned=not is_assigned,
                priority=priority,
                overall_score=overall_score,
            )

        # Rule 3: Schedule Meeting (High potential strategic opportunity with confirmed contact info)
        if is_strategic_opportunity and (has_email or has_phone):
            return cls._build_schedule_meeting(lead, priority, overall_score, has_email, has_phone, rep_name)

        # Rule 4: Call (Direct qualification when phone is available for high/medium commercial leads)
        if has_phone and (priority in (PriorityLevel.HIGH, PriorityLevel.MEDIUM) or overall_score >= 50):
            return cls._build_call(lead, priority, overall_score, rep_name)

        # Rule 5: Email (Professional introductory outreach when email is available, or as less intrusive channel)
        if has_email:
            return cls._build_email(lead, priority, overall_score, rep_name)

        # Fallback safeguard -> Research First
        return cls._build_research_first(
            lead=lead,
            has_phone=has_phone,
            has_email=has_email,
            is_unknown_classification=is_unknown_classification,
            is_unassigned=not is_assigned,
            priority=priority,
            overall_score=overall_score,
        )

    # --- Builder Methods ---

    @classmethod
    def _build_research_first(
        cls,
        lead: LeadRecord,
        has_phone: bool,
        has_email: bool,
        is_unknown_classification: bool,
        is_unassigned: bool,
        priority: PriorityLevel,
        overall_score: int,
    ) -> ActionRecommendation:
        tasks: List[str] = []
        reasons: List[str] = []

        if is_unassigned:
            reasons.append("lead is currently unassigned (pending manual representative review)")
            tasks.append("Review territory and profile to assign an appropriate regional sales representative")

        if is_unknown_classification:
            reasons.append("entity classification is unverified/unknown")
            tasks.append("Verify medical/commercial operations and assign formal entity classification")

        if not has_phone and not has_email:
            reasons.append("public direct phone and email contact details are missing")
            tasks.append("Identify official procurement, formulary director, or commercial leadership contact channels")
        elif not has_phone:
            tasks.append("Source direct procurement or medical department phone number")
        elif not has_email:
            tasks.append("Discover verified departmental email address for written follow-up")

        # Urgency & Timing:
        # Low priority leads must NEVER receive High/Immediate urgency
        if priority == PriorityLevel.HIGH and overall_score >= 70:
            urgency = ActionUrgency.HIGH
            timing = "Within 1–2 days"
        elif priority == PriorityLevel.LOW or overall_score < 45:
            urgency = ActionUrgency.LOW
            timing = "When convenient / after further qualification"
        else:
            urgency = ActionUrgency.NORMAL
            timing = "Within 3–5 business days"

        org_name = lead.organization_name
        talking_point = (
            f"Review official website and clinical directories for {org_name} to confirm organizational capabilities "
            f"and decision-maker contact details before initiating outreach."
        )

        return ActionRecommendation(
            action_type=ActionType.RESEARCH_FIRST,
            urgency=urgency,
            recommended_timing=timing,
            reason=f"Recommended Research First because {'; '.join(reasons)}.",
            action_goal="Gather missing contact details and verify institutional relevance before initiating outreach",
            talking_point=talking_point,
            confidence=0.85,
            required_contact_method="desk_research",
            research_tasks=tasks,
        )

    @classmethod
    def _build_schedule_meeting(
        cls,
        lead: LeadRecord,
        priority: PriorityLevel,
        overall_score: int,
        has_email: bool,
        has_phone: bool,
        rep_name: str,
    ) -> ActionRecommendation:
        # Urgency calibrated strictly by priority
        if priority == PriorityLevel.HIGH:
            urgency = ActionUrgency.IMMEDIATE if overall_score >= 85 else ActionUrgency.HIGH
            timing = "Within 24 hours" if urgency == ActionUrgency.IMMEDIATE else "Within 1–2 days"
        else:
            urgency = ActionUrgency.NORMAL
            timing = "Within 3–5 business days"

        top_service = lead.services[0] if lead.services else "clinical/therapeutic capabilities"
        contact_person = lead.public_contact_person or "procurement and formulary leadership"

        talking_point = (
            f"Present specialized portfolio alignment for {top_service} to {contact_person} "
            f"and explore strategic institutional collaboration."
        )

        channel = "email" if has_email else "phone"
        return ActionRecommendation(
            action_type=ActionType.SCHEDULE_MEETING,
            urgency=urgency,
            recommended_timing=timing,
            reason=(
                f"High strategic value ({overall_score}/100 priority score) with documented multi-department capabilities; "
                f"a formal consultation with {rep_name} will best address multi-stakeholder collaboration."
            ),
            action_goal="Coordinate a formal introductory meeting or virtual briefing with institutional leadership",
            talking_point=talking_point,
            confidence=0.90,
            required_contact_method=channel,
            research_tasks=[],
        )

    @classmethod
    def _build_call(
        cls,
        lead: LeadRecord,
        priority: PriorityLevel,
        overall_score: int,
        rep_name: str,
    ) -> ActionRecommendation:
        if priority == PriorityLevel.HIGH:
            urgency = ActionUrgency.HIGH
            timing = "Within 1–2 days"
        elif priority == PriorityLevel.LOW or overall_score < 45:
            urgency = ActionUrgency.LOW
            timing = "When convenient / after further qualification"
        else:
            urgency = ActionUrgency.NORMAL
            timing = "Within 3–5 business days"

        contact = lead.public_contact_person or "the department desk"
        top_focus = lead.services[0] if lead.services else (lead.departments[0] if lead.departments else "medical supply requirements")

        talking_point = (
            f"Inquire with {contact} regarding current drug supply chains, formulary review cycles, "
            f"and clinical demand for {top_focus}."
        )

        return ActionRecommendation(
            action_type=ActionType.CALL,
            urgency=urgency,
            recommended_timing=timing,
            reason=(
                f"Verified direct phone line ({lead.business_phone}) available for {lead.organization_name}; "
                f"direct verbal qualification by {rep_name} enables immediate need assessment."
            ),
            action_goal="Qualify active purchasing interest and connect with key departmental decision-makers",
            talking_point=talking_point,
            confidence=0.88,
            required_contact_method="phone",
            research_tasks=[],
        )

    @classmethod
    def _build_email(
        cls,
        lead: LeadRecord,
        priority: PriorityLevel,
        overall_score: int,
        rep_name: str,
    ) -> ActionRecommendation:
        if priority == PriorityLevel.HIGH:
            urgency = ActionUrgency.HIGH
            timing = "Within 1–2 days"
        elif priority == PriorityLevel.LOW or overall_score < 45:
            urgency = ActionUrgency.LOW
            timing = "When convenient / after further qualification"
        else:
            urgency = ActionUrgency.NORMAL
            timing = "Within 3–5 business days"

        top_service = lead.services[0] if lead.services else "therapeutic offerings"
        talking_point = (
            f"Share targeted product catalogue and compliance dossier addressing {top_service} "
            f"to establish formal communication."
        )

        return ActionRecommendation(
            action_type=ActionType.EMAIL,
            urgency=urgency,
            recommended_timing=timing,
            reason=(
                f"Valid business email ({lead.business_email}) confirmed; an introductory briefing "
                f"from {rep_name} provides professional, non-intrusive initial engagement."
            ),
            action_goal="Deliver tailored product briefing and invite dialogue on institutional requirements",
            talking_point=talking_point,
            confidence=0.85,
            required_contact_method="email",
            research_tasks=[],
        )

    @classmethod
    def _build_follow_up(
        cls,
        lead: LeadRecord,
        priority: PriorityLevel,
        overall_score: int,
        is_assigned: bool,
        rep_name: str,
    ) -> ActionRecommendation:
        history = lead.interaction_history
        action_ctx = history.outcome or history.last_interaction_type or "previous outreach"

        if priority == PriorityLevel.HIGH:
            urgency = ActionUrgency.HIGH
            timing = "Within 1–2 days"
        elif priority == PriorityLevel.LOW or overall_score < 45:
            urgency = ActionUrgency.LOW
            timing = "When convenient / after further qualification"
        else:
            urgency = ActionUrgency.NORMAL
            timing = "Within 3–5 business days"

        talking_point = (
            f"Reference previous interaction regarding {action_ctx} and provide requested supporting details."
        )

        return ActionRecommendation(
            action_type=ActionType.FOLLOW_UP,
            urgency=urgency,
            recommended_timing=timing,
            reason=f"Previous interaction recorded ({action_ctx}); systematic follow-up advances the sales pipeline.",
            action_goal=f"Follow up on pending response and address outstanding items from prior engagement",
            talking_point=talking_point,
            confidence=0.92,
            required_contact_method="phone" if lead.business_phone else "email",
            research_tasks=[],
        )
