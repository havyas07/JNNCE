"""Data models for Business Opportunity & Conversion Prediction (Agent 6)."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class ConversionCategory(str, Enum):
    LIKELY_TO_CONVERT = "Likely to Convert"
    POTENTIAL_OPPORTUNITY = "Potential Opportunity"
    UNCERTAIN = "Uncertain"
    UNLIKELY_TO_CONVERT = "Unlikely to Convert"


class LossRiskLevel(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class OpportunityPrediction(BaseModel):
    """
    Agent 6 commercial conversion prediction and deal loss risk evaluation.
    Synthesizes signals across Agents 1–5 into an actionable commercial forecast.
    """

    conversion_score: int = Field(
        ge=0,
        le=100,
        description="Deterministic conversion readiness score (0-100) reflecting commercial feasibility and near-term adoption likelihood",
    )

    @property
    def conversion_likelihood_score(self) -> int:
        """Alias for conversion_score."""
        return self.conversion_score
    conversion_category: ConversionCategory = Field(
        description="Commercial conversion readiness tier: Likely to Convert, Potential Opportunity, Uncertain, Unlikely to Convert",
    )
    loss_risk: LossRiskLevel = Field(
        description="Risk of losing deal momentum or unproductive sales engagement: Low, Medium, High",
    )
    confidence: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Confidence in prediction based on source and data completeness (0.0 to 1.0)",
    )
    positive_factors: List[str] = Field(
        default_factory=list,
        description="Key supporting conversion catalysts (maximum 3)",
    )
    risk_factors: List[str] = Field(
        default_factory=list,
        description="Key commercial friction or loss risk factors (maximum 3)",
    )
    explanation: str = Field(
        description="Clear, business-oriented explanation for sales reps describing deal viability and next steps (1-2 sentences)",
    )
    recommended_sales_focus: str = Field(
        description="Recommended tactical focus for the sales representative (e.g. formulary committee engagement, contact discovery)",
    )
    missing_information: List[str] = Field(
        default_factory=list,
        description="Key missing data points affecting conversion predictability",
    )
    score_breakdown: Optional[str] = Field(
        default=None,
        description="Inspectable breakdown of weighted scoring factors",
    )
