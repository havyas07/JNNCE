import os
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.api.routes import api_router
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "PharmaLead AI - AI-powered lead qualification, intelligent assignment, "
        "and opportunity acceleration system for the pharmaceutical and life sciences industry."
    ),
    debug=settings.debug,
)

# Parse configured CORS allowed origins from settings / environment
allowed_origins = [
    origin.strip()
    for origin in getattr(settings, "cors_allowed_origins", "").split(",")
    if origin.strip()
]

# Register CORSMiddleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "Accept", "X-Requested-With"],
)

# Register API routes
app.include_router(api_router)

# Mount static files and UI
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", summary="Root Endpoint (UI / API Welcome)")
def read_root(request: Request):
    """
    Serves the interactive Lead Discovery & Classification UI in web browsers (Accept: text/html),
    or returns API welcome JSON for programmatic callers / tests (Accept: application/json).
    """
    accept = request.headers.get("accept", "")
    index_path = os.path.join(static_dir, "index.html")

    # If browser requesting HTML and UI exists, serve UI
    if "text/html" in accept and os.path.exists(index_path):
        return FileResponse(index_path)

    # If requested specifically without text/html preference, check if html is preferred or return JSON
    if not accept or "*/*" in accept or "application/json" in accept:
        return {
            "message": f"Welcome to {settings.app_name} API",
            "version": settings.app_version,
            "docs_url": "/docs",
            "health_check": "/health",
            "ui_url": "/ui",
        }

    if os.path.exists(index_path):
        return FileResponse(index_path)

    return {
        "message": f"Welcome to {settings.app_name} API",
        "version": settings.app_version,
        "docs_url": "/docs",
        "health_check": "/health",
    }


@app.get("/ui", summary="Interactive Lead Intelligence UI")
def read_ui():
    """Serves the standalone interactive Lead Discovery & Classification Web UI."""
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return {"message": "UI template not found", "docs_url": "/docs"}
