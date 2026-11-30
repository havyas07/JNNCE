import logging
from typing import List
from fastapi import APIRouter, HTTPException, status

from app.agents.lead_assignment import LeadAssignmentAgent, SalesRepresentativeRepository
from app.agents.lead_collection import LeadCollectionAgent
from app.agents.lead_potential import LeadPotentialAgent
from app.agents.lead_understanding import LeadUnderstandingAgent
from app.agents.next_action import NextActionAgent
from app.agents.opportunity_prediction import OpportunityPredictionAgent
from app.config import get_settings
from app.models.action import ActionRecommendation
from app.models.assignment import LeadAssignment, SalesRepresentative
from app.models.classification import LeadClassification
from app.models.lead import LeadRecord
from app.models.potential import LeadPotential
from app.models.prediction import OpportunityPrediction
from app.models.requests import (
    AutonomousDiscoveryRequest,
    LeadCollectionResponse,
    ProviderStatusResponse,
    UrlScrapeRequest,
)
from app.tools.ssrf_guard import SSRFSecurityError, validate_url_safety

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/leads", tags=["Lead Collection"])


@router.get(
    "/status",
    response_model=ProviderStatusResponse,
    summary="Lead Collection Provider & Health Status",
)
def get_lead_collection_status():
    """Returns the configuration, model status, search provider, and guard health."""
    settings = get_settings()
    has_groq = bool(settings.groq_api_key and settings.groq_api_key.strip())
    has_gemini = bool(settings.gemini_api_key and settings.gemini_api_key.strip())

    active_llm = "groq" if has_groq else ("gemini" if has_gemini else "heuristic")

    return ProviderStatusResponse(
        status="healthy",
        groq_configured=has_groq,
        groq_model=settings.groq_model,
        groq_fallback_model=settings.groq_fallback_model,
        active_llm_provider=active_llm,
        gemini_configured=has_gemini,
        gemini_model=settings.gemini_model,
        gemini_search_grounding=settings.gemini_search_grounding,
        search_provider=settings.search_provider,
        ssrf_protection_enabled=settings.ssrf_protection_enabled,
        supported_modes=["autonomous_discovery", "url_scraping"],
    )


@router.post(
    "/discover",
    response_model=LeadCollectionResponse,
    summary="Autonomous AI Lead Discovery",
)
def discover_leads(request: AutonomousDiscoveryRequest):
    """
    Autonomously discovers pharmaceutical and life-sciences leads using web search and exploration.
    The agent determines search queries, identifies candidate organizations, crawls relevant
    pages, extracts structured leads, and verifies data completeness.
    """
    try:
        agent = LeadCollectionAgent()
        response = agent.run_autonomous_discovery(request)
        return response
    except Exception as e:
        logger.error("Autonomous lead discovery encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lead discovery failed: {str(e)}",
        )


@router.post(
    "/scrape-url",
    response_model=LeadCollectionResponse,
    summary="Targeted Website Lead Scraping",
)
def scrape_url_lead(request: UrlScrapeRequest):
    """
    Explores a user-provided organization website (homepage and relevant internal pages)
    and extracts a verified, structured lead record.
    """
    settings = get_settings()
    # Validate URL against SSRF rules before handing to agent
    if settings.ssrf_protection_enabled:
        is_safe, error_reason = validate_url_safety(request.url)
        if not is_safe:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"URL rejected by security policies: {error_reason}",
            )

    try:
        agent = LeadCollectionAgent()
        response = agent.run_url_scraping(request)
        return response
    except Exception as e:
        logger.error("URL lead scraping encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"URL scraping failed: {str(e)}",
        )


@router.post(
    "/classify",
    response_model=LeadClassification,
    summary="Classify a Single Lead Entity (Agent 2)",
)
def classify_lead(lead: LeadRecord):
    """
    Direct endpoint for Agent 2: Lead Understanding & Classification.
    Analyzes entity name, services, departments, and description to categorize it
    into Hospital, Doctor, Clinic, Diagnostic Laboratory, Pharmacy, Distributor,
    Wholesaler, Pharmaceutical Company, Research Institution/CRO, Medical College, Other, or Unknown.
    """
    try:
        agent = LeadUnderstandingAgent()
        return agent.classify_lead(lead)
    except Exception as e:
        logger.error("Lead classification encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Classification failed: {str(e)}",
        )


@router.post(
    "/classify-batch",
    response_model=List[LeadRecord],
    summary="Batch Classify Multiple Leads (Agent 2)",
)
def classify_leads_batch(leads: List[LeadRecord]):
    """
    Batch endpoint for Agent 2: Enriches a list of leads with classifications.
    """
    try:
        agent = LeadUnderstandingAgent()
        return agent.classify_and_enrich_leads(leads)
    except Exception as e:
        logger.error("Batch lead classification encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch classification failed: {str(e)}",
        )


