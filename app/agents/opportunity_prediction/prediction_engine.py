"""Deterministic scoring and loss risk prediction engine for Agent 6."""

from __future__ import annotations

import logging
from typing import List, Optional, Tuple
from app.models.action import ActionType
from app.models.lead import LeadRecord
from app.models.potential import PriorityLevel
from app.models.prediction import ConversionCategory, LossRiskLevel, OpportunityPrediction

logger = logging.getLogger(__name__)


class OpportunityPredictionEngine:
    """
    Deterministic scoring and loss risk engine for Agent 6.
    Evaluates conversion likelihood separately from potential:
      - Commercial Relevance & Entity Fit: 25%
      - Lead Quality & Evidence Confidence: 20%
      - Contactability & Channel Reach: 20%
      - Sales Representative Suitability: 15%
      - Action Readiness & Urgency: 20%
      Total: 100%

    Conversion Categories:
      - Likely to Convert: >= 75
      - Potential Opportunity: 50 - 74
      - Uncertain: 30 - 49
      - Unlikely to Convert: < 30

    Loss Risk:
      - Low, Medium, High (evaluated independently based on supported friction points)
    """

    # Weights totaling 100%
    W_COMMERCIAL_FIT = 0.25
    W_EVIDENCE_QUALITY = 0.20
    W_CONTACTABILITY = 0.20
    W_REP_SUITABILITY = 0.15
    W_ACTION_READINESS = 0.20

    @classmethod
    def predict(cls, lead: LeadRecord) -> OpportunityPrediction:
        """Alias for evaluate."""
        return cls.evaluate(lead)

    @classmethod
    def evaluate(cls, lead: LeadRecord) -> OpportunityPrediction:
        """Evaluates all inputs across Agents 1–5 and outputs an OpportunityPrediction."""

        # 1. Commercial Relevance & Entity Fit (25%)
        fit_score, fit_pos, fit_risk = cls._eval_commercial_fit(lead)

        # 2. Lead Quality & Evidence Confidence (20%)
        evidence_score, ev_pos, ev_risk, missing_info = cls._eval_evidence_quality(lead)

        # 3. Contactability & Channel Reach (20%)
        contact_score, cont_pos, cont_risk = cls._eval_contactability(lead)

        # 4. Sales Representative Suitability (15%)
        rep_score, rep_pos, rep_risk = cls._eval_rep_suitability(lead)

        # 5. Action Readiness & Urgency (20%)
        action_score, act_pos, act_risk = cls._eval_action_readiness(lead)

        # Weighted calculation
        conversion_score = int(round(
            cls.W_COMMERCIAL_FIT * fit_score +
            cls.W_EVIDENCE_QUALITY * evidence_score +
            cls.W_CONTACTABILITY * contact_score +
            cls.W_REP_SUITABILITY * rep_score +
            cls.W_ACTION_READINESS * action_score
        ))
        conversion_score = max(5, min(95, conversion_score))

        # Determine Conversion Category
        if conversion_score >= 75:
            category = ConversionCategory.LIKELY_TO_CONVERT
        elif conversion_score >= 50:
            category = ConversionCategory.POTENTIAL_OPPORTUNITY
        elif conversion_score >= 30:
            category = ConversionCategory.UNCERTAIN
        else:
            category = ConversionCategory.UNLIKELY_TO_CONVERT

        # Evaluate Loss Risk independently
        loss_risk, loss_risk_factors = cls._eval_loss_risk(
            lead=lead,
            fit_score=fit_score,
            evidence_score=evidence_score,
            contact_score=contact_score,
            rep_score=rep_score,
            action_score=action_score,
        )

        # Consolidate top positive & risk factors (max 3 each)
        all_positives = [p for p in (fit_pos + ev_pos + cont_pos + rep_pos + act_pos) if p]
        all_risks = [r for r in (loss_risk_factors + fit_risk + ev_risk + cont_risk + rep_risk + act_risk) if r]

        # Deduplicate while preserving order
        seen_pos = set()
        pos_factors: List[str] = []
        for p in all_positives:
            if p not in seen_pos:
                seen_pos.add(p)
                pos_factors.append(p)
            if len(pos_factors) >= 3:
                break

        seen_risk = set()
        risk_factors: List[str] = []
        for r in all_risks:
            if r not in seen_risk:
                seen_risk.add(r)
                risk_factors.append(r)
            if len(risk_factors) >= 3:
                break

        # Confidence calculation
        c_conf = lead.classification.confidence if lead.classification else 0.5
        p_conf = lead.potential.confidence_score if lead.potential else 0.5
        overall_conf = round(0.5 * c_conf + 0.5 * p_conf, 2)
        if not lead.business_email and not lead.business_phone:
            overall_conf = min(0.70, overall_conf)

        # Sales focus & Explanation
        explanation = cls._build_explanation(lead, category, loss_risk, conversion_score)
        sales_focus = cls._build_sales_focus(lead, category, loss_risk)

        score_breakdown = (
            f"Conversion Score {conversion_score}/100 = "
            f"(Fit {fit_score} × 25%) + (Evidence {evidence_score} × 20%) + "
            f"(Contact {contact_score} × 20%) + (Rep {rep_score} × 15%) + "
            f"(Action {action_score} × 20%)"
        )

        return OpportunityPrediction(
            conversion_score=conversion_score,
            conversion_category=category,
            loss_risk=loss_risk,
            confidence=overall_conf,
            positive_factors=pos_factors,
            risk_factors=risk_factors,
            explanation=explanation,
            recommended_sales_focus=sales_focus,
            missing_information=missing_info,
            score_breakdown=score_breakdown,
        )

    # --- Sub-Factor Evaluators ---

    @classmethod
    def _eval_commercial_fit(cls, lead: LeadRecord) -> Tuple[int, List[str], List[str]]:
        """Evaluates commercial relevance and organizational fit (0-100)."""
        score = 40
        pos: List[str] = []
        risk: List[str] = []

        entity_type_str = ""
        if lead.classification and lead.classification.entity_type:
            entity_type_str = (
                lead.classification.entity_type.value
                if hasattr(lead.classification.entity_type, "value")
                else str(lead.classification.entity_type)
            )
        elif lead.organization_type:
            entity_type_str = lead.organization_type

        # Entity type institutional purchasing power
        if entity_type_str in ("Hospital", "Medical College", "Research Institution/CRO", "Pharmaceutical Company"):
            score += 30
            pos.append(f"Institutional scale: High commercial purchasing capacity as a {entity_type_str}")
        elif entity_type_str in ("Diagnostic Laboratory", "Distributor", "Wholesaler"):
            score += 25
            pos.append(f"Commercial volume: Active distribution and clinical testing operations")
        elif entity_type_str in ("Clinic", "Pharmacy"):
            score += 15
            pos.append("Community retail/outpatient touchpoint")
        elif entity_type_str == "Doctor":
            score -= 10
            risk.append("Individual practitioner: Limited direct institutional purchasing power")
        elif entity_type_str.lower() in ("unknown", "other"):
            score -= 20
            risk.append("Unverified commercial entity fit")

        # Pharmaceutical relevance
        rel = (lead.pharmaceutical_relevance or "Medium").lower()
        if "high" in rel:
            score += 20
            pos.append("High pharmaceutical therapy and product relevance")
        elif "low" in rel:
            score -= 15
            risk.append("Low direct pharmaceutical relevance")

        return max(5, min(100, score)), pos, risk

    @classmethod
    def _eval_evidence_quality(cls, lead: LeadRecord) -> Tuple[int, List[str], List[str], List[str]]:
        """Evaluates data completeness, verified sources, and confidence (0-100)."""
        score = 30
        pos: List[str] = []
        risk: List[str] = []
        missing: List[str] = []

        # Website and domain verification
        if lead.website:
            score += 25
            pos.append("Verified official web presence")
        else:
            score -= 15
            risk.append("Missing verified official website")
            missing.append("Official website domain")

        # Profile completeness
        completeness = lead.data_completeness_score or lead.calculate_completeness()
        if completeness >= 0.70:
            score += 25
            pos.append(f"High profile completeness ({int(completeness * 100)}%)")
        elif completeness >= 0.40:
            score += 15
        else:
            score -= 10
            risk.append("Sparse profile data")
            missing.append("Core organizational details")

        # Agent 2 Classification confidence
        if lead.classification:
            if lead.classification.confidence >= 0.85:
                score += 20
            elif lead.classification.confidence < 0.50:
                score -= 10
                risk.append("Low-confidence entity classification")

        # Source URLs
        if lead.source_urls and len(lead.source_urls) >= 2:
            score += 10
            pos.append(f"{len(lead.source_urls)} verified independent web sources")

        return max(5, min(100, score)), pos, risk, missing

    @classmethod
    def _eval_contactability(cls, lead: LeadRecord) -> Tuple[int, List[str], List[str]]:
        """Evaluates direct reachability through confirmed phone and email (0-100)."""
        has_phone = bool(lead.business_phone and lead.business_phone.strip())
        has_email = bool(lead.business_email and lead.business_email.strip())
        has_contact_person = bool(lead.public_contact_person and lead.public_contact_person.strip())

        score = 10
        pos: List[str] = []
        risk: List[str] = []

        if has_phone and has_email:
            score = 90
            pos.append("Omnichannel reachability: Direct phone and email confirmed")
        elif has_phone:
            score = 70
            pos.append("Direct phone line available for immediate verbal engagement")
        elif has_email:
            score = 60
            pos.append("Verified email available for written introduction")
        else:
            score = 10
            risk.append("No direct public phone or email channels identified")

        if has_contact_person:
            score += 10
            pos.append(f"Identified contact leadership: {lead.public_contact_person}")
        elif not has_phone and not has_email:
            risk.append("Decision-maker identity unconfirmed")

        return max(5, min(100, score)), pos, risk

    @classmethod
    def _eval_rep_suitability(cls, lead: LeadRecord) -> Tuple[int, List[str], List[str]]:
        """Evaluates sales representative alignment from Agent 4 (0-100)."""
        score = 20
        pos: List[str] = []
        risk: List[str] = []

        if not lead.assignment or not lead.assignment.assigned:
            risk.append("No sales representative assigned (pending manual territory review)")
            return 20, pos, risk

        match_score = lead.assignment.match_score
        rep_name = lead.assignment.representative_name

        if match_score >= 80:
            score = 95
            pos.append(f"Strong representative match: {rep_name} ({match_score}% alignment)")
        elif match_score >= 60:
            score = 75
            pos.append(f"Assigned representative: {rep_name} ({match_score}% alignment)")
        elif match_score >= 40:
            score = 55
        else:
            score = 30
            risk.append(f"Marginal representative alignment with {rep_name} ({match_score}%)")

        # Workload / Availability friction
        if lead.assignment.rep_availability_status == "Busy":
            score -= 10
            risk.append(f"Representative {rep_name} is currently busy with high active workload")

        return max(5, min(100, score)), pos, risk

    @classmethod
    def _eval_action_readiness(cls, lead: LeadRecord) -> Tuple[int, List[str], List[str]]:
        """Evaluates next best action readiness from Agent 5 (0-100)."""
        score = 30
        pos: List[str] = []
        risk: List[str] = []

        if not lead.next_action:
            return 40, pos, risk

        act_type = lead.next_action.action_type
        urgency = lead.next_action.urgency

        if act_type in (ActionType.SCHEDULE_MEETING, ActionType.CALL):
            score = 85
            pos.append(f"Direct outreach ready: Recommended to {act_type.value}")
        elif act_type == ActionType.FOLLOW_UP:
            score = 90
            pos.append("Active interaction pipeline: Follow-up action scheduled")
        elif act_type == ActionType.EMAIL:
            score = 70
            pos.append("Introductory email outreach ready")
        elif act_type == ActionType.RESEARCH_FIRST:
            score = 30
            risk.append("Outreach gated: Requires desk research before sales engagement")

        # Urgency alignment
        if urgency == "Immediate":
            score += 10
        elif urgency == "Low":
            score -= 10

        return max(5, min(100, score)), pos, risk

    @classmethod
    def _eval_loss_risk(
        cls,
        lead: LeadRecord,
        fit_score: int,
        evidence_score: int,
        contact_score: int,
        rep_score: int,
        action_score: int,
    ) -> Tuple[LossRiskLevel, List[str]]:
        """
        Evaluates deal loss risk independently from conversion likelihood.
        Risk is high when friction points (missing contacts, unassigned rep, unverified entity) accumulate.
        """
        risk_points = 0
        factors: List[str] = []

        # 1. Contactability risk
        has_phone = bool(lead.business_phone and lead.business_phone.strip())
        has_email = bool(lead.business_email and lead.business_email.strip())
        if not has_phone and not has_email:
            risk_points += 35
            factors.append("Missing direct phone and email contact details")
        elif not has_phone:
            risk_points += 10

        # 2. Assignment / Rep coverage risk
        if not lead.assignment or not lead.assignment.assigned:
            risk_points += 30
            factors.append("No active regional representative assigned")
        elif lead.assignment.rep_availability_status == "Busy":
            risk_points += 10
            factors.append("Assigned representative has limited capacity")

        # 3. Commercial relevance / classification risk
        entity_type_str = ""
        if lead.classification and lead.classification.entity_type:
            entity_type_str = str(lead.classification.entity_type)
        if entity_type_str.lower() in ("unknown", "other", "unclassified"):
            risk_points += 25
            factors.append("Unverified entity type or business classification")

        # 4. Action gating risk
        if lead.next_action and lead.next_action.action_type == ActionType.RESEARCH_FIRST:
            risk_points += 15
            factors.append("Engagement delayed pending manual desk research")

        # 5. Low potential score from Agent 3
        if lead.potential and lead.potential.overall_score < 40:
            risk_points += 20
            factors.append("Low overall institutional opportunity score")

        # Note: Do not fabricate engagement history. If history is absent, recognize it.
        if not lead.interaction_history:
            # Neutral note: no historical stall, but no prior response either
            pass

        if risk_points >= 45:
            return LossRiskLevel.HIGH, factors
        elif risk_points >= 20:
            return LossRiskLevel.MEDIUM, factors
        else:
            return LossRiskLevel.LOW, ["Low commercial friction", "Clear direct contact channels available"]

    # --- Explanations ---

    @classmethod
    def _build_explanation(
        cls,
        lead: LeadRecord,
        category: ConversionCategory,
        loss_risk: LossRiskLevel,
        score: int,
    ) -> str:
        org = lead.organization_name
        has_contact = bool(lead.business_phone or lead.business_email)
        rep = lead.assignment.representative_name if lead.assignment and lead.assignment.assigned else None

        if category == ConversionCategory.LIKELY_TO_CONVERT:
            rep_text = f"assigned to {rep}" if rep else "available for outreach"
            return (
                f"{org} demonstrates high commercial readiness ({score}/100) with confirmed contactability and "
                f"clear therapeutic alignment, making it an immediate priority for {rep_text}."
            )
        elif category == ConversionCategory.POTENTIAL_OPPORTUNITY:
            return (
                f"{org} represents a qualified business opportunity ({score}/100) with strong institutional capability, "
                f"though targeted engagement is required to establish executive dialogue."
            )
        elif category == ConversionCategory.UNCERTAIN:
            if not has_contact:
                return (
                    f"{org} holds potential interest ({score}/100), but missing direct contact channels "
                    f"create uncertainty requiring preliminary research before outreach."
                )
            return (
                f"{org} is in the qualification phase ({score}/100); additional discovery is recommended "
                f"to clarify specific commercial drug procurement interest."
            )
        else:
            return (
                f"{org} currently displays low conversion likelihood ({score}/100) due to limited commercial relevance "
                f"or unverified institutional scale."
            )

    @classmethod
    def _build_sales_focus(
        cls,
        lead: LeadRecord,
        category: ConversionCategory,
        loss_risk: LossRiskLevel,
    ) -> str:
        if not lead.business_phone and not lead.business_email:
            return "Identify and verify procurement or formulary decision-maker contact details."
        if not lead.assignment or not lead.assignment.assigned:
            return "Conduct manual territory review to assign an appropriate representative."
        if category == ConversionCategory.LIKELY_TO_CONVERT:
            return "Initiate direct executive briefing and request formulary submission review."
        elif category == ConversionCategory.POTENTIAL_OPPORTUNITY:
            return "Deliver specialized clinical dossier and qualify active therapeutic pipeline demand."
        elif category == ConversionCategory.UNCERTAIN:
            return "Conduct exploratory phone/email discovery to identify specific department requirements."
        else:
            return "Monitor profile; deprioritize active outreach until commercial expansion occurs."
