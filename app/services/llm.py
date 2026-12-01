import json
import logging
import re
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.config import get_settings
from app.models.classification import EntityType, LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential, NetworkConnection, NetworkRelationshipType, PriorityLevel
from app.models.requests import AutonomousDiscoveryRequest
from app.prompts.classification_prompts import (
    CLASSIFICATION_SYSTEM_PROMPT,
    CLASSIFY_SINGLE_LEAD_PROMPT,
)
from app.prompts.lead_prompts import (
    AGENT_SYSTEM_PROMPT,
    LEAD_EXTRACTION_PROMPT,
    QUERY_GENERATION_PROMPT,
    QUERY_REFINEMENT_PROMPT,
)
from app.prompts.potential_prompts import (
    POTENTIAL_ANALYSIS_PROMPT,
    POTENTIAL_SYSTEM_PROMPT,
)
from app.tools.data_validator import DataValidationTool

logger = logging.getLogger(__name__)


class SearchQueryList(BaseModel):
    """Pydantic model for structured search queries output."""
    queries: List[str] = Field(description="List of search queries")


class LLMService:
    """
    Manages Groq LLM interactions (primary) with rate-limit and quota awareness,
    automated fallback model support, and robust structured extraction.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        fallback_model: Optional[str] = None,
    ):
        settings = get_settings()

        # Check Groq configuration first (primary free-first provider)
        self.groq_api_key = api_key if api_key is not None else settings.groq_api_key
        self.model = model or settings.groq_model or "openai/gpt-oss-120b"
        self.fallback_model = fallback_model or settings.groq_fallback_model or "openai/gpt-oss-20b"

        # Legacy Gemini fallback (only if explicit api_key was not passed or groq is not specified)
        self.gemini_api_key = settings.gemini_api_key if api_key is None else ""
        self.gemini_model = settings.gemini_model

        self.provider_name = "none"
        self._primary_llm = None
        self._fallback_llm = None
        self.is_quota_exhausted = False
        self.last_error: Optional[str] = None

        if self.groq_api_key and self.groq_api_key.strip():
            self._init_groq()
        elif self.gemini_api_key and self.gemini_api_key.strip():
            self._init_gemini()
        else:
            logger.info("No AI API keys configured. LLMService operating in heuristic mode.")

    def _init_groq(self):
        """Initializes Groq Chat client with primary and fallback models."""
        try:
            from langchain_groq import ChatGroq

            self._primary_llm = ChatGroq(
                model=self.model,
                api_key=self.groq_api_key,
                temperature=0.1,
                timeout=30.0,
                max_retries=1,
            )
            self._fallback_llm = ChatGroq(
                model=self.fallback_model,
                api_key=self.groq_api_key,
                temperature=0.1,
                timeout=30.0,
                max_retries=1,
            )
            self.provider_name = "groq"
            logger.info("LLMService initialized with Groq model '%s' (fallback: '%s')", self.model, self.fallback_model)
        except Exception as e:
            logger.warning("Failed to initialize Groq client: %s", e)
            self._primary_llm = None

    def _init_gemini(self):
        """Initializes legacy Gemini Chat client."""
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            self._primary_llm = ChatGoogleGenerativeAI(
                model=self.gemini_model,
                google_api_key=self.gemini_api_key,
                temperature=0.2,
                timeout=30.0,
            )
            self.provider_name = "gemini"
            logger.info("LLMService initialized with Gemini model '%s'", self.gemini_model)
        except Exception as e:
            logger.warning("Failed to initialize Gemini client: %s", e)
            self._primary_llm = None

    @property
    def is_available(self) -> bool:
        return self._primary_llm is not None and not self.is_quota_exhausted

    def generate_search_queries(self, request: AutonomousDiscoveryRequest) -> List[str]:
        """Dynamically generate search queries based on the discovery criteria."""
        if not self.is_available:
            return self._heuristic_query_generator(request)

        prompt_text = QUERY_GENERATION_PROMPT.format(
            organization_type=request.organization_type or "Life Sciences & Healthcare Organizations",
            location=request.location or "Global / Major Medical Hubs",
            industry=request.industry or "Pharmaceutical",
            keywords=", ".join(request.keywords) if request.keywords else "clinical, diagnostics, trials",
            product_service_interest=request.product_service_interest or "Pharma partnerships and trials",
            desired_number_of_leads=request.desired_number_of_leads,
        )

        from langchain_core.output_parsers import PydanticOutputParser
        from langchain_core.prompts import ChatPromptTemplate

        parser = PydanticOutputParser(pydantic_object=SearchQueryList)
        prompt = ChatPromptTemplate.from_messages([
            ("system", f"{AGENT_SYSTEM_PROMPT}\nYou must respond ONLY with a valid JSON object matching this schema:\n{{format_instructions}}"),
            ("human", "{user_prompt}"),
        ]).partial(format_instructions=parser.get_format_instructions())

        # Attempt primary model
        result = self._invoke_structured_chain(prompt, {"user_prompt": prompt_text}, parser)
        if result and isinstance(result, SearchQueryList) and result.queries:
            return [q.strip() for q in result.queries if q and q.strip()][:5]

        # Heuristic fallback if AI fails or quota is exhausted
        return self._heuristic_query_generator(request)

    def refine_search_queries(
        self,
        request: AutonomousDiscoveryRequest,
        executed_queries: List[str],
        current_leads_count: int,
    ) -> List[str]:
        """Generate refined search queries when initial search yielded insufficient leads."""
        if not self.is_available:
            return self._heuristic_query_refinement(request)

        prompt_text = QUERY_REFINEMENT_PROMPT.format(
            criteria=f"Type: {request.organization_type}, Location: {request.location}, Keywords: {request.keywords}",
            leads_count=current_leads_count,
            target_count=request.desired_number_of_leads,
            executed_queries=", ".join(executed_queries),
        )

        from langchain_core.output_parsers import PydanticOutputParser
        from langchain_core.prompts import ChatPromptTemplate

        parser = PydanticOutputParser(pydantic_object=SearchQueryList)
        prompt = ChatPromptTemplate.from_messages([
            ("system", f"{AGENT_SYSTEM_PROMPT}\nYou must respond ONLY with a valid JSON object matching this schema:\n{{format_instructions}}"),
            ("human", "{user_prompt}"),
        ]).partial(format_instructions=parser.get_format_instructions())

        result = self._invoke_structured_chain(prompt, {"user_prompt": prompt_text}, parser)
        if result and isinstance(result, SearchQueryList) and result.queries:
            return [q.strip() for q in result.queries if q and q.strip()][:3]

        return self._heuristic_query_refinement(request)

    def _extract_relevant_content_sections(self, content: str, max_chars: int = 4000) -> str:
        """
        Extracts and prioritizes high-value business sections (About, Services,
        Departments, Research/Clinical, Contact) and limits total character length
        to conserve Groq TPM quota while providing rich context.
        """
        if not content:
            return ""

        # Normalize extra spaces and newlines
        cleaned = re.sub(r"\n{3,}", "\n\n", content.strip())
        if len(cleaned) <= max_chars:
            return cleaned

        # Split into paragraphs or chunks
        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]

        priority_keywords = [
            "about", "overview", "who we are", "company", "mission",
            "service", "product", "solutions", "offerings", "specialt",
            "department", "facility", "facilities", "division",
            "clinical", "trial", "research", "laboratory", "pathology", "diagnostic",
            "contact", "headquarters", "address", "phone", "email", "location", "reach us"
        ]

        high_priority_chunks = []
        regular_chunks = []

        for p in paragraphs:
            p_lower = p.lower()
            if any(kw in p_lower for kw in priority_keywords):
                high_priority_chunks.append(p)
            else:
                regular_chunks.append(p)

        selected = []
        current_len = 0

        # Add high priority chunks first
        for chunk in high_priority_chunks:
            if current_len + len(chunk) + 2 <= max_chars:
                selected.append(chunk)
                current_len += len(chunk) + 2
            else:
                remaining = max_chars - current_len - 5
                if remaining > 100:
                    selected.append(chunk[:remaining] + "...")
                break

        # If room remains, fill with general content
        if current_len < max_chars:
            for chunk in regular_chunks:
                if current_len + len(chunk) + 2 <= max_chars:
                    selected.append(chunk)
                    current_len += len(chunk) + 2
                else:
                    remaining = max_chars - current_len - 5
                    if remaining > 100:
                        selected.append(chunk[:remaining] + "...")
                    break

        return "\n\n".join(selected) if selected else cleaned[:max_chars]

    def extract_lead_from_content(
        self,
        website_url: str,
        content: str,
        source_urls: List[str],
        hint_emails: Optional[List[str]] = None,
        hint_phones: Optional[List[str]] = None,
    ) -> LeadRecord:
        """Analyze multi-page website content and produce a structured LeadRecord."""
        if self.is_available and len(content.strip()) > 50:
            from langchain_core.output_parsers import PydanticOutputParser
            from langchain_core.prompts import ChatPromptTemplate

            parser = PydanticOutputParser(pydantic_object=LeadRecord)
            # Prioritize relevant business sections and cap to ~3,500 characters
            focused_content = self._extract_relevant_content_sections(content, max_chars=3500)
            prompt_text = LEAD_EXTRACTION_PROMPT.format(
                source_urls="\n".join(source_urls[:10]),
                content=focused_content,
            )

            prompt = ChatPromptTemplate.from_messages([
                ("system", f"{AGENT_SYSTEM_PROMPT}\nYou must respond ONLY with a valid JSON object matching this schema:\n{{format_instructions}}"),
                ("human", "{user_prompt}"),
            ]).partial(format_instructions=parser.get_format_instructions())

            lead = self._invoke_structured_chain(prompt, {"user_prompt": prompt_text}, parser)
            if lead and isinstance(lead, LeadRecord):
                lead.website = lead.website or website_url
                lead.source_urls = list(set(lead.source_urls + source_urls))
                if not lead.business_email and hint_emails:
                    lead.business_email = hint_emails[0]
                if not lead.business_phone and hint_phones:
                    lead.business_phone = hint_phones[0]
                return DataValidationTool.validate_and_normalize(lead)

        return self._heuristic_lead_extractor(
            website_url=website_url,
            content=content,
            source_urls=source_urls,
            hint_emails=hint_emails,
            hint_phones=hint_phones,
        )

    def _reduce_inputs_context(self, inputs: Dict[str, Any], max_chars: int = 4500) -> Dict[str, Any]:
        """Intelligently reduces oversized prompt inputs while preserving structure."""
        reduced = dict(inputs)
        user_prompt = reduced.get("user_prompt")
        if isinstance(user_prompt, str) and len(user_prompt) > max_chars:
            original_len = len(user_prompt)
            head_len = int(max_chars * 0.7)
            tail_len = max_chars - head_len - 40
            if tail_len > 100:
                reduced["user_prompt"] = (
                    user_prompt[:head_len]
                    + "\n...[context truncated for size]...\n"
                    + user_prompt[-tail_len:]
                )
            else:
                reduced["user_prompt"] = user_prompt[:max_chars]
            logger.info(
                "Context reduction performed | original_chars=%d | reduced_chars=%d",
                original_len,
                len(reduced["user_prompt"]),
            )
        return reduced

    def _invoke_structured_chain(self, prompt, inputs, parser):
        """
        Executes a prompt chain with primary LLM, handling 413 (Request too large)
        via context reduction + single retry, and 429 quota errors via fallback model
        with sticky model demotion.
        """
        if getattr(self, "is_quota_exhausted", False) or not self._primary_llm:
            logger.debug("Skipping LLM invocation: quota is marked exhausted or model is unavailable.")
            return None

        # Pre-flight context budget check (safe budget: 6000 chars for user_prompt)
        safe_inputs = self._reduce_inputs_context(inputs, max_chars=6000)
        context_size = sum(len(str(v)) for v in safe_inputs.values())
        logger.info(
            "Invoking LLM | model='%s' | context_chars=%d",
            self.model,
            context_size,
        )

        # Try primary model
        try:
            chain = prompt | self._primary_llm | parser
            return chain.invoke(safe_inputs)
        except Exception as e:
            err_str = str(e)
            err_lower = err_str.lower()
            is_rate_limit = "429" in err_str or "rate_limit" in err_lower or "quota" in err_lower
            is_too_large = "413" in err_str or "request too large" in err_lower or "payload too large" in err_lower

            logger.warning(
                "Primary LLM invocation failed | model='%s' | error_type=%s | detail=%s",
                self.model,
                type(e).__name__,
                err_str[:120],
            )

            # Handle 413 Request Too Large: reduce context and retry once
            if is_too_large:
                reduced_inputs = self._reduce_inputs_context(safe_inputs, max_chars=2500)
                try:
                    chain = prompt | self._primary_llm | parser
                    return chain.invoke(reduced_inputs)
                except Exception as retry_err:
                    logger.warning(
                        "Reduced-context retry failed on model '%s': %s",
                        self.model,
                        str(retry_err)[:120],
                    )
                    safe_inputs = reduced_inputs

            # If rate limit or 413/other failure and fallback model exists, try fallback
            if (is_rate_limit or is_too_large) and self._fallback_llm:
                logger.info(
                    "Fallback model activated | fallback_model='%s' | reason=%s",
                    self.fallback_model,
                    "429_rate_limit" if is_rate_limit else "413_too_large",
                )
                if is_rate_limit:
                    # Sticky fallback only for rate limits
                    self._primary_llm = self._fallback_llm
                    self.model = self.fallback_model
                    self._fallback_llm = None
                    target_llm = self._primary_llm
                else:
                    target_llm = self._fallback_llm

                try:
                    chain = prompt | target_llm | parser
                    return chain.invoke(safe_inputs)
                except Exception as fb_err:
                    fb_err_str = str(fb_err)
                    logger.error("Fallback model '%s' also failed: %s", self.fallback_model or self.model, fb_err_str[:120])
                    if "429" in fb_err_str or "rate_limit" in fb_err_str.lower() or "quota" in fb_err_str.lower():
                        self.is_quota_exhausted = True
                        self._primary_llm = None
                        self.last_error = "AI provider rate limit reached (HTTP 429). Switched to deterministic rule-based analysis."
            elif is_rate_limit:
                self.is_quota_exhausted = True
                self._primary_llm = None
                self.last_error = "AI provider rate limit reached (HTTP 429). Switched to deterministic rule-based analysis."

            return None

    def _heuristic_query_generator(self, request: AutonomousDiscoveryRequest) -> List[str]:
        """Generates domain-relevant queries heuristically."""
        org_type = request.organization_type or "hospital pathology laboratory clinical research"
        location = request.location or ""
        keywords = " ".join(request.keywords) if request.keywords else ""
        interest = request.product_service_interest or ""

        queries = [
            f"{org_type} {location} official website {keywords}".strip(),
            f"top {org_type} directory {location} {interest}".strip(),
            f"{org_type} clinical services departments {location}".strip(),
        ]
        return [re.sub(r"\s+", " ", q) for q in queries]

    def _heuristic_query_refinement(self, request: AutonomousDiscoveryRequest) -> List[str]:
        """Generates refined queries heuristically."""
        base_type = request.organization_type or "Healthcare"
        loc = request.location or ""
        return [
            f"{base_type} accredited directory {loc} official site",
            f"top {base_type} clinical trials research facilities {loc}",
        ]

    def _heuristic_lead_extractor(
        self,
        website_url: str,
        content: str,
        source_urls: List[str],
        hint_emails: Optional[List[str]] = None,
        hint_phones: Optional[List[str]] = None,
    ) -> LeadRecord:
        """Heuristic rule-based lead extractor for offline tests and fallback."""
        from urllib.parse import urlparse
        domain = urlparse(website_url).netloc.replace("www.", "")
        org_name = domain.split(".")[0].replace("-", " ").title()

        content_lower = content.lower()
        if "hospital" in content_lower or "medical center" in content_lower:
            org_type = "Hospital & Medical Center"
        elif "pathology" in content_lower or "diagnostic" in content_lower:
            org_type = "Diagnostic & Pathology Laboratory"
        elif "distributor" in content_lower or "supply" in content_lower:
            org_type = "Pharmaceutical Distributor"
        elif "research" in content_lower or "institute" in content_lower:
            org_type = "Research Institution"
        else:
            org_type = "Life Sciences Organization"

        services = []
        for kw in ["Clinical Trials", "Molecular Diagnostics", "Oncology", "Pathology", "Genomics", "Pharmacology"]:
            if kw.lower() in content_lower:
                services.append(kw)

        lead = LeadRecord(
            organization_name=org_name,
            organization_type=org_type,
            description=f"{org_name} is an active {org_type} operating in the life sciences sector.",
            website=website_url,
            business_email=hint_emails[0] if hint_emails else None,
            business_phone=hint_phones[0] if hint_phones else None,
            services=services or ["Healthcare & Clinical Services"],
            pharmaceutical_relevance="High" if len(services) >= 2 else "Medium",
            relevance_summary=f"Specializes in {', '.join(services) if services else 'life sciences operations'} relevant for pharmaceutical collaboration.",
            source_urls=source_urls,
        )
        return DataValidationTool.validate_and_normalize(lead)

    def classify_lead_entity(self, lead: LeadRecord) -> LeadClassification:
        """
        Classifies an entity lead using LLM with structured output,
        or falls back to a deterministic rule-based heuristic when AI is unavailable.
        """
        if self.is_available:
            from langchain_core.output_parsers import PydanticOutputParser
            from langchain_core.prompts import ChatPromptTemplate

            parser = PydanticOutputParser(pydantic_object=LeadClassification)
            prompt_text = CLASSIFY_SINGLE_LEAD_PROMPT.format(
                organization_name=lead.organization_name,
                organization_type=lead.organization_type or "Unknown",
                website=lead.website or "N/A",
                description=(lead.description or "")[:1500],
                services=", ".join(lead.services) if lead.services else "None stated",
                departments=", ".join(lead.departments) if lead.departments else "None stated",
                products_or_technologies=", ".join(lead.products_or_technologies) if lead.products_or_technologies else "None stated",
                pharmaceutical_relevance=lead.pharmaceutical_relevance or "N/A",
                relevance_summary=lead.relevance_summary or "N/A",
            )

            prompt = ChatPromptTemplate.from_messages([
                ("system", f"{CLASSIFICATION_SYSTEM_PROMPT}\nYou must respond ONLY with a valid JSON object matching this schema:\n{{format_instructions}}"),
                ("human", "{user_prompt}"),
            ]).partial(format_instructions=parser.get_format_instructions())

            classification = self._invoke_structured_chain(prompt, {"user_prompt": prompt_text}, parser)
            if classification and isinstance(classification, LeadClassification):
                return self._validate_and_sanitize_classification(lead, classification)

        return self._heuristic_lead_classifier(lead)

    def _validate_and_sanitize_classification(
        self, lead: LeadRecord, classification: LeadClassification
    ) -> LeadClassification:
        """
        Validates LLM classification against extracted factual evidence to prevent obvious mismatches
        (e.g., a hospital with acute inpatient care classified as a Research Institution/CRO).
        """
        name = (lead.organization_name or "").lower()
        desc = (lead.description or "").lower()
        org_type = (lead.organization_type or "").lower()
        services = [s.lower() for s in (lead.services or [])]
        departments = [d.lower() for d in (lead.departments or [])]
        combined = f"{name} {desc} {org_type} {' '.join(services)} {' '.join(departments)}"

        # 1. Hospital validation:
        # If the name, description, services, or org_type state 'hospital', 'multispeciality', 'medical center',
        # 'healthcare provider', or inpatient departments (cardiology, surgery, oncology, emergency, pediatrics),
        # it MUST be classified as HOSPITAL, never as Research Institution/CRO or Doctor merely for running trials.
        hospital_keywords = [
            "hospital", "hospitals", "medical center", "healthcare network", "health system",
            "multispeciality", "multi-specialty", "inpatient", "icu", "emergency care"
        ]
        is_hospital_entity = any(h in name or h in desc or h in org_type for h in hospital_keywords) or (
            any(dept in combined for dept in ["cardiology", "oncology", "nephrology", "surgery", "pediatrics", "orthopedics"]) and
            any(s in combined for s in ["inpatient", "clinical services", "patient care", "emergency", "surgery", "treatment"])
        )
        if is_hospital_entity and classification.entity_type in (EntityType.RESEARCH_INSTITUTION_CRO, EntityType.DOCTOR, EntityType.CLINIC):
            logger.info("Classification validation adjusted entity '%s' from %s to Hospital", lead.organization_name, classification.entity_type)
            classification.entity_type = EntityType.HOSPITAL
            if "hospital" not in classification.entity_subtype.lower():
                classification.entity_subtype = "Multi-Specialty Healthcare Hospital"
            classification.reason = f"Validated as Hospital based on clinical care infrastructure and patient services ({lead.organization_name})."
            if lead.organization_name and lead.organization_name not in classification.evidence:
                classification.evidence.append(lead.organization_name)

        # 2. Medical College validation:
        # If clearly an academic medical college/teaching hospital, ensure Medical College is selected over generic Hospital
        if any(mc in name for mc in ["medical college", "medical institute", "institute of medical sciences", "school of medicine", "medical university"]):
            if classification.entity_type not in (EntityType.MEDICAL_COLLEGE, EntityType.HOSPITAL):
                classification.entity_type = EntityType.MEDICAL_COLLEGE
                classification.entity_subtype = "Medical College & Teaching Institution"

        # 3. Doctor validation:
        # An organization with multiple departments or multi-bed facilities cannot be a single Doctor
        if classification.entity_type == EntityType.DOCTOR and (len(departments) >= 2 or len(services) >= 3 or is_hospital_entity):
            classification.entity_type = EntityType.CLINIC if not is_hospital_entity else EntityType.HOSPITAL
            classification.entity_subtype = "Specialty Polyclinic / Medical Center" if not is_hospital_entity else "Multi-Specialty Hospital"
            classification.reason = "Organization facilities and department structure indicate institutional clinic/hospital rather than single doctor."

        # 4. Calibration: If evidence is empty or minimal, do not allow arbitrarily high confidence
        if not classification.evidence or len(classification.evidence) == 0:
            classification.confidence = min(0.60, classification.confidence)

        return classification

    def _heuristic_lead_classifier(self, lead: LeadRecord) -> LeadClassification:
        """
        Deterministic, rule-based classification heuristic for offline testing,
        edge cases, and AI quota failure scenarios. Never invents facts.
        """
        name = (lead.organization_name or "").lower()
        desc = (lead.description or "").lower()
        org_type = (lead.organization_type or "").lower()
        services_text = " ".join(lead.services).lower() if lead.services else ""
        dept_text = " ".join(lead.departments).lower() if lead.departments else ""
        prod_text = " ".join(lead.products_or_technologies).lower() if lead.products_or_technologies else ""
        combined = f"{name} {desc} {org_type} {services_text} {dept_text} {prod_text}".strip()

        if not combined or len(combined) < 5:
            return LeadClassification(
                entity_type=EntityType.UNKNOWN,
                entity_subtype="Unspecified Entity",
                confidence=0.0,
                reason="Insufficient evidence or empty profile information.",
                evidence=[],
            )

        # 1. Hospital (Prioritize when name or org type explicitly indicates a hospital/healthcare network)
        if any(k in name for k in ["hospital", "medical center", "healthcare network", "multispecialty hospital"]) or org_type in ["hospital", "hospitals"]:
            return LeadClassification(
                entity_type=EntityType.HOSPITAL,
                entity_subtype="Multi-Specialty Healthcare Hospital",
                confidence=0.90,
                reason="Organization name and profile identify entity as a multi-specialty hospital.",
                evidence=[lead.organization_name],
            )

        # 2. Medical College
        if any(k in combined for k in ["medical college", "medical university", "faculty of medicine", "teaching hospital", "school of medicine"]):
            return LeadClassification(
                entity_type=EntityType.MEDICAL_COLLEGE,
                entity_subtype="Medical College & Teaching Institution",
                confidence=0.92,
                reason="Organization name or profile indicates a medical educational institution.",
                evidence=[lead.organization_name],
            )

        # 3. Research Institution / CRO (Only when not an acute care hospital)
        if any(k in combined for k in ["cro", "contract research", "research institute", "clinical research center", "clinical trial center", "biomedical research", "institute of science"]):
            return LeadClassification(
                entity_type=EntityType.RESEARCH_INSTITUTION_CRO,
                entity_subtype="Contract Research Organization / Research Institute",
                confidence=0.88,
                reason="Profile demonstrates dedicated clinical trial or scientific research operations.",
                evidence=[lead.organization_name],
            )

        # 3. Diagnostic Laboratory
        if any(k in combined for k in ["diagnostic", "pathology", "clinical lab", "molecular lab", "testing laboratory", "genomics lab"]):
            return LeadClassification(
                entity_type=EntityType.DIAGNOSTIC_LABORATORY,
                entity_subtype="Diagnostic & Pathology Laboratory",
                confidence=0.90,
                reason="Entity operates medical diagnostics, pathology, or laboratory testing services.",
                evidence=[lead.organization_name],
            )

        # 4. Pharmacy
        if any(k in combined for k in ["pharmacy", "chemist", "drugstore", "apothecary", "retail pharmacy"]):
            return LeadClassification(
                entity_type=EntityType.PHARMACY,
                entity_subtype="Retail / Community Pharmacy",
                confidence=0.88,
                reason="Entity identified as dispensing pharmaceuticals directly to consumers.",
                evidence=[lead.organization_name],
            )

        # 5. Wholesaler
        if any(k in combined for k in ["wholesaler", "wholesale medicine", "bulk drug trader", "wholesale pharmaceuticals", "stockist"]):
            return LeadClassification(
                entity_type=EntityType.WHOLESALER,
                entity_subtype="Pharmaceutical Wholesaler & Stockist",
                confidence=0.85,
                reason="Entity operates wholesale supply and bulk trade of medicines.",
                evidence=[lead.organization_name],
            )

        # 6. Distributor
        if any(k in combined for k in ["distributor", "distribution", "supply chain", "pharma logistics", "c&f agent"]):
            return LeadClassification(
                entity_type=EntityType.DISTRIBUTOR,
                entity_subtype="Pharmaceutical Distributor & Logistics",
                confidence=0.85,
                reason="Entity operates distribution networks for pharmaceutical or medical supplies.",
                evidence=[lead.organization_name],
            )

        # 7. Pharmaceutical Company
        if any(k in combined for k in ["pharmaceutical", "pharma company", "drug manufacturer", "api manufacturer", "biotech", "therapeutics", "formulation", "laboratories ltd", "pharma ltd"]):
            return LeadClassification(
                entity_type=EntityType.PHARMACEUTICAL_COMPANY,
                entity_subtype="Pharmaceutical & Therapeutics Manufacturer",
                confidence=0.88,
                reason="Entity is engaged in drug manufacturing, formulations, or therapeutic development.",
                evidence=[lead.organization_name],
            )

        # 8. Other (e.g. IT software, consulting, leasing, marketing for hospitals/pharma)
        if any(k in combined for k in ["software", "saas", "ehr", "billing software", "it solutions", "cloud solutions", "marketing agency", "recruitment"]):
            return LeadClassification(
                entity_type=EntityType.OTHER,
                entity_subtype="Healthcare Technology / Ancillary Services",
                confidence=0.85,
                reason="Entity provides ancillary, software, or technology services to healthcare/pharma organizations.",
                evidence=[lead.organization_name],
            )

        # 9. Hospital (Catch general hospital references in description or services)
        if any(k in combined for k in ["hospital", "medical center", "healthcare network", "multispecialty hospital", "inpatient care", "emergency department"]):
            return LeadClassification(
                entity_type=EntityType.HOSPITAL,
                entity_subtype="Multi-Specialty Healthcare Hospital",
                confidence=0.88,
                reason="Entity identified as an inpatient healthcare and hospital facility.",
                evidence=[lead.organization_name],
            )

        # 10. Doctor
        if any(k in combined for k in ["dr.", "doctor", "physician", "surgeon", "consultant"]):
            return LeadClassification(
                entity_type=EntityType.DOCTOR,
                entity_subtype="Individual Medical Practitioner / Specialist",
                confidence=0.80,
                reason="Entity profile indicates an individual physician or doctor.",
                evidence=[lead.organization_name],
            )

        # 11. Clinic
        if any(k in combined for k in ["clinic", "polyclinic", "dispensary", "health center", "outpatient"]):
            return LeadClassification(
                entity_type=EntityType.CLINIC,
                entity_subtype="Outpatient Medical Clinic",
                confidence=0.85,
                reason="Entity provides outpatient clinical consultations or specialized healthcare services.",
                evidence=[lead.organization_name],
            )

        # 12. Default fallback: Unknown
        return LeadClassification(
            entity_type=EntityType.UNKNOWN,
            entity_subtype="Unclassified Healthcare Entity",
            confidence=0.40,
            reason="Available factual evidence is insufficient or does not cleanly match known categories.",
            evidence=[lead.organization_name] if lead.organization_name else [],
        )

    def analyze_lead_potential(
        self,
        lead: LeadRecord,
        context: Optional[str] = None,
        network_connections: Optional[List[NetworkConnection]] = None,
    ) -> LeadPotential:
        """
        Evaluates business potential, priority, and network intelligence for a lead using LLM,
        or falls back to a deterministic rule-based heuristic when AI is unavailable or quota-limited.
        """
        if self.is_available:
            from langchain_core.output_parsers import PydanticOutputParser
            from langchain_core.prompts import ChatPromptTemplate

            parser = PydanticOutputParser(pydantic_object=LeadPotential)
            
            # Format entity type and subtype from classification if present
            entity_type_str = lead.classification.entity_type.value if lead.classification else lead.organization_type or "Unknown"
            entity_subtype_str = lead.classification.entity_subtype if lead.classification else "N/A"
            contact_str = lead.public_contact_person or "Not specified"
            designation_str = lead.designation or "Not specified"
            
            # Format external network connections context if provided
            conn_context_str = ""
            if network_connections:
                conn_lines = [
                    f"- {c.entity_name} ({c.relationship_type.value}, Verified={c.verified}): {c.evidence}"
                    for c in network_connections
                ]
                conn_context_str = "DISCOVERED EXTERNAL NETWORK CONNECTIONS:\n" + "\n".join(conn_lines)

            source_notes = context or "; ".join(lead.source_urls) if lead.source_urls else "Discovered via public web"
            if conn_context_str:
                source_notes = f"{source_notes}\n{conn_context_str}"

            prompt_text = POTENTIAL_ANALYSIS_PROMPT.format(
                organization_name=lead.organization_name,
                entity_type=entity_type_str,
                entity_subtype=entity_subtype_str,
                description=(lead.description or "")[:1200],
                website=lead.website or "N/A",
                services=", ".join(lead.services[:10]) if lead.services else "None listed",
                departments=", ".join(lead.departments[:10]) if lead.departments else "None listed",
                products=", ".join(lead.products_or_technologies[:10]) if lead.products_or_technologies else "None listed",
                city=lead.city or "Unknown",
                state=lead.state or "Unknown",
                country=lead.country or "India",
                contact_person=contact_str,
                designation=designation_str,
                relevance_summary=(lead.relevance_summary or "")[:400],
                source_notes=source_notes[:600],
                format_instructions="",
            )

            prompt = ChatPromptTemplate.from_messages([
                ("system", f"{POTENTIAL_SYSTEM_PROMPT}\nYou must respond ONLY with a valid JSON object matching this schema:\n{{format_instructions}}"),
                ("human", "{user_prompt}"),
            ]).partial(format_instructions=parser.get_format_instructions())

            potential = self._invoke_structured_chain(prompt, {"user_prompt": prompt_text}, parser)
            if potential and isinstance(potential, LeadPotential):
                # Ensure verified network connections from external discovery are incorporated
                potential = self._merge_discovered_connections(
                    potential, network_connections or [], lead
                )
                potential.analysis_source = "LLM"
                return potential

        return self._heuristic_lead_scorer(lead, external_connections=network_connections)

    def calibrate_confidence(
        self,
        lead: LeadRecord,
        verified_connections_count: int,
        unverified_connections_count: int,
    ) -> tuple[float, str]:
        """
        Calculates an objective, evidence-based confidence score (0.0 to 1.0) and
        transparent explanation basis reflecting data completeness, source reliability,
        independent findings, and verified relationships.
        Prevents unjustified 85-95% confidence when evidence is sparse or indirect.
        """
        basis_factors = []
        score = 0.25  # Baseline for discovering the entity record

        # 1. Official website presence & verifiable domain
        if lead.website:
            score += 0.15
            basis_factors.append("verified official domain")
        else:
            score -= 0.05
            basis_factors.append("missing official website")

        # 2. Key contact & reachability channels
        has_email = bool(lead.business_email)
        has_phone = bool(lead.business_phone)
        has_contact = bool(lead.public_contact_person)
        if (has_email or has_phone) and has_contact:
            score += 0.15
            basis_factors.append("leadership & direct contact channels confirmed")
        elif has_email or has_phone:
            score += 0.10
            basis_factors.append("general contact info present")
        else:
            score -= 0.10
            basis_factors.append("no direct contact channels")

        # 3. Independent capabilities (services & departments)
        service_count = len(lead.services)
        dept_count = len(lead.departments)
        if service_count >= 3 or dept_count >= 3:
            score += 0.15
            basis_factors.append(f"{service_count + dept_count} documented clinical/scientific capabilities")
        elif service_count >= 1 or dept_count >= 1:
            score += 0.08
            basis_factors.append(f"{service_count + dept_count} stated capabilities")
        else:
            score -= 0.10
            basis_factors.append("minimal capability details")

        # 4. Verified external relationships bonus
        if verified_connections_count >= 2:
            score += 0.15
            basis_factors.append(f"{verified_connections_count} independently verified external business relationships")
        elif verified_connections_count == 1:
            score += 0.10
            basis_factors.append("1 verified external relationship")
        else:
            score -= 0.05
            if unverified_connections_count > 0:
                basis_factors.append(f"zero verified external relationships discovered ({unverified_connections_count} unverified mentions)")
            else:
                basis_factors.append("zero verified external relationships discovered")

        # 5. Agent 2 Classification evidence support
        if lead.classification and lead.classification.confidence >= 0.85:
            score += 0.05
            basis_factors.append("high-confidence entity classification")
        elif not lead.classification or lead.classification.confidence < 0.6:
            score -= 0.05
            basis_factors.append("low-confidence entity classification")

        # 6. Penalty for weak or sparse descriptions
        desc_len = len(lead.description or "")
        if desc_len < 60:
            score -= 0.08
            basis_factors.append("short or indirect overview description")

        # Cap confidence without verified external partnerships at 0.75
        if verified_connections_count == 0:
            score = min(0.75, score)

        # Clamp between 0.15 and 0.95
        calibrated = round(max(0.15, min(0.95, score)), 2)
        basis_text = f"Calibrated {int(calibrated * 100)}% based on: {'; '.join(basis_factors)}."
        return calibrated, basis_text

    def _merge_discovered_connections(
        self, potential: LeadPotential, external_connections: List[NetworkConnection], lead: LeadRecord
    ) -> LeadPotential:
        """Merges external discovered network connections, ensures Network Impact text consistency,
        re-calibrates network score and confidence, and adds transparent score breakdown."""
        existing_conns = list(potential.network_connections)
        existing_names = {c.entity_name.lower().strip() for c in existing_conns}

        for ext in external_connections:
            if ext.entity_name.lower().strip() not in existing_names:
                existing_conns.append(ext)
                existing_names.add(ext.entity_name.lower().strip())

        potential.network_connections = existing_conns

        # Count verified external vs unverified vs internal branches
        verified_external = [
            c for c in existing_conns
            if c.verified and c.relationship_type != NetworkRelationshipType.INTERNAL_BRANCH
        ]
        unverified_conns = [
            c for c in existing_conns
            if not c.verified and c.relationship_type != NetworkRelationshipType.INTERNAL_BRANCH
        ]
        internal_branches = [
            c for c in existing_conns
            if c.relationship_type == NetworkRelationshipType.INTERNAL_BRANCH
        ]

        verified_count = len(verified_external)

        # Baseline network potential if zero verified relationships
        if verified_count == 0:
            # Clamp network potential to baseline (max 35 for unverified/standalone)
            potential.network_potential_score = min(35, potential.network_potential_score)
            if internal_branches:
                potential.network_impact_assessment = (
                    f"Entity operates {len(internal_branches)} internal branch/satellite location(s) contributing to localized "
                    f"clinical service reach, but has 0 verified external enterprise/pharma business partnerships."
                )
            else:
                potential.network_impact_assessment = (
                    "No verified external business relationships discovered. Operates primarily as an independent unit "
                    "with localized purchasing discretion and no confirmed external multi-site leverage."
                )
        else:
            # Boost network potential score ONLY for verified external partners: +8 per verified external partner up to +20, capped at 95
            boost = min(20, verified_count * 8)
            potential.network_potential_score = max(55, min(95, potential.network_potential_score + boost))
            partner_names = ", ".join([c.entity_name for c in verified_external[:3]])
            potential.network_impact_assessment = (
                f"Engagement opens access to {verified_count} verified external network relationship(s) "
                f"({partner_names}), unlocking credible secondary adoption and strategic collaboration channels."
            )
            potential.positive_signals.append(
                f"Network validation: {verified_count} verified external enterprise/clinical partner(s) confirmed"
            )

        # Recalculate overall score (60% Direct Potential + 40% Network Potential)
        potential.overall_score = int(round(0.6 * potential.direct_potential_score + 0.4 * potential.network_potential_score))
        potential.overall_score = max(15, min(95, potential.overall_score))

        # Strict priority badge agreement with score thresholds:
        # High: 75+, Medium: 45-74, Low: <45
        if potential.overall_score >= 75:
            potential.priority = PriorityLevel.HIGH
        elif potential.overall_score >= 45:
            potential.priority = PriorityLevel.MEDIUM
        else:
            potential.priority = PriorityLevel.LOW

        # Consistency guard: If overall < 75, priority CANNOT be High
        if potential.overall_score < 75 and potential.priority == PriorityLevel.HIGH:
            potential.priority = PriorityLevel.MEDIUM
        elif potential.overall_score < 45 and potential.priority != PriorityLevel.LOW:
            potential.priority = PriorityLevel.LOW

        # Calibrate confidence score: if verified_count == 0, confidence must not exceed 0.75
        calibrated_conf, conf_basis = self.calibrate_confidence(
            lead=lead,
            verified_connections_count=verified_count,
            unverified_connections_count=len(unverified_conns),
        )
        if verified_count == 0:
            calibrated_conf = min(0.75, calibrated_conf)
        potential.confidence_score = calibrated_conf
        potential.confidence_basis = conf_basis

        # Add transparent score breakdown
        potential.score_breakdown = (
            f"Overall Score {potential.overall_score}/100 = (Direct Potential {potential.direct_potential_score} × 60%) + "
            f"(Network Potential {potential.network_potential_score} × 40%)"
        )

        return potential

    def _heuristic_lead_scorer(
        self, lead: LeadRecord, external_connections: Optional[List[NetworkConnection]] = None
    ) -> LeadPotential:
        """
        Deterministic, explainable rule-based scoring heuristic for offline testing,
        quicker evaluation, and fallback during quota exhaustion.
        """
        name = (lead.organization_name or "").lower()
        desc = (lead.description or "").lower()
        org_type = (lead.organization_type or "").lower()
        services_text = " ".join(lead.services).lower() if lead.services else ""
        dept_text = " ".join(lead.departments).lower() if lead.departments else ""
        combined = f"{name} {desc} {org_type} {services_text} {dept_text}".strip()

        direct_score = 35
        network_score = 25
        positive_signals: List[str] = []
        risk_signals: List[str] = []
        connections: List[NetworkConnection] = []

        # Classification-based baseline: conservative deterministic increments
        etype = lead.classification.entity_type if lead.classification else None

        if etype in (EntityType.HOSPITAL, EntityType.RESEARCH_INSTITUTION_CRO, EntityType.MEDICAL_COLLEGE, EntityType.PHARMACEUTICAL_COMPANY):
            direct_score += 18
            network_score += 15
            positive_signals.append(f"Institutional scale: Classified as high-capacity {etype.value if etype else 'organization'}")
        elif etype in (EntityType.DIAGNOSTIC_LABORATORY, EntityType.DISTRIBUTOR, EntityType.WHOLESALER):
            direct_score += 15
            network_score += 10
            positive_signals.append(f"Commercial volume: High operational turnover as {etype.value if etype else 'entity'}")
        elif etype in (EntityType.CLINIC, EntityType.PHARMACY):
            direct_score += 8
            network_score += 5
            positive_signals.append("Local community care provider with prescription & dispensing touchpoints")
        elif etype == EntityType.DOCTOR:
            direct_score -= 5
            network_score -= 10
            risk_signals.append("Individual practitioner: Limited direct institutional purchasing power")

        # Clinical research / clinical trials bonus
        if any(term in combined for term in ["clinical trial", "contract research", "irb approved", "clinical trial registry"]):
            direct_score += 10
            network_score += 10
            positive_signals.append("Active clinical trial / research infrastructure detected")

        # Multi-department / scale signals (modest boost, not awarding high priority alone)
        if len(lead.departments) >= 4 or len(lead.services) >= 4:
            direct_score += 8
            positive_signals.append("Documented medical capabilities across multiple clinical departments/services")

        # Group / network keywords detection (for internal profile self-reference or inferred group context)
        # Note: These self-references must NOT be treated as external verified partnerships
        network_matches = [
            ("foundation", NetworkRelationshipType.ACADEMIC_AFFILIATE),
            ("trust", NetworkRelationshipType.PARENT_ORGANIZATION),
            ("society", NetworkRelationshipType.PARENT_ORGANIZATION),
            ("university", NetworkRelationshipType.ACADEMIC_AFFILIATE),
            ("group", NetworkRelationshipType.HOSPITAL_NETWORK),
            ("chain", NetworkRelationshipType.HOSPITAL_NETWORK),
            ("network", NetworkRelationshipType.HOSPITAL_NETWORK),
            ("subsidiary", NetworkRelationshipType.SUBSIDIARY),
            ("partner", NetworkRelationshipType.PHARMA_PARTNER),
        ]
        for term, rel_type in network_matches:
            if term in combined:
                # If term is in the organization name itself (e.g. "Metro Healthcare Network"), it is internal naming
                rel_name = f"{lead.organization_name} {term.title()}" if term not in name else lead.organization_name
                is_internal_name = (term in name) or (rel_name.lower().strip() == name)
                connections.append(NetworkConnection(
                    entity_name=rel_name,
                    relationship_type=NetworkRelationshipType.INTERNAL_BRANCH if is_internal_name else rel_type,
                    verified=False,
                    evidence=f"Inferred from institutional keyword '{term}' in lead self-profile/text: {lead.organization_name}",
                    evidence_url=lead.website or (lead.source_urls[0] if lead.source_urls else None)
                ))
                positive_signals.append(f"Network indicator: Profile mentions '{term}' in institutional context")
                break

        # Contact information data quality checks
        if not lead.business_email and not lead.business_phone:
            direct_score -= 10
            risk_signals.append("Missing public business email and phone number")
        else:
            positive_signals.append("Direct contact channels (email/phone) available for commercial outreach")

        if not lead.website:
            direct_score -= 10
            risk_signals.append("No official website discovered")

        # Merge external connections if provided
        if external_connections:
            existing_names = {c.entity_name.lower().strip() for c in connections}
            for ext in external_connections:
                if ext.entity_name.lower().strip() not in existing_names:
                    connections.append(ext)
                    existing_names.add(ext.entity_name.lower().strip())

        # Distinguish verified external vs internal vs unverified
        verified_external = [
            c for c in connections
            if c.verified and c.relationship_type != NetworkRelationshipType.INTERNAL_BRANCH
        ]
        unverified_conns = [
            c for c in connections
            if not c.verified and c.relationship_type != NetworkRelationshipType.INTERNAL_BRANCH
        ]
        internal_branches = [
            c for c in connections
            if c.relationship_type == NetworkRelationshipType.INTERNAL_BRANCH
        ]
        verified_count = len(verified_external)

        if verified_count > 0:
            boost = min(20, verified_count * 8)
            network_score = max(50, min(95, network_score + boost))
            positive_signals.append(
                f"External network intelligence: {verified_count} verified partnership/network connection(s) discovered"
            )
        else:
            # Zero verified relationships: do not award high network potential. Cap at 35 in fallback mode.
            network_score = min(35, network_score)

        # In fallback mode, without verified external partnerships, overall score is conservatively bounded
        if verified_count == 0:
            # Prevent generic hospital size/capabilities from commanding High priority (> 70) without verified external proof
            direct_score = min(68, direct_score)

        # Clamp scores between 0 and 100
        direct_score = max(10, min(95, direct_score))
        network_score = max(10, min(95, network_score))

        # Overall score weighting (60% direct, 40% network)
        overall = int(round(0.6 * direct_score + 0.4 * network_score))
        overall = max(15, min(95, overall))

        # Assign priority strictly matching score thresholds:
        # High: 75+, Medium: 45-74, Low: <45
        if overall >= 75:
            priority = PriorityLevel.HIGH
        elif overall >= 45:
            priority = PriorityLevel.MEDIUM
        else:
            priority = PriorityLevel.LOW

        # Consistency guard: If overall < 75, priority CANNOT be High
        if overall < 75 and priority == PriorityLevel.HIGH:
            priority = PriorityLevel.MEDIUM
        elif overall < 45 and priority != PriorityLevel.LOW:
            priority = PriorityLevel.LOW

        # Evidence-based confidence calibration:
        # If zero verified external relationships exist, confidence must not exceed 75%
        confidence, confidence_basis = self.calibrate_confidence(
            lead=lead,
            verified_connections_count=verified_count,
            unverified_connections_count=len(unverified_conns),
        )
        if verified_count == 0:
            confidence = min(0.75, confidence)

        value_summary = (
            f"{lead.organization_name} represents a {priority.value.lower()}-priority {lead.organization_type or 'healthcare organization'} "
            f"with an overall opportunity score of {overall}/100. It demonstrates direct capability score of {direct_score}/100 "
            f"and network reach score of {network_score}/100."
        )

        opportunities = []
        if direct_score >= 60:
            opportunities.append(f"Institutional drug formulary and wholesale supply contract opportunities")
        if any("clinical" in s.lower() for s in lead.services):
            opportunities.append("Clinical research and investigative trial site collaboration")
        if not opportunities:
            opportunities.append("Targeted medical detailing and specialty therapeutic engagement")

        # Network Impact Assessment: Truthful and strictly aligned with verified evidence
        if verified_count > 0:
            partner_names = ", ".join([c.entity_name for c in verified_external[:3]])
            net_assessment = (
                f"Engagement opens access to {verified_count} verified external network relationship(s) "
                f"({partner_names}), unlocking credible secondary adoption and strategic collaboration channels."
            )
        elif internal_branches:
            net_assessment = (
                f"Entity operates {len(internal_branches)} internal branch/satellite location(s) contributing to localized "
                f"clinical service reach, but has 0 verified external enterprise/pharma business partnerships."
            )
        else:
            net_assessment = (
                "No verified external business relationships discovered. Operates primarily as an independent unit "
                "with localized purchasing discretion and no confirmed external multi-site leverage."
            )

        score_breakdown = (
            f"Overall Score {overall}/100 = (Direct Potential {direct_score} × 60%) + "
            f"(Network Potential {network_score} × 40%)"
        )

        missing_info = []
        if not lead.public_contact_person:
            missing_info.append("Key commercial decision maker or head of procurement")
        if not lead.departments:
            missing_info.append("Specific high-volume therapeutic departments")

        recommended_approach = (
            f"Initiate formal strategic partnership discussion via {lead.public_contact_person or 'executive leadership'} "
            f"focusing on core specialties: {', '.join(lead.services[:3]) if lead.services else 'clinical services'}."
            if priority == PriorityLevel.HIGH
            else f"Reach out via standard commercial channels highlighting product efficacy and distributor availability."
        )

        return LeadPotential(
            overall_score=overall,
            priority=priority,
            direct_potential_score=direct_score,
            network_potential_score=network_score,
            confidence_score=confidence,
            confidence_basis=confidence_basis,
            score_breakdown=score_breakdown,
            analysis_source="Fallback",
            positive_signals=positive_signals,
            risk_signals=risk_signals,
            network_connections=connections,
            value_summary=value_summary,
            identified_opportunities=opportunities,
            network_impact_assessment=net_assessment,
            missing_information=missing_info,
            recommended_approach=recommended_approach,
        )
