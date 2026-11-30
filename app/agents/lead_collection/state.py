import time
from typing import Any, Dict, List, Optional
from typing_extensions import TypedDict

from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import AutonomousDiscoveryRequest, UrlScrapeRequest


class LeadCollectionState(TypedDict):
    """Execution state passed through the LangGraph lead collection workflow."""

    mode: str  # "autonomous" or "url_scraping"
    discovery_request: Optional[AutonomousDiscoveryRequest]
    url_request: Optional[UrlScrapeRequest]

    # Search & Discovery
    generated_queries: List[str]
    executed_queries: List[str]
    discovered_sources: List[DiscoverySource]
    candidate_domains: List[str]
    crawled_domains: List[str]

    # Output Leads & Quality
    leads: List[LeadRecord]
    errors: List[str]
    notes: List[str]

    # Iteration & Budget Controls
    search_iteration: int
    max_search_iterations: int
    target_lead_count: int
    total_pages_crawled: int
    start_time: float
