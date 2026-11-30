from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class EntityType(str, Enum):
    """Supported entity categories for Agent 2 Lead Understanding & Classification."""
    HOSPITAL = "Hospital"
    DOCTOR = "Doctor"
    CLINIC = "Clinic"
    DIAGNOSTIC_LABORATORY = "Diagnostic Laboratory"
    PHARMACY = "Pharmacy"
    DISTRIBUTOR = "Distributor"
    WHOLESALER = "Wholesaler"
    PHARMACEUTICAL_COMPANY = "Pharmaceutical Company"
    RESEARCH_INSTITUTION_CRO = "Research Institution/CRO"
    MEDICAL_COLLEGE = "Medical College"
    OTHER = "Other"
    UNKNOWN = "Unknown"


class LeadClassification(BaseModel):
    """Classification record output by Agent 2: Lead Understanding & Classification."""

    entity_type: EntityType = Field(
        description="High-level entity type classified from available evidence"
    )
    entity_subtype: str = Field(
        default="",
        description="Specific entity sub-type (e.g. 'Multi-Specialty Tertiary Care Hospital', 'Active Pharmaceutical Ingredient (API) Manufacturer', 'Retail Pharmacy Chain')"
    )
    confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Classification confidence score between 0.0 and 1.0"
    )
    reason: str = Field(
        default="",
        description="Concise rationale explaining why this entity was classified into this category"
    )
    evidence: List[str] = Field(
        default_factory=list,
        description="Specific factual excerpts and evidence from the lead's name, services, departments, and description"
    )
