import json
import logging
from typing import List, Optional
from urllib.parse import urlparse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.models.lead import DiscoverySource
from app.services.search.base import BaseSearchProvider

logger = logging.getLogger(__name__)

# Fallback sequence of Gemini models to handle transient 429 rate limits and 503 high-demand states
FALLBACK_MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3.7-flash",
]


class GroundedWebSource(BaseModel):
    """Schema for structured organization source discovered via Gemini."""
    title: str = Field(description="Official name of the organization")
    url: str = Field(description="Official public website URL of the organization")
    snippet: Optional[str] = Field(default=None, description="Brief description of the organization and services")


class GroundedWebSourceList(BaseModel):
    """Schema for a collection of discovered web sources."""
    sources: List[GroundedWebSource] = Field(default_factory=list)


class GeminiGroundingSearchProvider(BaseSearchProvider):
    """
    Discovers legitimate life-sciences organizations using Gemini's native Google Search
    grounding when enabled/available, with automated failover to Gemini AI Web Discovery.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        grounding_enabled: Optional[bool] = None,
    ):
        settings = get_settings()
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.grounding_enabled = (
            grounding_enabled if grounding_enabled is not None else settings.gemini_search_grounding
        )
        self.last_diagnostic: Optional[str] = None
        self.last_error: Optional[str] = None

    def search(
        self,
        query: str,
        max_results: int = 5,
        context: Optional[str] = None,
    ) -> List[DiscoverySource]:
        self.last_diagnostic = None
        self.last_error = None

        logger.info(
            "Search initiated | provider=GeminiGroundingSearchProvider | model=%s | query='%s' | grounding_enabled=%s",
            self.model,
            query,
            self.grounding_enabled,
        )

        if not self.api_key:
            self.last_error = "Gemini API key is not configured"
            logger.warning("Search skipped: %s", self.last_error)
            return []

        try:
            from google import genai
            client = genai.Client(api_key=self.api_key)
        except Exception as e:
            self.last_error = f"Failed to initialize Gemini client: {e}"
            logger.error("Search failure: %s", self.last_error)
            return []

        # -------------------------------------------------------------
        # Phase 1: Native Google Search Grounding Tool
        # -------------------------------------------------------------
        if self.grounding_enabled:
            sources = self._attempt_google_search_grounding(
                client=client,
                query=query,
                max_results=max_results,
                context=context,
            )
            if sources:
                logger.info(
                    "Google Search Grounding succeeded | query='%s' | extracted_urls=%d",
                    query,
                    len(sources),
                )
                return sources

        # -------------------------------------------------------------
        # Phase 2: Gemini AI Web Discovery Fallback
        # (Activated when grounding tool is disabled, unavailable, or encounters quota/429 limits)
        # -------------------------------------------------------------
        logger.info(
            "Executing Gemini AI Web Discovery fallback | model=%s | query='%s'",
            self.model,
            query,
        )
        return self._attempt_ai_web_discovery(
            client=client,
            query=query,
            max_results=max_results,
            context=context,
        )

    def _attempt_google_search_grounding(
        self,
        client,
        query: str,
        max_results: int,
        context: Optional[str],
    ) -> List[DiscoverySource]:
        """Attempts native Google Search tool grounding via Gemini."""
        from google.genai import types

        prompt = (
            f"Find real, official websites of organizations matching the following pharmaceutical, "
            f"healthcare, or life-sciences search query: '{query}'.\n"
            f"Focus on official homepages of hospitals, pathology labs, clinics, distributors, or research centers.\n"
            f"Context: {context or 'Lead discovery'}"
        )

        try:
            response = client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                    temperature=0.1,
                ),
            )

            has_grounding = False
            chunk_count = 0
            sources: List[DiscoverySource] = []
            seen_urls = set()

            if response.candidates:
                candidate = response.candidates[0]
                grounding_meta = getattr(candidate, "grounding_metadata", None)
                if grounding_meta:
                    has_grounding = True
                    chunks = getattr(grounding_meta, "grounding_chunks", []) or []
                    chunk_count = len(chunks)
                    for chunk in chunks:
                        web = getattr(chunk, "web", None)
                        if web:
                            uri = getattr(web, "uri", None)
                            title = getattr(web, "title", None) or "Web Source"
                            if uri and self._is_valid_candidate_url(uri) and uri not in seen_urls:
                                seen_urls.add(uri)
                                sources.append(
                                    DiscoverySource(
                                        query=query,
                                        title=title,
                                        url=uri,
                                        snippet=f"Grounded via Google Search: {title}",
                                        context=f"Google Search Grounding ({context or 'Lead discovery'})",
                                    )
                                )
                                if len(sources) >= max_results:
                                    break

            logger.info(
                "Grounding response received | has_grounding_metadata=%s | chunks_returned=%d | urls_extracted=%d",
                has_grounding,
                chunk_count,
                len(sources),
            )
            return sources

        except Exception as e:
            err_msg = str(e)
            self.last_diagnostic = f"Google Search Grounding unavailable: {type(e).__name__} - {err_msg[:120]}"
            logger.warning(
                "Google Search Grounding tool call failed | query='%s' | reason=%s | falling back to AI Web Discovery",
                query,
                self.last_diagnostic,
            )
            return []

    def _attempt_ai_web_discovery(
        self,
        client,
        query: str,
        max_results: int,
        context: Optional[str],
    ) -> List[DiscoverySource]:
        """
        Discovers official organization websites using structured Gemini AI knowledge extraction
        with automated model failover if rate limits or high-demand errors occur.
        """
        prompt = (
            f"You are a specialized life sciences research intelligence tool.\n"
            f"Find official, legitimate organizations matching this search query: '{query}'.\n"
            f"Context: {context or 'Lead discovery'}\n\n"
            f"Requirements:\n"
            f"1. Identify real operating organizations (e.g. hospitals, pharma distributors, pathology labs, manufacturers).\n"
            f"2. Provide their official public website homepages (e.g. https://www.example.com).\n"
            f"3. Do NOT invent fictional domains. Only provide verified, publicly known organizations.\n"
            f"4. Provide a concise factual snippet describing their core operations."
        )

        # Build model candidate list starting with configured model, followed by fallbacks
        models_to_try = [self.model]
        for m in FALLBACK_MODELS:
            if m not in models_to_try:
                models_to_try.append(m)

        last_exc = None
        for candidate_model in models_to_try:
            try:
                response = client.models.generate_content(
                    model=candidate_model,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_schema": GroundedWebSourceList,
                        "temperature": 0.1,
                    },
                )

                raw_text = response.text or "{}"
                parsed = json.loads(raw_text)
                raw_sources = parsed.get("sources", [])

                sources: List[DiscoverySource] = []
                seen_urls = set()

                for item in raw_sources:
                    title = item.get("title", "").strip()
                    url = item.get("url", "").strip()
                    snippet = item.get("snippet", "").strip()

                    if not url or not title:
                        continue

                    # Ensure URL has scheme
                    if not url.startswith(("http://", "https://")):
                        url = f"https://{url}"

                    if self._is_valid_candidate_url(url) and url not in seen_urls:
                        seen_urls.add(url)
                        sources.append(
                            DiscoverySource(
                                query=query,
                                title=title,
                                url=url,
                                snippet=snippet or f"Discovered organization: {title}",
                                context=f"Gemini Web Discovery via {candidate_model} ({context or 'Autonomous'})",
                            )
                        )
                        if len(sources) >= max_results:
                            break

                logger.info(
                    "Gemini AI Web Discovery completed | model=%s | query='%s' | urls_extracted=%d",
                    candidate_model,
                    query,
                    len(sources),
                )
                if sources:
                    return sources

            except Exception as e:
                last_exc = e
                logger.warning(
                    "Gemini AI Web Discovery attempt failed on model %s: %s - %s",
                    candidate_model,
                    type(e).__name__,
                    str(e)[:100],
                )
                continue

        # If all candidate models failed
        if last_exc:
            self.last_error = f"Gemini AI Web Discovery failed across all models: {type(last_exc).__name__} - {str(last_exc)[:150]}"
            logger.error("Search execution failure: %s", self.last_error)

        return []

    def _is_valid_candidate_url(self, url: str) -> bool:
        """Validates that a discovered URL has a well-formed scheme and hostname."""
        try:
            parsed = urlparse(url)
            if parsed.scheme.lower() not in ("http", "https"):
                return False
            hostname = parsed.hostname
            if not hostname or "." not in hostname:
                return False
            # Block internal/localhost hostnames
            if hostname.lower() in ("localhost", "127.0.0.1", "::1"):
                return False
            return True
        except Exception:
            return False
