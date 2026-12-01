import logging
import time
from typing import Dict, List, Optional
from urllib.parse import urlparse

from langgraph.graph import END, START, StateGraph

from app.agents.lead_assignment import LeadAssignmentAgent
from app.agents.lead_collection.state import LeadCollectionState
from app.agents.lead_potential import LeadPotentialAgent
from app.agents.lead_understanding import LeadUnderstandingAgent
from app.agents.next_action import NextActionAgent
from app.agents.opportunity_prediction import OpportunityPredictionAgent
from app.config import get_settings
from app.models.lead import DiscoverySource, LeadRecord
from app.models.requests import (
    AutonomousDiscoveryRequest,
    CollectionSummary,
    LeadCollectionResponse,
    UrlScrapeRequest,
)
from app.services.llm import LLMService
from app.services.search import SearchService
from app.tools.crawler import WebsiteCrawler
from app.tools.data_validator import DataValidationTool

logger = logging.getLogger(__name__)


class LeadCollectionAgent:
    """
    Autonomous AI Lead Collection Agent orchestrated via LangGraph.
    Discovers, crawls, verifies, and structures pharmaceutical and life-sciences leads.
    """

    def __init__(
        self,
        llm_service: Optional[LLMService] = None,
        search_service: Optional[SearchService] = None,
        crawler: Optional[WebsiteCrawler] = None,
    ):
        self.llm_service = llm_service or LLMService()
        self.search_service = search_service or SearchService()
        self.crawler = crawler or WebsiteCrawler()
        self.understanding_agent = LeadUnderstandingAgent(llm_service=self.llm_service)
        self.potential_agent = LeadPotentialAgent(
            llm_service=self.llm_service,
            search_service=self.search_service,
        )
        self.assignment_agent = LeadAssignmentAgent()
        self.next_action_agent = NextActionAgent()
        self.opportunity_prediction_agent = OpportunityPredictionAgent()
        self.workflow = self._build_graph()

    def _build_graph(self):
        """Constructs the LangGraph state machine workflow."""
        builder = StateGraph(LeadCollectionState)

        # Register nodes
        builder.add_node("plan_discovery", self._node_plan_discovery)
        builder.add_node("execute_search", self._node_execute_search)
        builder.add_node("explore_and_extract", self._node_explore_and_extract)
        builder.add_node("refine_search", self._node_refine_search)
        builder.add_node("finalize", self._node_finalize)

        # Define transitions
        builder.add_edge(START, "plan_discovery")

        # After planning: route based on mode
        builder.add_conditional_edges(
            "plan_discovery",
            self._route_after_planning,
            {
                "execute_search": "execute_search",
                "explore_and_extract": "explore_and_extract",
            },
        )

        builder.add_edge("execute_search", "explore_and_extract")

        # After exploring and extracting: check if we have enough leads or need more search
        builder.add_conditional_edges(
            "explore_and_extract",
            self._route_sufficiency,
            {
                "refine_search": "refine_search",
                "finalize": "finalize",
            },
        )

        builder.add_edge("refine_search", "execute_search")
        builder.add_edge("finalize", END)

        return builder.compile()

    # --- Node Handlers ---

    def _node_plan_discovery(self, state: LeadCollectionState) -> Dict:
        """Plans the search strategy and generates initial discovery queries."""
        if state["mode"] == "url_scraping":
            url = state["url_request"].url if state["url_request"] else ""
            return {
                "candidate_domains": [url] if url else [],
                "notes": state["notes"] + [f"Operating in targeted URL exploration mode for '{url}'"],
            }

        # Autonomous mode: generate intelligent queries via LLM
        req = state["discovery_request"] or AutonomousDiscoveryRequest()
        queries = self.llm_service.generate_search_queries(req)
        return {
            "generated_queries": queries,
            "notes": state["notes"] + [f"Generated {len(queries)} dynamic search queries based on criteria."],
        }

    def _route_after_planning(self, state: LeadCollectionState) -> str:
        if state["mode"] == "url_scraping":
            return "explore_and_extract"
        return "execute_search"

    def _node_execute_search(self, state: LeadCollectionState) -> Dict:
        """Executes search queries and collects candidate organization websites."""
        queries_to_run = state["generated_queries"]
        new_sources: List[DiscoverySource] = []
        new_candidate_domains: List[str] = list(state["candidate_domains"])
        executed: List[str] = list(state["executed_queries"])

        for query in queries_to_run:
            if query in executed:
                continue
            # Circuit breaker: stop searching if search backend or AI is exhausted
            if getattr(getattr(self.search_service, "provider", None), "is_search_exhausted", None) is True:
                logger.warning("Search provider is exhausted or timed out. Halting remaining search queries in this wave.")
                break
            if getattr(self.llm_service, "is_quota_exhausted", None) is True and not state["candidate_domains"] and not new_candidate_domains:
                logger.warning("Both AI quota is exhausted and no candidate domains discovered. Stopping discovery wave.")
                break

            executed.append(query)
            results = self.search_service.search(
                query=query,
                max_results=5,
                context=f"Iteration {state['search_iteration'] + 1}",
            )
            new_sources.extend(results)

            for src in results:
                try:
                    parsed = urlparse(src.url)
                    if parsed.scheme and parsed.netloc:
                        root_domain = f"{parsed.scheme}://{parsed.netloc}"
                        if (
                            root_domain not in new_candidate_domains
                            and root_domain not in state["crawled_domains"]
                        ):
                            new_candidate_domains.append(root_domain)
                except Exception as e:
                    logger.debug("Failed to parse source URL %s: %s", src.url, e)

        # Collect diagnostic notes and errors from search service
        notes_to_add = []
        errors_to_add = list(state["errors"])

        if hasattr(self.search_service, "diagnostic_messages"):
            for diag in self.search_service.diagnostic_messages:
                if diag not in state["notes"] and diag not in notes_to_add:
                    notes_to_add.append(diag)

        if hasattr(self.search_service, "diagnostic_errors"):
            for err in self.search_service.diagnostic_errors:
                if err not in errors_to_add:
                    errors_to_add.append(err)

        notes_to_add.append(
            f"Executed search wave {state['search_iteration'] + 1}; discovered {len(new_sources)} sources and {len(new_candidate_domains)} candidate websites."
        )

        return {
            "discovered_sources": state["discovered_sources"] + new_sources,
            "candidate_domains": new_candidate_domains,
            "executed_queries": executed,
            "generated_queries": [],
            "search_iteration": state["search_iteration"] + 1,
            "errors": errors_to_add,
            "notes": state["notes"] + notes_to_add,
        }

    def _node_explore_and_extract(self, state: LeadCollectionState) -> Dict:
        """Explores discovered websites and extracts structured lead records."""
        settings = get_settings()
        leads: List[LeadRecord] = list(state["leads"])
        crawled_domains: List[str] = list(state["crawled_domains"])
        errors: List[str] = list(state["errors"])
        pages_crawled = state["total_pages_crawled"]
        target_leads = state["target_lead_count"]

        # Determine max pages and focus areas per domain
        focus_areas = []
        if state["mode"] == "url_scraping" and state["url_request"]:
            max_pages = state["url_request"].max_pages
            focus_areas = state["url_request"].focus_areas
        else:
            max_pages = settings.crawler_max_pages_per_domain

        for candidate_url in state["candidate_domains"]:
            if len(leads) >= target_leads:
                break
            # Circuit breaker: stop exploring further websites if AI quota/rate-limit is exhausted
            if getattr(self.llm_service, "is_quota_exhausted", None) is True:
                logger.warning(
                    "AI quota exhausted during website exploration. Halting remaining domain crawls."
                )
                break
            if candidate_url in crawled_domains:
                continue

            crawled_domains.append(candidate_url)
            logger.info("Exploring candidate website: %s", candidate_url)

            try:
                # Crawl website up to max_pages
                try:
                    crawl_res = self.crawler.crawl_site(
                        candidate_url,
                        max_pages=max_pages,
                        focus_areas=focus_areas,
                    )
                except TypeError:
                    # Fallback for custom or legacy mock crawlers without focus_areas arg
                    crawl_res = self.crawler.crawl_site(candidate_url, max_pages=max_pages)
                pages_crawled += crawl_res.total_pages_crawled
                if crawl_res.errors:
                    errors.extend(crawl_res.errors)

                if not crawl_res.visited_urls or not crawl_res.combined_content.strip():
                    continue

                # Extract structured lead using LLM
                lead = self.llm_service.extract_lead_from_content(
                    website_url=candidate_url,
                    content=crawl_res.combined_content,
                    source_urls=crawl_res.visited_urls,
                    hint_emails=crawl_res.discovered_emails,
                    hint_phones=crawl_res.discovered_phones,
                )

                # Validate and calculate completeness
                validated_lead = DataValidationTool.validate_and_normalize(lead)
                leads.append(validated_lead)
                logger.info(
                    "Lead processing success | organization='%s' | website='%s'",
                    validated_lead.organization_name,
                    candidate_url,
                )
            except Exception as e:
                logger.warning(
                    "Lead processing failure | website='%s' | error=%s",
                    candidate_url,
                    str(e)[:120],
                )
                errors.append(f"Failed processing {candidate_url}: {str(e)[:100]}")

        return {
            "leads": leads,
            "crawled_domains": crawled_domains,
            "errors": errors,
            "total_pages_crawled": pages_crawled,
            "notes": state["notes"] + [
                f"Crawled websites. Total qualified leads collected: {len(leads)}/{target_leads}."
            ],
        }

    def _route_sufficiency(self, state: LeadCollectionState) -> str:
        """Decides whether to search further or finalize collection."""
        if state["mode"] == "url_scraping":
            return "finalize"

        # Circuit breaker: stop immediately if AI provider quota or search backend is exhausted
        if getattr(self.llm_service, "is_quota_exhausted", None) is True:
            logger.warning("AI provider quota is exhausted. Halting further discovery waves.")
            return "finalize"

        if getattr(getattr(self.search_service, "provider", None), "is_search_exhausted", None) is True:
            logger.warning("Search backend is exhausted or timed out. Halting further discovery waves.")
            return "finalize"

        if len(state["leads"]) >= state["target_lead_count"]:
            return "finalize"

        if state["search_iteration"] >= state["max_search_iterations"]:
            return "finalize"

        return "refine_search"

    def _node_refine_search(self, state: LeadCollectionState) -> Dict:
        """Generates refined queries for an additional search iteration."""
        req = state["discovery_request"] or AutonomousDiscoveryRequest()
        refined_queries = self.llm_service.refine_search_queries(
            request=req,
            executed_queries=state["executed_queries"],
            current_leads_count=len(state["leads"]),
        )
        return {
            "generated_queries": refined_queries,
            "notes": state["notes"] + [
                f"Generated {len(refined_queries)} refined search queries for iteration {state['search_iteration'] + 1}."
            ],
        }

    def _node_finalize(self, state: LeadCollectionState) -> Dict:
        """Consolidates leads and finalizes collection statistics."""
        # Deduplicate leads by website or organization name
        deduped_leads: List[LeadRecord] = []
        seen_keys = set()

        for lead in state["leads"]:
            key = (lead.website or lead.organization_name).lower().rstrip("/")
            if key not in seen_keys:
                seen_keys.add(key)
                deduped_leads.append(lead)

        errors = list(state["errors"])
        notes = list(state["notes"])

        # Agent 2: Enrich collected leads with entity understanding & classification
        try:
            deduped_leads = self.understanding_agent.classify_and_enrich_leads(deduped_leads)
        except Exception as e:
            logger.warning("Agent 2 lead classification encountered a non-fatal error: %s", e)
            errors.append(f"Lead classification warning: {str(e)[:100]}")

        # Agent 3: Enrich leads with business potential, priority scoring, and network intelligence
        try:
            deduped_leads = self.potential_agent.analyze_and_enrich_leads(deduped_leads)
        except Exception as e:
            logger.warning("Agent 3 lead potential analysis encountered a non-fatal error: %s", e)
            errors.append(f"Lead potential analysis warning: {str(e)[:100]}")

        # Agent 4: Lead Assignment & Sales Representative Matching
        try:
            deduped_leads = self.assignment_agent.assign_and_enrich_leads(deduped_leads)
        except Exception as e:
            logger.warning("Agent 4 lead assignment encountered a non-fatal error: %s", e)
            errors.append(f"Lead assignment warning: {str(e)[:100]}")

        # Agent 5: Next Best Action Recommendation
        try:
            deduped_leads = self.next_action_agent.recommend_and_enrich_leads(deduped_leads)
        except Exception as e:
            logger.warning("Agent 5 next best action recommendation encountered a non-fatal error: %s", e)
            errors.append(f"Next action recommendation warning: {str(e)[:100]}")

        # Agent 6: Business Opportunity Prediction
        try:
            deduped_leads = self.opportunity_prediction_agent.predict_and_enrich_leads(deduped_leads)
        except Exception as e:
            logger.warning("Agent 6 business opportunity prediction encountered a non-fatal error: %s", e)
            errors.append(f"Opportunity prediction warning: {str(e)[:100]}")

        if getattr(self.llm_service, "is_quota_exhausted", False):
            err_msg = self.llm_service.last_error or "AI provider rate limit or quota exceeded (HTTP 429)."
            if err_msg not in errors:
                errors.append(err_msg)
            notes.append("Execution concluded early because AI provider rate limit was reached.")

        notes.append(f"Collection completed with {len(deduped_leads)} verified lead records.")

        return {
            "leads": deduped_leads,
            "errors": errors,
            "notes": notes,
        }

    # --- Public Runner Methods ---

    def run_autonomous_discovery(self, request: AutonomousDiscoveryRequest) -> LeadCollectionResponse:
        """Runs autonomous discovery workflow based on user criteria."""
        settings = get_settings()
        start_time = time.time()

        initial_state: LeadCollectionState = {
            "mode": "autonomous",
            "discovery_request": request,
            "url_request": None,
            "generated_queries": [],
            "executed_queries": [],
            "discovered_sources": [],
            "candidate_domains": [],
            "crawled_domains": [],
            "leads": [],
            "errors": [],
            "notes": [],
            "search_iteration": 0,
            "max_search_iterations": settings.agent_max_search_iterations,
            "target_lead_count": request.desired_number_of_leads,
            "total_pages_crawled": 0,
            "start_time": start_time,
        }

        final_state = self.workflow.invoke(initial_state)
        elapsed = round(time.time() - start_time, 2)

        summary = CollectionSummary(
            mode="autonomous",
            total_sources_discovered=len(final_state["discovered_sources"]),
            websites_explored=len(final_state["crawled_domains"]),
            pages_crawled=final_state["total_pages_crawled"],
            leads_collected=len(final_state["leads"]),
            search_queries_used=final_state["executed_queries"],
            execution_time_seconds=elapsed,
            notes=final_state["notes"],
        )

        is_quota_exhausted = getattr(self.llm_service, "is_quota_exhausted", False)
        is_search_exhausted = getattr(getattr(self.search_service, "provider", None), "is_search_exhausted", False)
        has_leads = len(final_state["leads"]) > 0

        # Determine truthful run status for url_scraping
        if is_quota_exhausted or is_search_exhausted:
            run_status = "degraded" if has_leads else "failed"
            is_successful = False
        else:
            run_status = "completed"
            is_successful = True

        logger.info(
            "Final discovery outcome | status=%s | leads=%d | sources=%d | elapsed=%.2fs",
            run_status,
            len(final_state["leads"]),
            len(final_state["discovered_sources"]),
            elapsed,
        )

        return LeadCollectionResponse(
            success=is_successful,
            status=run_status,
            summary=summary,
            leads=final_state["leads"],
            sources=final_state["discovered_sources"],
            errors=final_state["errors"],
        )

    def run_url_scraping(self, request: UrlScrapeRequest) -> LeadCollectionResponse:
        """Runs website exploration on a specific user-provided URL."""
        start_time = time.time()

        initial_state: LeadCollectionState = {
            "mode": "url_scraping",
            "discovery_request": None,
            "url_request": request,
            "generated_queries": [],
            "executed_queries": [],
            "discovered_sources": [],
            "candidate_domains": [request.url],
            "crawled_domains": [],
            "leads": [],
            "errors": [],
            "notes": [],
            "search_iteration": 0,
            "max_search_iterations": 1,
            "target_lead_count": 1,
            "total_pages_crawled": 0,
            "start_time": start_time,
        }

        final_state = self.workflow.invoke(initial_state)
        elapsed = round(time.time() - start_time, 2)

        summary = CollectionSummary(
            mode="url_scraping",
            total_sources_discovered=len(final_state["discovered_sources"]),
            websites_explored=len(final_state["crawled_domains"]),
            pages_crawled=final_state["total_pages_crawled"],
            leads_collected=len(final_state["leads"]),
            search_queries_used=[],
            execution_time_seconds=elapsed,
            notes=final_state["notes"],
        )

        is_quota_exhausted = getattr(self.llm_service, "is_quota_exhausted", False)
        is_search_exhausted = getattr(getattr(self.search_service, "provider", None), "is_search_exhausted", False)
        has_leads = len(final_state["leads"]) > 0

        # Determine truthful run status for url_scraping
        if is_quota_exhausted or is_search_exhausted:
            run_status = "degraded" if has_leads else "failed"
            is_successful = False
        else:
            run_status = "completed"
            is_successful = True

        logger.info(
            "Final discovery outcome | status=%s | leads=%d | sources=%d | elapsed=%.2fs",
            run_status,
            len(final_state["leads"]),
            len(final_state["discovered_sources"]),
            elapsed,
        )

        return LeadCollectionResponse(
            success=is_successful,
            status=run_status,
            summary=summary,
            leads=final_state["leads"],
            sources=final_state["discovered_sources"],
            errors=final_state["errors"],
        )
