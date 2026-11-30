from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, HttpUrl
from app.models.lead import DiscoverySource, LeadRecord


class AutonomousDiscoveryRequest(BaseModel):
    """Input criteria for autonomous lead discovery."""

    organization_type: Optional[str] = Field(
        default=None,
        description="Target organization type (e.g. 'Pathology Laboratories', 'Tertiary Hospitals', 'Clinical Trial Centers', 'Pharma Distributors')",
        examples=["Pathology Laboratories", "Cancer Research Hospitals", "Pharma Cold Chain Distributors"],
    )
    location: Optional[str] = Field(
        default=None,
        description="Target geographic location, city, state, or country",
        examples=["Boston, MA", "Germany", "Mumbai, India", "California, USA"],
    )
    industry: Optional[str] = Field(
        default="Pharmaceutical & Life Sciences",
        description="Industry or sub-sector focus",
    )
    keywords: List[str] = Field(
        default_factory=list,
        description="Specific keywords to guide query generation (e.g. ['genomics', 'oncology', 'ISO 15189'])",
    )
    product_service_interest: Optional[str] = Field(
        default=None,
        description="Specific product, therapy area, or service focus",
        examples=["Immunology biosimilars", "Phase II trial execution", "Molecular diagnostics"],
    )
    desired_number_of_leads: int = Field(
        default=5,
        ge=1,
        le=25,
        description="Desired number of relevant lead records to discover",
    )


class UrlScrapeRequest(BaseModel):
    """Input request for targeted URL scraping and exploration."""

    url: str = Field(
        description="Target organization website URL to crawl and extract lead information from",
        examples=["https://www.mayoclinic.org", "https://www.questdiagnostics.com"],
    )
    max_pages: int = Field(
        default=5,
        ge=1,
        le=15,
        description="Maximum number of relevant internal pages to crawl within this domain",
    )
    focus_areas: List[str] = Field(
        default_factory=list,
        description="Optional focus areas (e.g. ['departments', 'clinical trials', 'leadership'])",
    )


class CollectionSummary(BaseModel):
    """Execution metrics and summary for a lead collection session."""

    mode: str = Field(description="Collection mode: 'autonomous' or 'url_scraping'")
    total_sources_discovered: int = Field(default=0, description="Total web sources surfaced from search")
    websites_explored: int = Field(default=0, description="Number of distinct website domains crawled")
    pages_crawled: int = Field(default=0, description="Total web pages fetched and parsed")
    leads_collected: int = Field(default=0, description="Number of structured lead records created")
    search_queries_used: List[str] = Field(default_factory=list, description="Search queries executed")
    execution_time_seconds: float = Field(default=0.0, description="Wall-clock time in seconds")
    notes: List[str] = Field(default_factory=list, description="Audit observations and notes")


class LeadCollectionResponse(BaseModel):
    """Unified API response for lead discovery and scraping runs."""

    success: bool = Field(description="True if the execution completed successfully")
    status: str = Field(default="completed", description="Execution status: 'completed', 'degraded', or 'failed'")
    summary: CollectionSummary = Field(description="Run summary and statistics")
    leads: List[LeadRecord] = Field(default_factory=list, description="Collected structured lead records")
    sources: List[DiscoverySource] = Field(default_factory=list, description="Discovered source links and context")
    errors: List[str] = Field(default_factory=list, description="Non-fatal warnings or error messages")


class ProviderStatusResponse(BaseModel):
    """Health and capability report of LLM and search integrations."""

    status: str = Field(default="healthy", description="Service status")
    groq_configured: bool = Field(default=False, description="True if GROQ_API_KEY is configured")
    groq_model: str = Field(default="openai/gpt-oss-120b", description="Configured primary Groq model")
    groq_fallback_model: str = Field(default="openai/gpt-oss-20b", description="Configured fallback Groq model")
    active_llm_provider: str = Field(default="groq", description="Active LLM provider for the agent")
    gemini_configured: bool = Field(default=False, description="True if GEMINI_API_KEY is present")
    gemini_model: str = Field(default="gemini-3.5-flash", description="Configured Gemini model")
    gemini_search_grounding: bool = Field(default=False, description="Whether Gemini native search grounding is enabled")
    search_provider: str = Field(default="ddgs", description="Configured web search provider")
    ssrf_protection_enabled: bool = Field(description="Whether SSRF prevention guard is active")
    supported_modes: List[str] = Field(
        default_factory=lambda: ["autonomous_discovery", "url_scraping"],
        description="Supported collection modes",
    )
