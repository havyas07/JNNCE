import logging
from typing import List, Optional, Set
from app.config import get_settings
from app.models.lead import DiscoverySource
from app.services.search.base import BaseSearchProvider
from app.services.search.ddgs_provider import DDGSSearchProvider
from app.services.search.gemini_grounding import GeminiGroundingSearchProvider
from app.services.search.mock_provider import MockSearchProvider

logger = logging.getLogger(__name__)


class SearchService:
    """Coordinates search operations, deduplication, diagnostic logging, and provider selection."""

    def __init__(self, provider: Optional[BaseSearchProvider] = None):
        if provider:
            self.provider = provider
        else:
            settings = get_settings()
            provider_type = (settings.search_provider or "ddgs").lower().strip()

            if provider_type == "ddgs":
                self.provider = DDGSSearchProvider()
            elif provider_type == "gemini" and settings.gemini_api_key:
                self.provider = GeminiGroundingSearchProvider()
            elif provider_type == "mock":
                self.provider = MockSearchProvider()
            else:
                # Default free search via DDGS
                self.provider = DDGSSearchProvider()

        self.executed_queries: List[str] = []
        self.failed_queries: List[str] = []
        self._seen_urls: Set[str] = set()
        self.diagnostic_messages: List[str] = []
        self.diagnostic_errors: List[str] = []

    def search(
        self,
        query: str,
        max_results: int = 5,
        context: Optional[str] = None,
    ) -> List[DiscoverySource]:
        """
        Executes a search, tracks the query, captures diagnostic info,
        and filters out already seen URLs.
        """
        clean_query = query.strip()
        if not clean_query:
            return []

        if getattr(self.provider, "is_search_exhausted", None) is True:
            logger.debug("Search service skipping query '%s': provider marked exhausted/timed-out.", clean_query)
            return []

        self.executed_queries.append(clean_query)
        provider_name = self.provider.__class__.__name__

        logger.info(
            "Executing search query | provider=%s | query='%s' | max_results=%d",
            provider_name,
            clean_query,
            max_results,
        )

        results = self.provider.search(clean_query, max_results=max_results, context=context)

        # Collect diagnostics from provider if present
        provider_diagnostic = getattr(self.provider, "last_diagnostic", None)
        if provider_diagnostic and provider_diagnostic not in self.diagnostic_messages:
            self.diagnostic_messages.append(provider_diagnostic)

        provider_error = getattr(self.provider, "last_error", None)
        if provider_error:
            if provider_error not in self.diagnostic_errors:
                self.diagnostic_errors.append(provider_error)
            if not results and clean_query not in self.failed_queries:
                self.failed_queries.append(clean_query)

        unique_sources: List[DiscoverySource] = []
        for src in results:
            normalized_url = src.url.lower().rstrip("/")
            if normalized_url not in self._seen_urls:
                self._seen_urls.add(normalized_url)
                unique_sources.append(src)

        logger.info(
            "Search query completed | query='%s' | raw_results=%d | unique_new_sources=%d",
            clean_query,
            len(results),
            len(unique_sources),
        )

        return unique_sources
