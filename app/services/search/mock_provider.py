from typing import List, Optional
from app.models.lead import DiscoverySource
from app.services.search.base import BaseSearchProvider


class MockSearchProvider(BaseSearchProvider):
    """
    Mock search provider for testing and deterministic local verification
    without requiring internet connectivity or live API keys.
    """

    def __init__(self, predefined_results: Optional[List[DiscoverySource]] = None):
        self.predefined_results = predefined_results

    def search(
        self,
        query: str,
        max_results: int = 5,
        context: Optional[str] = None,
    ) -> List[DiscoverySource]:
        if self.predefined_results is not None:
            return self.predefined_results[:max_results]

        # Generate realistic default mock sources based on query
        mock_sources = [
            DiscoverySource(
                query=query,
                title="Metro Health Oncology & Clinical Research Hospital",
                url="https://www.metrohealth-oncology.org",
                snippet="Leading tertiary hospital and cancer research center conducting phase I-III oncology clinical trials.",
                context=context,
            ),
            DiscoverySource(
                query=query,
                title="Apex Molecular & Pathology Diagnostic Laboratories",
                url="https://www.apexmolecularlabs.com",
                snippet="CAP and ISO 15189 accredited molecular diagnostics laboratory serving pharmaceutical clinical studies.",
                context=context,
            ),
            DiscoverySource(
                query=query,
                title="BioCare Pharma Cold Chain Distributors",
                url="https://www.biocaredistributors.com",
                snippet="National GDP-certified cold chain distributor for biologics, vaccines, and pharmaceutical therapies.",
                context=context,
            ),
        ]
        return mock_sources[:max_results]
