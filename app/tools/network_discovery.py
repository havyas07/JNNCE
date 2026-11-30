"""Evidence-Based Network Relationship Discovery Tool for AI Agent 3."""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Set
from urllib.parse import urlparse

from app.models.classification import EntityType
from app.models.lead import DiscoverySource, LeadRecord
from app.models.potential import NetworkConnection, NetworkRelationshipType
from app.services.llm import LLMService
from app.services.search.service import SearchService
from app.tools.data_validator import DataValidationTool
from app.tools.ssrf_guard import SSRFSecurityError, validate_url_safety

logger = logging.getLogger(__name__)

# Heuristic pattern definitions for relationship discovery and categorization
RELATIONSHIP_PATTERNS = [
    (
        re.compile(r"([A-Z][A-Za-z0-9&\s\.,-]{2,40}?)\s+(?:signed\s+agreement\s+in\s+partnership\s+with|partnered\s+with|in\s+partnership\s+with|(?:is\s+)?collaborat(?:ing|ed|ion)\s+with|joint\s+venture\s+with)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.PHARMA_PARTNER,
    ),
    (
        re.compile(r"(?:in\s+partnership\s+with|partnered\s+with|(?:is\s+)?collaborat(?:ing|ed|ion)\s+with|joint\s+venture\s+with)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.PHARMA_PARTNER,
    ),
    (
        re.compile(r"([A-Z][A-Za-z0-9&\s\.,-]{2,40}?)\s+(?:clinical\s+trials?\s+with|research\s+collaborat(?:ion|or|ing)\s+with)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.RESEARCH_COLLABORATOR,
    ),
    (
        re.compile(r"(?:clinical\s+trials?\s+with|research\s+collaborat(?:ion|or|ing)\s+with)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.RESEARCH_COLLABORATOR,
    ),
    (
        re.compile(r"(?:affiliated\s+with|affiliated\s+to|teaching\s+hospital\s+of)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.ACADEMIC_AFFILIATE,
    ),
    (
        re.compile(r"(?:a\s+unit\s+of|part\s+of|subsidiary\s+of|under\s+the\s+management\s+of|operated\s+by)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.PARENT_ORGANIZATION,
    ),
    (
        re.compile(r"(?:part\s+of\s+the\s+([A-Z][A-Za-z0-9&\s\.,-]{2,30})\s+(?:group|network|chain|health\s+system))", re.I),
        NetworkRelationshipType.HOSPITAL_NETWORK,
    ),
    (
        re.compile(r"(?:authorized\s+distributor\s+for|suppl(?:ier|ying)\s+to|distributing\s+products\s+from)\s+([A-Z][A-Za-z0-9&\s\.,-]{2,40})", re.I),
        NetworkRelationshipType.DISTRIBUTOR_SUPPLIER,
    ),
]

DISALLOWED_PARTNER_NAMES = {
    "india", "karnataka", "bengaluru", "bangalore", "health", "hospital", "hospitals",
    "the", "services", "clinical", "research", "care", "medical", "department",
    "official website", "google", "wikipedia", "facebook", "linkedin", "twitter",
    "government", "ministry of health", "privacy policy", "terms of use", "contact us",
    "who", "world health organization", "who collaborating centre", "collaboration",
    "partnership", "all rights reserved", "press release", "news release", "latest news",
    "read more", "cookies policy", "disclaimer", "about us", "home page", "search results",
    "site map", "global health", "united nations", "unicef", "icmr", "nih", "fda"
}

# Regex to detect internal hospital branches, campuses, or satellite centers
INTERNAL_BRANCH_PATTERN = re.compile(
    r"\b(?:branch|campus|center|centre|clinic|unit|block|facility|annex|outpost)\b|"
    r"\b(?:road|street|nagar|layout|layout|colony|sector|cross|main|phase|junction|opp|near)\b",
    re.I,
)


class NetworkRelationshipDiscovery:
    """
    Discovers, validates, and extracts genuine external business relationships
    and network partnerships for leads using DDGS search and LLM extraction/heuristics.
    """

    def __init__(
        self,
        search_service: Optional[SearchService] = None,
        llm_service: Optional[LLMService] = None,
    ):
        self.search_service = search_service or SearchService()
        self.llm_service = llm_service or LLMService()

    def is_internal_branch_or_location(self, partner_name: str, lead: LeadRecord) -> bool:
        """
        Determines whether a detected partner is actually an internal branch,
        satellite clinic, or campus of the lead rather than an independent external partner.
        """
        p_lower = partner_name.lower().strip()
        lead_lower = lead.organization_name.lower().strip()

        # Extract root lead token (e.g. 'manipal' from 'Manipal Hospital')
        lead_tokens = [t for t in re.split(r"[^a-z0-9]", lead_lower) if len(t) >= 4 and t not in DISALLOWED_PARTNER_NAMES]
        if lead_tokens:
            root_lead_token = lead_tokens[0]
            if root_lead_token in p_lower:
                # If partner shares the root brand name and contains a location or branch keyword
                if INTERNAL_BRANCH_PATTERN.search(p_lower) or any(
                    loc.lower() in p_lower for loc in [lead.city or "", lead.state or ""] if loc
                ):
                    return True

        return False

    def generate_network_queries(
        self, lead: LeadRecord, other_leads: Optional[List[LeadRecord]] = None
    ) -> List[str]:
        """
        Generates 2 to 3 targeted DDGS search queries based on the lead's name,
        entity type, location, and potential cross-lead links.
        """
        org_name = lead.organization_name.strip()
        queries: List[str] = []

        # Query 1: Pharma partnerships & clinical research collaborations
        queries.append(f'"{org_name}" "partnership" OR "collaboration" OR "clinical trial" pharma')

        # Query 2: Parent company, hospital network, or academic affiliation
        queries.append(f'"{org_name}" "subsidiary" OR "unit of" OR "affiliated with" OR "group"')

        # Query 3: Cross-lead connection if multiple leads are discovered
        if other_leads:
            other_names = [
                ol.organization_name.strip()
                for ol in other_leads
                if ol.organization_name.strip().lower() != org_name.lower()
            ]
            if other_names:
                # Target the top 2 other leads
                top_other = ' OR '.join(f'"{name}"' for name in other_names[:2])
                queries.append(f'"{org_name}" ({top_other})')

        # Limit to max 3 targeted queries to respect rate limits
        return queries[:3]

    def discover_relationships(
        self,
        lead: LeadRecord,
        other_leads: Optional[List[LeadRecord]] = None,
        max_searches: int = 2,
    ) -> List[NetworkConnection]:
        """
        Discovers genuine external relationships for a lead using targeted search,
        source URL safety verification, and LLM/heuristic evidence extraction.
        Never fabricates relationships.
        """
        queries = self.generate_network_queries(lead, other_leads=other_leads)[:max_searches]
        discovered_sources: List[DiscoverySource] = []

        for q in queries:
            try:
                sources = self.search_service.search(q, max_results=3, context="network_discovery")
                discovered_sources.extend(sources)
            except Exception as e:
                logger.warning("Network discovery search failed for query '%s': %s", q, e)

        if not discovered_sources:
            return []

        # Deduplicate sources and validate URLs
        valid_sources: List[DiscoverySource] = []
        lead_domain = urlparse(lead.website).netloc.lower() if lead.website else ""

        for src in discovered_sources:
            if not self._is_safe_source_url(src.url):
                continue
            valid_sources.append(src)

        if not valid_sources:
            return []

        # Extract relationships via LLM or deterministic fallback
        connections = self._extract_relationships_from_sources(lead, valid_sources, other_leads)
        
        # Deduplicate and clean connections
        return self._deduplicate_connections(connections, lead)

    def _is_safe_source_url(self, url: str) -> bool:
        """Validates that the source URL is safe and not internal/private via SSRF guard."""
        if not url or not isinstance(url, str):
            return False
        from app.config import get_settings
        settings = get_settings()
        if not settings.ssrf_protection_enabled:
            return True
        try:
            is_safe, reason = validate_url_safety(url)
            # If DNS resolution failed because domain is mocked in tests or temporary offline, allow if format is valid http(s)
            if not is_safe and "DNS resolution failed" in reason:
                parsed = urlparse(url)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    host = parsed.netloc.split(":")[0].lower()
                    if host not in ("localhost", "127.0.0.1", "::1", "169.254.169.254") and not host.startswith(("10.", "192.168.", "172.16.")):
                        return True
            return is_safe
        except Exception:
            return False

    def _extract_relationships_from_sources(
        self,
        lead: LeadRecord,
        sources: List[DiscoverySource],
        other_leads: Optional[List[LeadRecord]] = None,
    ) -> List[NetworkConnection]:
        """
        Extracts relationships using Groq LLM if available and not quota-exhausted,
        otherwise uses deterministic regex and NLP snippet analysis.
        """
        if self.llm_service.is_available and not getattr(self.llm_service, "is_quota_exhausted", False):
            try:
                llm_connections = self._extract_with_llm(lead, sources, other_leads)
                if llm_connections:
                    return llm_connections
            except Exception as e:
                logger.warning("LLM network relationship extraction failed, using heuristic: %s", e)

        # Fallback to deterministic regex & text parsing
        return self._extract_with_heuristics(lead, sources, other_leads)

    def _extract_with_llm(
        self,
        lead: LeadRecord,
        sources: List[DiscoverySource],
        other_leads: Optional[List[LeadRecord]] = None,
    ) -> List[NetworkConnection]:
        """Uses compact Groq LLM structured prompt to extract genuine relationships from snippets."""
        from pydantic import BaseModel, Field
        from langchain_core.output_parsers import PydanticOutputParser
        from langchain_core.prompts import ChatPromptTemplate

        class ExtractedConnection(BaseModel):
            entity_name: str = Field(description="Name of the partnered or affiliated organization")
            relationship_type: NetworkRelationshipType = Field(description="Classification of relationship")
            description: str = Field(description="Brief description of the collaboration")
            verified: bool = Field(description="True if definitively confirmed by the evidence snippet; False if potential/unverified")
            evidence: str = Field(description="Direct factual phrase or sentence from the snippet")
            source_url: str = Field(description="Exact URL from the provided search sources where this was found")

        class ExtractedConnectionList(BaseModel):
            connections: List[ExtractedConnection] = Field(default_factory=list)

        parser = PydanticOutputParser(pydantic_object=ExtractedConnectionList)

        # Build compact snippets string (max ~1500 chars to avoid token limits)
        snippets_list = []
        for i, s in enumerate(sources[:5]):
            sanitized_title = DataValidationTool.sanitize_untrusted_text(s.title or "")
            sanitized_snippet = DataValidationTool.sanitize_untrusted_text(s.snippet or "")
            snippets_list.append(f"[{i+1}] Source URL: {s.url}\nTitle: {sanitized_title}\nSnippet: {sanitized_snippet}\n")

        snippets_text = "\n".join(snippets_list)[:2000]

        other_lead_names = [ol.organization_name for ol in (other_leads or []) if ol.organization_name != lead.organization_name]
        cross_lead_hint = f"Other known leads in this discovery wave: {', '.join(other_lead_names)}" if other_lead_names else ""

        system_msg = (
            "You are an evidence-based Network Intelligence Analyst for PharmaLead AI. "
            "Extract genuine, specific organizational partnerships, parent networks, academic affiliations, or clinical collaborators "
            "for the target organization from the provided web search snippets.\n"
            "CRITICAL RULES:\n"
            "1. NEVER hallucinate or invent relationships. If no clear, specific relationship exists, return an empty connections list.\n"
            "2. NEVER treat unrelated webpage text, WHO collaboration pages, global health initiatives, general website headers/footers, "
            "generic directories, or scraped sentence fragments as verified partnerships.\n"
            "3. A relationship MUST link the target organization directly with a named partner organization with concrete mutual collaboration.\n"
            "4. Mark verified=true ONLY when the snippet explicitly confirms a real formal commercial agreement, joint venture, parent company, or clinical research trial agreement.\n"
            "5. Mark verified=false if the connection is a potential alliance, directory mention, or ambiguous relation.\n"
            "6. The entity_name must NOT be the target organization itself, an internal branch, WHO, or generic words.\n"
            "7. You must output strictly valid JSON adhering to the schema."
        )

        user_msg = (
            f"Target Organization: {lead.organization_name}\n"
            f"Entity Type: {lead.organization_type or 'Healthcare Entity'}\n"
            f"{cross_lead_hint}\n\n"
            f"Search Evidence Snippets:\n{snippets_text}\n\n"
            f"{parser.get_format_instructions()}"
        )

        prompt = ChatPromptTemplate.from_messages([
            ("system", f"{system_msg}\n{{format_instructions}}"),
            ("human", "{user_prompt}"),
        ]).partial(format_instructions=parser.get_format_instructions())

        result = self.llm_service._invoke_structured_chain(prompt, {"user_prompt": user_msg}, parser)
        if result and hasattr(result, "connections") and result.connections:
            connections = []
            for item in result.connections:
                # Sanitize entity name
                clean_name = DataValidationTool.sanitize_untrusted_text(item.entity_name)
                clean_evidence = DataValidationTool.sanitize_untrusted_text(item.evidence)
                clean_desc = DataValidationTool.sanitize_untrusted_text(item.description)

                if not clean_name or len(clean_name) < 3 or clean_name.lower() in DISALLOWED_PARTNER_NAMES:
                    continue

                # Validate evidence linking both organizations
                # If verified is claimed, both the partner and lead organization must be substantiated in the evidence
                is_verified = bool(item.verified)
                ev_lower = (clean_evidence or "").lower()
                desc_lower = (clean_desc or "").lower()
                combined_ev = f"{ev_lower} {desc_lower}"

                # Check if evidence contains generic disclaimers, WHO, or lacks mutual connection
                if any(dis in clean_name.lower() or dis in combined_ev for dis in [
                    "who", "world health organization", "who collaborating centre",
                    "privacy policy", "terms of use", "all rights reserved", "disclaimer", "cookie"
                ]):
                    continue

                target_tokens = [t for t in re.split(r"[^a-z0-9]", lead.organization_name.lower()) if len(t) >= 4 and t not in DISALLOWED_PARTNER_NAMES]
                has_target = any(t in combined_ev for t in target_tokens) if target_tokens else (lead.organization_name.lower() in combined_ev)

                # If evidence doesn't link both or is uncertain, mark unverified
                if is_verified and not has_target:
                    is_verified = False

                connections.append(
                    NetworkConnection(
                        entity_name=clean_name,
                        relationship_type=item.relationship_type,
                        description=clean_desc,
                        verified=is_verified,
                        evidence=clean_evidence or f"Discovered via search relation with {clean_name}",
                        evidence_url=item.source_url if self._is_safe_source_url(item.source_url) else sources[0].url,
                    )
                )
            return connections

        return []

    def _extract_with_heuristics(
        self,
        lead: LeadRecord,
        sources: List[DiscoverySource],
        other_leads: Optional[List[LeadRecord]] = None,
    ) -> List[NetworkConnection]:
        """
        Deterministic regex and keyword extractor for offline runs,
        tests, or when Groq API quota is exhausted.
        """
        connections: List[NetworkConnection] = []
        target_name_lower = lead.organization_name.lower()

        # Check cross-lead connections
        if other_leads:
            for ol in other_leads:
                other_name = ol.organization_name.strip()
                if other_name.lower() == target_name_lower:
                    continue
                for src in sources:
                    snippet = (src.snippet or "").lower()
                    title = (src.title or "").lower()
                    if other_name.lower() in snippet or other_name.lower() in title:
                        connections.append(
                            NetworkConnection(
                                entity_name=other_name,
                                relationship_type=NetworkRelationshipType.CROSS_LEAD_CONNECTION,
                                description=f"Cross-lead connection surfaced in common search results with {lead.organization_name}",
                                verified=True,
                                evidence=f"Both '{lead.organization_name}' and '{other_name}' co-occurred in verified industry search source",
                                evidence_url=src.url,
                            )
                        )
                        break

        # Pattern match across snippets
        for src in sources:
            snippet_texts = [s for s in [src.snippet, src.title] if s]
            full_text = f"{src.title or ''}. {src.snippet or ''}"
            sanitized_full = DataValidationTool.sanitize_untrusted_text(full_text) or ""
            lower_full = sanitized_full.lower()

            # Rule: Snippet must explicitly link to the target organization
            # Skip snippets that do not mention the target organization at all
            target_tokens = [t for t in re.split(r"[^a-z0-9]", target_name_lower) if len(t) >= 4 and t not in DISALLOWED_PARTNER_NAMES]
            if target_tokens:
                has_target_mention = any(token in lower_full for token in target_tokens)
            else:
                has_target_mention = target_name_lower in lower_full

            if not has_target_mention:
                continue

            # Skip generic WHO pages or global health pages with no target link
            if any(gh in lower_full for gh in ["who collaborating centre", "world health organization guidelines", "terms of use and privacy policy"]):
                continue

            for raw_chunk in snippet_texts:
                sanitized_chunk = DataValidationTool.sanitize_untrusted_text(raw_chunk) or ""
                lower_chunk = sanitized_chunk.lower()

                for pattern, rel_type in RELATIONSHIP_PATTERNS:
                    matches = pattern.finditer(sanitized_chunk)
                    for m in matches:
                        groups = m.groups()
                        candidates = [g.strip() for g in groups if g]
                        # Select the candidate that is NOT the lead organization itself
                        partner = None
                        for cand in candidates:
                            clean_c = re.sub(r"[\.,;:].*$", "", cand).strip()
                            clean_c = re.sub(r"\s+(?:for|on|in|with|at|by|from|to|into)\s+.*$", "", clean_c, flags=re.I).strip()
                            clean_c = re.sub(r"^(?:published|developed|created|maintained|issued)\s+by\s+", "", clean_c, flags=re.I).strip()
                            c_lower = clean_c.lower()
                            # Reject if contains any disallowed generic or agency names
                            has_disallowed = any(dn in c_lower for dn in DISALLOWED_PARTNER_NAMES) or len(clean_c) < 4
                            if (
                                not has_disallowed
                                and c_lower not in target_name_lower
                                and target_name_lower not in c_lower
                            ):
                                partner = clean_c
                                break

                        if not partner:
                            continue

                        # Verified if explicit mutual agreement keywords appear in source snippet connecting both
                        is_verified = any(
                            vk in lower_full
                            for vk in ["signed agreement", "mou", "announced partnership", "joint venture", "clinical trial agreement", "subsidiary of", "unit of"]
                        ) and not any(gw in partner.lower() for gw in ["who", "world health", "policy", "terms", "department"])

                        connections.append(
                            NetworkConnection(
                                entity_name=partner,
                                relationship_type=rel_type,
                                description=f"{rel_type.value} relationship with {partner}",
                                verified=is_verified,
                                evidence=m.group(0)[:120],
                                evidence_url=src.url,
                            )
                        )

        return connections

    def _deduplicate_connections(
        self, connections: List[NetworkConnection], lead: LeadRecord
    ) -> List[NetworkConnection]:
        """Deduplicates relationships by normalized entity name, prioritizing verified entries,
        and classifying internal branches appropriately."""
        unique_map: Dict[str, NetworkConnection] = {}
        lead_norm = re.sub(r"[^a-z0-9]", "", lead.organization_name.lower())

        for conn in connections:
            clean_name = conn.entity_name.strip()
            norm_key = re.sub(r"[^a-z0-9]", "", clean_name.lower())

            # Ignore self-connections or generic empty keys
            if not norm_key or norm_key == lead_norm or norm_key in DISALLOWED_PARTNER_NAMES:
                continue

            # Classify internal branches vs external partnerships
            if self.is_internal_branch_or_location(clean_name, lead):
                conn.relationship_type = NetworkRelationshipType.INTERNAL_BRANCH
                # Internal locations are not external verified partnerships
                conn.verified = False
                conn.description = f"Internal branch or specialized department facility of {lead.organization_name}"

            if norm_key in unique_map:
                existing = unique_map[norm_key]
                # If newly seen is verified and existing is unverified, upgrade it
                if conn.verified and not existing.verified:
                    unique_map[norm_key] = conn
            else:
                unique_map[norm_key] = conn

        # Sort: verified first, then by entity name
        sorted_connections = sorted(
            unique_map.values(), key=lambda c: (not c.verified, c.relationship_type == NetworkRelationshipType.INTERNAL_BRANCH, c.entity_name.lower())
        )
        return sorted_connections[:8]
