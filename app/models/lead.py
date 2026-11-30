from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, HttpUrl

from app.models.action import ActionRecommendation, InteractionHistory
from app.models.assignment import LeadAssignment
from app.models.classification import LeadClassification
from app.models.potential import LeadPotential
from app.models.prediction import OpportunityPrediction


class DiscoverySource(BaseModel):
    """Represents a discovered web source or search result."""

    query: str = Field(description="Search query that surfaced this source")
    title: str = Field(description="Page or source title")
    url: str = Field(description="Full source URL")
    snippet: Optional[str] = Field(default=None, description="Snippet or brief description")
    context: Optional[str] = Field(default=None, description="Discovery context or stage")
    discovered_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when the source was discovered",
    )


class LeadRecord(BaseModel):
    """Structured lead record extracted from discovered web sources."""

    organization_name: str = Field(description="Official name of the organization")
    organization_type: str = Field(
        description="Type (e.g. Hospital, Pathology Lab, Clinic, Pharma Distributor, Research Institute, Biotech)"
    )
    description: Optional[str] = Field(default=None, description="Overview of the organization")
    website: Optional[str] = Field(default=None, description="Primary website URL")

    # Contacts
    public_contact_person: Optional[str] = Field(default=None, description="Key contact person or leader")
    designation: Optional[str] = Field(default=None, description="Designation / job title")
    business_email: Optional[str] = Field(default=None, description="Public business email")
    business_phone: Optional[str] = Field(default=None, description="Public business phone number")

    # Location
    address: Optional[str] = Field(default=None, description="Physical street address or campus")
    city: Optional[str] = Field(default=None, description="City")
    state: Optional[str] = Field(default=None, description="State or province")
    country: Optional[str] = Field(default=None, description="Country")

    # Life Sciences capabilities
    services: List[str] = Field(default_factory=list, description="Services offered (e.g. Clinical trials, Diagnostics)")
    departments: List[str] = Field(default_factory=list, description="Relevant medical or scientific departments")
    products_or_technologies: List[str] = Field(
        default_factory=list, description="Products, platforms, or equipment"
    )

    # Relevance & Evidence
    pharmaceutical_relevance: str = Field(
        default="Medium",
        description="Relevance classification (High, Medium, Low) for pharma partnerships/sales",
    )
    relevance_summary: str = Field(
        default="",
        description="Explanation of why this organization is relevant to pharmaceutical and life sciences",
    )
    source_urls: List[str] = Field(
        default_factory=list, description="URLs where the lead data was verified and extracted"
    )
    collection_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Timestamp when this lead was collected",
    )

    # Agent 2: Understanding & Classification
    classification: Optional[LeadClassification] = Field(
        default=None,
        description="AI Agent 2 entity classification analysis, confidence, and evidence",
    )

    # Agent 3: Lead Potential & Network Intelligence
    potential: Optional[LeadPotential] = Field(
        default=None,
        description="AI Agent 3 business potential, priority score, and network intelligence",
    )

    # Agent 4: Lead Assignment & Sales Representative Matching
    assignment: Optional[LeadAssignment] = Field(
        default=None,
        description="Agent 4 recommended sales representative assignment and match scoring",
    )

    # Agent 5: Next Best Action Recommendation
    next_action: Optional[ActionRecommendation] = Field(
        default=None,
        description="Agent 5 recommended next best action for outreach and engagement",
    )

    # Agent 6: Business Opportunity & Conversion Prediction
    opportunity_prediction: Optional[OpportunityPrediction] = Field(
        default=None,
        description="Agent 6 commercial conversion likelihood and deal loss risk prediction",
    )

    # Optional Interaction / CRM History (for Follow Up decisions)
    interaction_history: Optional[InteractionHistory] = Field(
        default=None,
        description="Optional recorded interaction history (only present when actual contact occurred)",
    )

    # Data Quality
    data_completeness_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Completeness ratio (0.0 to 1.0) based on availability of key contact and business fields",
    )
    completeness_breakdown: Dict[str, bool] = Field(
        default_factory=dict,
        description="Detailed flag for each tracked field",
    )

    def calculate_completeness(self) -> float:
        """Compute the completeness score based on key profile fields."""
        checks = {
            "name": bool(self.organization_name and self.organization_name.strip()),
            "type": bool(self.organization_type and self.organization_type.strip()),
            "website": bool(self.website and self.website.strip()),
            "email": bool(self.business_email and self.business_email.strip()),
            "phone": bool(self.business_phone and self.business_phone.strip()),
            "address_or_city": bool((self.address and self.address.strip()) or (self.city and self.city.strip())),
            "services_or_products": bool(self.services or self.products_or_technologies),
            "relevance": bool(self.relevance_summary and self.relevance_summary.strip()),
        }
        self.completeness_breakdown = checks
        score = sum(1.0 for val in checks.values() if val) / len(checks)
        self.data_completeness_score = round(score, 2)
        return self.data_completeness_score
