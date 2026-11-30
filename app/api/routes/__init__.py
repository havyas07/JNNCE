from fastapi import APIRouter
from app.api.routes.health import router as health_router
from app.api.routes.leads import router as leads_router

# Central API router that aggregates all route modules
api_router = APIRouter()

# Register core health router
api_router.include_router(health_router)

# Register API v1 versioned endpoints
v1_router = APIRouter(prefix="/api/v1")
v1_router.include_router(leads_router)

api_router.include_router(v1_router)