@router.post(
    "/analyze-potential",
    response_model=LeadPotential,
    summary="Analyze Lead Potential & Network Intelligence (Agent 3)",
)
def analyze_lead_potential(lead: LeadRecord):
    """
    Direct endpoint for Agent 3: Lead Potential & Network Intelligence.
    Analyzes business potential, priority score (Low/Medium/High), and discovers
    publicly verifiable or inferred network connections and affiliations.
    """
    try:
        agent = LeadPotentialAgent()
        return agent.analyze_lead(lead)
    except Exception as e:
        logger.error("Lead potential analysis encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Potential analysis failed: {str(e)}",
        )


@router.post(
    "/analyze-potential-batch",
    response_model=List[LeadRecord],
    summary="Batch Analyze Lead Potential (Agent 3)",
)
def analyze_lead_potential_batch(leads: List[LeadRecord]):
    """
    Batch endpoint for Agent 3: Enriches a list of leads with business potential and network intelligence.
    """
    try:
        agent = LeadPotentialAgent()
        return agent.analyze_and_enrich_leads(leads)
    except Exception as e:
        logger.error("Batch lead potential analysis encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch potential analysis failed: {str(e)}",
        )


@router.get(
    "/representatives",
    response_model=List[SalesRepresentative],
    summary="List All Sales Representatives (Agent 4)",
)
def list_sales_representatives():
    """
    Returns all registered sales representatives, their territories, expertise,
    capacity, and current workload status.
    """
    repo = SalesRepresentativeRepository()
    return repo.get_all()


@router.post(
    "/assign",
    response_model=LeadAssignment,
    summary="Assign Best Sales Representative to a Single Lead (Agent 4)",
)
def assign_sales_rep(lead: LeadRecord):
    """
    Direct endpoint for Agent 4: Lead Assignment & Sales Representative Matching.
    Evaluates eligible representatives against Location (35%), Expertise (35%),
    Workload Balance (20%), and Availability (10%).
    """
    try:
        agent = LeadAssignmentAgent()
        return agent.assign_lead(lead, update_workload=False)
    except Exception as e:
        logger.error("Lead assignment encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lead assignment failed: {str(e)}",
        )


@router.post(
    "/assign-batch",
    response_model=List[LeadRecord],
    summary="Batch Assign Sales Representatives Across Multiple Leads (Agent 4)",
)
def assign_sales_rep_batch(leads: List[LeadRecord]):
    """
    Batch endpoint for Agent 4: Iteratively assigns sales representatives across a list of leads,
    balancing workloads to prevent single-rep overload.
    """
    try:
        agent = LeadAssignmentAgent()
        return agent.assign_and_enrich_leads(leads, update_workload=True)
    except Exception as e:
        logger.error("Batch lead assignment encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch lead assignment failed: {str(e)}",
        )


@router.post(
    "/recommend-action",
    response_model=ActionRecommendation,
    summary="Recommend Next Best Action for a Single Lead (Agent 5)",
)
def recommend_next_action(lead: LeadRecord):
    """
    Direct endpoint for Agent 5: Next Best Action Recommendation.
    Determines the single most appropriate action (Call, Email, Schedule Meeting,
    Follow Up, or Research First) based on lead potential, contact channels,
    entity type, and assigned representative context.
    """
    try:
        agent = NextActionAgent()
        return agent.recommend_action(lead)
    except Exception as e:
        logger.error("Next action recommendation encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Next action recommendation failed: {str(e)}",
        )


@router.post(
    "/recommend-action-batch",
    response_model=List[LeadRecord],
    summary="Batch Recommend Next Best Action Across Multiple Leads (Agent 5)",
)
def recommend_next_action_batch(leads: List[LeadRecord]):
    """
    Batch endpoint for Agent 5: Enriches a list of leads with next best actions.
    """
    try:
        agent = NextActionAgent()
        return agent.recommend_and_enrich_leads(leads)
    except Exception as e:
        logger.error("Batch next action recommendation encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch next action recommendation failed: {str(e)}",
        )


@router.post(
    "/predict-opportunity",
    response_model=OpportunityPrediction,
    summary="Predict Business Opportunity for a Single Lead (Agent 6)",
)
def predict_opportunity(lead: LeadRecord):
    """
    Direct endpoint for Agent 6: Business Opportunity Prediction.
    Evaluates commercial conversion likelihood, pipeline status, and loss risks
    synthesizing outputs from Agents 1 through 5.
    """
    try:
        agent = OpportunityPredictionAgent()
        return agent.predict_opportunity(lead)
    except Exception as e:
        logger.error("Opportunity prediction encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Opportunity prediction failed: {str(e)}",
        )


@router.post(
    "/predict-opportunity-batch",
    response_model=List[LeadRecord],
    summary="Batch Predict Business Opportunity Across Multiple Leads (Agent 6)",
)
def predict_opportunity_batch(leads: List[LeadRecord]):
    """
    Batch endpoint for Agent 6: Enriches a list of leads with business opportunity predictions.
    """
    try:
        agent = OpportunityPredictionAgent()
        return agent.predict_and_enrich_leads(leads)
    except Exception as e:
        logger.error("Batch opportunity prediction encountered an error: %s", e, exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch opportunity prediction failed: {str(e)}",
        )
