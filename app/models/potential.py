"""Data models for AI Agent 3: Lead Potential & Network Intelligence."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class PriorityLevel(str, Enum):
    """Business priority assignment for a lead."""
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class NetworkRelationshipType(str, Enum):
    """Categorization of relationships discovered in network intelligence."""
    PHARMA_PARTNER = "Pharma Partner"
    RESEARCH_COLLABORATOR = "Research Collaborator"
    PARENT_ORGANIZATION = "Parent Organization"
    SUBSIDIARY = "Subsidiary"
    HOSPITAL_NETWORK = "Hospital/Lab Network"
    ACADEMIC_AFFILIATE = "Academic Affiliate"
    DISTRIBUTOR_SUPPLIER = "Distributor/Supplier"
    CROSS_LEAD_CONNECTION = "Cross-Lead Connection"
    INTERNAL_BRANCH = "Internal Branch / Location"
    OTHER = "Other"


class NetworkConnection(BaseModel):
    """A publicly verifiable or inferred organizational connection."""
    entity_name: str = Field(..., description="Name of the connected partner, network, parent, or institution")
    relationship_type: NetworkRelationshipType = Field(
        default=NetworkRelationshipType.OTHER,
        description="Type of connection or partnership"
    )
    description: Optional[str] = Field(
        default=None,
        description="Description of the business or clinical relationship"
    )
    verified: bool = Field(
        default=False,
        description="True if explicitly verified by public web evidence; False if inferred"
    )
    evidence: str = Field(..., description="Sentence or excerpt showing how this connection was identified")
    evidence_url: Optional[str] = Field(
        default=None,
        description="Public URL or source link where the connection was observed"
    )


class LeadPotential(BaseModel):
    """Comprehensive business potential and network intelligence analysis."""
    overall_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Combined overall opportunity score (0 to 100)"
    )
    priority: PriorityLevel = Field(
        ...,
        description="Strategic business priority: High, Medium, or Low"
    )
    direct_potential_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Direct business opportunity score based on scale, services, and demand (0 to 100)"
    )
    network_potential_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Network multiplier score based on affiliations, groups, and partnership reach (0 to 100)"
    )
    confidence_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence in available data and assessment reliability (0.0 to 1.0)"
    )
    positive_signals: List[str] = Field(
        default_factory=list,
        description="Observed growth, capability, specialization, or demand factors"
    )
    risk_signals: List[str] = Field(
        default_factory=list,
        description="Limiting factors, unclear authority, missing contact info, or niche mismatch"
    )
    network_connections: List[NetworkConnection] = Field(
        default_factory=list,
        description="Discovered affiliations, partner hospitals, parent networks, and academic links"
    )
    value_summary: str = Field(
        ...,
        description="Concise executive summary of why this lead holds business potential"
    )
    identified_opportunities: List[str] = Field(
        default_factory=list,
        description="Specific commercial, research, or supply opportunities identified"
    )
    network_impact_assessment: str = Field(
        ...,
        description="How engaging this lead can open secondary business doors or ecosystem access"
    )
    missing_information: List[str] = Field(
        default_factory=list,
        description="Gaps in public data that would sharpen the assessment"
    )
    score_breakdown: Optional[str] = Field(
        default=None,
        description="Transparent mathematical breakdown of how Direct and Network Potential combined into Overall Score"
    )
    confidence_basis: Optional[str] = Field(
        default=None,
        description="Objective basis for calibrated data confidence score"
    )
    analysis_source: str = Field(
        default="LLM",
        description="Source of analysis: 'LLM' (Groq AI) or 'Fallback' (Rule-based Heuristic)"
    )
    recommended_approach: str = Field(
        ...,
        description="Actionable guidance on how a pharmaceutical or life-sciences team should engage"
    )
