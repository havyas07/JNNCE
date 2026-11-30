from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central application configuration loaded from environment variables."""

    # Application settings
    app_name: str = "PharmaLead AI"
    app_version: str = "0.1.0"
    app_env: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = True

    # CORS configuration
    cors_allowed_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173"
    )

    # Primary LLM Provider: Groq
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str = "openai/gpt-oss-20b"

    # Search Provider: DDGS (free, no API key required) | "gemini" | "mock"
    search_provider: str = "ddgs"

    # Legacy / Secondary AI Provider Settings (kept for compatibility)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_search_grounding: bool = False
    cohere_api_key: str = ""

    # Web Exploration & Crawler controls
    crawler_max_pages_per_domain: int = 5
    crawler_max_depth: int = 2
    crawler_timeout_seconds: float = 10.0
    crawler_max_content_bytes: int = 2_097_152  # 2 MB limit per page
    crawler_rate_limit_delay: float = 0.5
    crawler_respect_robots_txt: bool = True
    crawler_user_agent: str = "PharmaLeadAI-Bot/1.0 (+https://pharmalead.ai)"
    ssrf_protection_enabled: bool = True

    # Agent Workflow settings
    agent_max_search_iterations: int = 3
    agent_max_leads_per_run: int = 10

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached instance of application settings."""
    return Settings()
