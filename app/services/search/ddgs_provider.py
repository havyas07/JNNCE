import logging
import time
from typing import List, Optional
from urllib.parse import urlparse

from app.models.lead import DiscoverySource
from app.services.search.base import BaseSearchProvider

logger = logging.getLogger(__name__)


class DDGSSearchProvider(BaseSearchProvider):
    """
    Free web search provider using the maintained DuckDuckGo Search (DDGS) library.
    Requires no API key. Gracefully handles rate limiting, timeouts, and empty results.
    """

    def __init__(self, timeout: float = 10.0, max_retries: int = 1, client=None):
        self.timeout = timeout
        self.max_retries = max_retries
        self._client = client
        self.last_diagnostic: Optional[str] = None
        self.last_error: Optional[str] = None
        self.is_search_exhausted: bool = False

    def _create_client(self):
        """Returns the configured client or creates a new DDGS client instance."""
        if self._client is not None:
            return self._client
        from ddgs import DDGS
        return DDGS(timeout=self.timeout)

    def search(
        self,
        query: str,
        max_results: int = 5,
        context: Optional[str] = None,
    ) -> List[DiscoverySource]:
        self.last_diagnostic = None
        self.last_error = None

        if getattr(self, "is_search_exhausted", False):
            logger.debug("Skipping DDGS search: search backend marked exhausted/timed-out for this run.")
            return []

        clean_query = query.strip()
        if not clean_query:
            return []

        logger.info(
            "Executing DDGS web search | query='%s' | max_results=%d | context='%s'",
            clean_query,
            max_results,
            context or "Lead discovery",
        )

        try:
            from ddgs import DDGS
            from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException
        except ImportError:
            try:
                from duckduckgo_search import DDGS
                from duckduckgo_search.exceptions import (
                    DuckDuckGoSearchException as DDGSException,
                    RatelimitException,
                    TimeoutException,
                )
            except ImportError as e:
                self.last_error = f"DDGS library not installed: {e}"
                logger.error("DDGS import error: %s", self.last_error)
                return []

        # Attempt search with fallback backends ('auto' -> 'html')
        backends_to_try = ["auto", "html"]
        raw_items = []
        last_exc = None

        for backend in backends_to_try:
            try:
                client = self._create_client()
                raw_items = list(client.text(clean_query, max_results=max_results, backend=backend))
                if raw_items:
                    break
            except RatelimitException as e:
                self.last_diagnostic = f"DDGS rate limit reached: {e}"
                self.last_error = "DuckDuckGo search rate limited. Throttling active."
                self.is_search_exhausted = True
                logger.warning("DDGS rate limit for query '%s': %s", clean_query, e)
                # Respect provider limits: do not hammer if rate-limited
                return []
            except TimeoutException as e:
                last_exc = e
                self.last_diagnostic = f"DDGS search timed out (backend={backend}): {e}"
                self.last_error = "DuckDuckGo search service timed out. Halting failing search operations."
                self.is_search_exhausted = True
                logger.warning("DDGS timeout on query '%s' with backend '%s': %s", clean_query, backend, e)
                # Fail gracefully on timeout: do not hammer further backends or queries in this run
                return []
            except DDGSException as e:
                err_str = str(e)
                if "No results found" in err_str:
                    logger.info("DDGS returned no results for query '%s'", clean_query)
                    return []
                last_exc = e
                self.last_diagnostic = f"DDGS query error (backend={backend}): {err_str}"
                logger.warning("DDGS exception on query '%s': %s", clean_query, err_str)
                continue
            except Exception as e:
                last_exc = e
                self.last_diagnostic = f"DDGS unexpected error: {type(e).__name__} - {str(e)[:100]}"
                logger.error("DDGS unexpected failure on query '%s': %s", clean_query, e)
                break

        if not raw_items and last_exc:
            self.last_error = f"DDGS search failed: {type(last_exc).__name__} - {str(last_exc)[:100]}"

        # Parse and sanitize discovered sources
        sources: List[DiscoverySource] = []
        seen_urls = set()

        for item in raw_items:
            title = (item.get("title") or "").strip()
            href = (item.get("href") or "").strip()
            snippet = (item.get("body") or "").strip()

            if not href or not title:
                continue

            if not self._is_valid_candidate_url(href):
                continue

            normalized = href.lower().rstrip("/")
            if normalized in seen_urls:
                continue

            seen_urls.add(normalized)
            sources.append(
                DiscoverySource(
                    query=clean_query,
                    title=title,
                    url=href,
                    snippet=snippet or f"Discovered via DuckDuckGo: {title}",
                    context=f"DDGS Web Search ({context or 'Autonomous'})",
                )
            )
            if len(sources) >= max_results:
                break

        logger.info(
            "DDGS search completed | query='%s' | raw_results=%d | valid_sources_extracted=%d",
            clean_query,
            len(raw_items),
            len(sources),
        )

        return sources

    def _is_valid_candidate_url(self, url: str) -> bool:
        """Validates that a URL is a well-formed public HTTP/HTTPS URL."""
        try:
            parsed = urlparse(url)
            if parsed.scheme.lower() not in ("http", "https"):
                return False
            hostname = parsed.hostname
            if not hostname or "." not in hostname:
                return False
            # Block obvious local or private references
            if hostname.lower() in ("localhost", "127.0.0.1", "::1"):
                return False
            return True
        except Exception:
            return False
