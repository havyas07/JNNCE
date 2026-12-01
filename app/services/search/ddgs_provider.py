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
        self._consecutive_timeouts: int = 0
        self._max_consecutive_timeouts: int = 3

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

        # Attempt search with resilient supported backends (yahoo first, then ddg/startpage/brave, then auto)
        backends_to_try = ["yahoo", "duckduckgo,startpage,brave", "auto"]
        raw_items = []
        last_exc = None
        used_backend = None

        for idx, backend in enumerate(backends_to_try):
            try:
                logger.info(
                    "Search query started | query='%s' | backend='%s'",
                    clean_query,
                    backend,
                )
                client = self._create_client()
                raw_items = list(client.text(clean_query, max_results=max_results, backend=backend))
                if raw_items:
                    used_backend = backend
                    self._consecutive_timeouts = 0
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
                logger.warning(
                    "Search query timeout | query='%s' | backend='%s' | error=%s",
                    clean_query,
                    backend,
                    str(e)[:120],
                )
                if idx < len(backends_to_try) - 1:
                    time.sleep(0.5)
                continue
            except DDGSException as e:
                err_str = str(e)
                if "No results found" in err_str:
                    logger.info("DDGS returned no results for query '%s' (backend='%s'), trying next backend", clean_query, backend)
                    self._consecutive_timeouts = 0
                    continue
                last_exc = e
                self.last_diagnostic = f"DDGS query error (backend={backend}): {err_str}"
                logger.warning("DDGS exception on query '%s' (backend='%s'): %s", clean_query, backend, err_str[:120])
                continue
            except Exception as e:
                last_exc = e
                self.last_diagnostic = f"DDGS unexpected error: {type(e).__name__} - {str(e)[:100]}"
                logger.error("DDGS unexpected failure on query '%s': %s", clean_query, e)
                break

        if not raw_items and last_exc:
            self.last_error = f"DDGS search failed: {type(last_exc).__name__} - {str(last_exc)[:100]}"
            if isinstance(last_exc, TimeoutException):
                self._consecutive_timeouts += 1
                if self._consecutive_timeouts >= self._max_consecutive_timeouts:
                    self.is_search_exhausted = True
                    logger.warning(
                        "Search backend marked exhausted after %d consecutive query timeouts.",
                        self._consecutive_timeouts,
                    )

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
            "Search query success | query='%s' | backend='%s' | raw_results=%d | valid_sources_extracted=%d",
            clean_query,
            used_backend or "none",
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
