from unittest.mock import MagicMock, patch
import pytest

from app.models.lead import DiscoverySource
from app.services.search.gemini_grounding import GeminiGroundingSearchProvider
from app.services.search.service import SearchService


def test_gemini_search_provider_initialization():
    """Verify provider initializes with configured model and settings."""
    provider = GeminiGroundingSearchProvider(api_key="test-key", model="gemini-3.5-flash", grounding_enabled=True)
    assert provider.api_key == "test-key"
    assert provider.model == "gemini-3.5-flash"
    assert provider.grounding_enabled is True


def test_gemini_search_provider_missing_key():
    """Verify provider safely returns empty list and sets error when API key is missing."""
    provider = GeminiGroundingSearchProvider(api_key="")
    results = provider.search("hospitals in Boston")
    assert results == []
    assert provider.last_error == "Gemini API key is not configured"


def test_gemini_search_provider_native_grounding_success():
    """Verify provider successfully parses grounding chunks and extracts URLs."""
    provider = GeminiGroundingSearchProvider(api_key="test-key", model="gemini-3.5-flash", grounding_enabled=True)

    # Mock candidate with grounding metadata
    mock_chunk1 = MagicMock()
    mock_chunk1.web.uri = "https://www.bostonchildrens.org"
    mock_chunk1.web.title = "Boston Children's Hospital"

    mock_chunk2 = MagicMock()
    mock_chunk2.web.uri = "https://www.massgeneralbrigham.org"
    mock_chunk2.web.title = "Mass General Brigham"

    mock_meta = MagicMock()
    mock_meta.grounding_chunks = [mock_chunk1, mock_chunk2]

    mock_candidate = MagicMock()
    mock_candidate.grounding_metadata = mock_meta

    mock_response = MagicMock()
    mock_response.candidates = [mock_candidate]

    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = mock_response
        mock_client_cls.return_value = mock_client

        results = provider.search("Children's hospitals Boston", max_results=5)

        assert len(results) == 2
        assert results[0].url == "https://www.bostonchildrens.org"
        assert results[0].title == "Boston Children's Hospital"
        assert results[1].url == "https://www.massgeneralbrigham.org"


def test_gemini_search_provider_fallback_on_grounding_429_quota():
    """Verify provider cleanly falls back to Gemini AI Web Discovery when grounding tool hits quota error."""
    provider = GeminiGroundingSearchProvider(api_key="test-key", model="gemini-3.5-flash", grounding_enabled=True)

    # Grounding call raises ClientError 429
    grounding_error = Exception("429 RESOURCE_EXHAUSTED: You exceeded your current quota")

    # Fallback JSON response
    mock_fallback_response = MagicMock()
    mock_fallback_response.text = """
    {
        "sources": [
            {
                "title": "Biocon Limited",
                "url": "https://www.biocon.com",
                "snippet": "Leading biopharmaceutical company in Bengaluru"
            },
            {
                "title": "Strides Pharma",
                "url": "https://www.strides.com",
                "snippet": "Global pharmaceutical manufacturer in Bengaluru"
            }
        ]
    }
    """

    with patch("google.genai.Client") as mock_client_cls:
        mock_client = MagicMock()
        # First call (grounding) fails, second call (discovery fallback) succeeds
        mock_client.models.generate_content.side_effect = [
            grounding_error,
            mock_fallback_response,
        ]
        mock_client_cls.return_value = mock_client

        results = provider.search("Pharma companies in Bengaluru", max_results=5)

        assert len(results) == 2
        assert results[0].url == "https://www.biocon.com"
        assert results[0].title == "Biocon Limited"
        assert results[1].url == "https://www.strides.com"
        assert provider.last_diagnostic is not None
        assert "Google Search Grounding unavailable" in provider.last_diagnostic


def test_search_service_records_diagnostics():
    """Verify SearchService collects diagnostic messages and logs execution."""
    mock_provider = MagicMock()
    mock_provider.last_diagnostic = "Google Search Grounding unavailable: 429"
    mock_provider.last_error = None
    mock_provider.search.return_value = [
        DiscoverySource(
            query="test",
            title="Test Lab",
            url="https://www.testlab.org",
        )
    ]

    service = SearchService(provider=mock_provider)
    results = service.search("oncology labs")

    assert len(results) == 1
    assert "Google Search Grounding unavailable: 429" in service.diagnostic_messages
