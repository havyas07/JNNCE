import logging
import re
import time
from typing import Dict, Optional, Tuple
from urllib.parse import urlparse
from bs4 import BeautifulSoup
import httpx
from pydantic import BaseModel, Field

from app.config import get_settings
from app.tools.robots_checker import RobotsChecker
from app.tools.ssrf_guard import SSRFSecurityError, ensure_safe_url, validate_url_safety

logger = logging.getLogger(__name__)


class FetchedPage(BaseModel):
    """Result of fetching and extracting text from a web page."""

    url: str
    status_code: int
    title: str = ""
    description: str = ""
    text_content: str = ""
    raw_html: str = ""
    raw_html_snippet: str = ""
    is_blocked: bool = False
    block_reason: Optional[str] = None
    error: Optional[str] = None


class WebFetcher:
    """Safe, controlled web content fetcher with SSRF defense and rate limiting."""

    # Common signs of bot protection, CAPTCHA, or access challenges
    BLOCKED_PATTERNS = [
        re.compile(r"cf-browser-verification", re.I),
        re.compile(r"challenge-platform", re.I),
        re.compile(r"captcha", re.I),
        re.compile(r"verify you are human", re.I),
        re.compile(r"access denied", re.I),
        re.compile(r"checking your browser", re.I),
        re.compile(r"ddos-guard", re.I),
    ]

    def __init__(
        self,
        timeout: Optional[float] = None,
        max_bytes: Optional[int] = None,
        user_agent: Optional[str] = None,
        respect_robots: Optional[bool] = None,
        enforce_ssrf: Optional[bool] = None,
        rate_limit_delay: Optional[float] = None,
    ):
        settings = get_settings()
        self.timeout = timeout if timeout is not None else settings.crawler_timeout_seconds
        self.max_bytes = max_bytes if max_bytes is not None else settings.crawler_max_content_bytes
        self.user_agent = user_agent or settings.crawler_user_agent
        self.respect_robots = (
            respect_robots if respect_robots is not None else settings.crawler_respect_robots_txt
        )
        self.enforce_ssrf = (
            enforce_ssrf if enforce_ssrf is not None else settings.ssrf_protection_enabled
        )
        self.rate_limit_delay = (
            rate_limit_delay if rate_limit_delay is not None else settings.crawler_rate_limit_delay
        )

        self.robots_checker = RobotsChecker(user_agent=self.user_agent) if self.respect_robots else None
        self._last_request_times: Dict[str, float] = {}

    def _apply_rate_limit(self, domain: str) -> None:
        """Applies a polite delay between requests to the same domain."""
        if self.rate_limit_delay <= 0:
            return
        last_time = self._last_request_times.get(domain, 0.0)
        elapsed = time.time() - last_time
        if elapsed < self.rate_limit_delay:
            time.sleep(self.rate_limit_delay - elapsed)
        self._last_request_times[domain] = time.time()

    def fetch(self, url: str) -> FetchedPage:
        """
        Safely fetch and parse a URL.
        Enforces SSRF prevention, robots.txt, size limits, and access controls.
        """
        # 1. SSRF Safety check
        if self.enforce_ssrf:
            try:
                ensure_safe_url(url)
            except SSRFSecurityError as e:
                return FetchedPage(
                    url=url,
                    status_code=400,
                    error=f"SSRF Check Failed: {e}",
                    is_blocked=True,
                    block_reason="SSRF_RESTRICTED_TARGET",
                )

        parsed = urlparse(url)
        domain = parsed.netloc.lower()

        # 2. Check robots.txt if enabled
        if self.respect_robots and self.robots_checker:
            if not self.robots_checker.is_allowed(url):
                return FetchedPage(
                    url=url,
                    status_code=403,
                    error="Disallowed by robots.txt",
                    is_blocked=True,
                    block_reason="ROBOTS_TXT_DISALLOWED",
                )

        # 3. Rate limiting per domain
        self._apply_rate_limit(domain)

        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }

        # 4. Fetch with streaming to enforce size limit & validate redirects
        try:
            with httpx.Client(
                timeout=self.timeout,
                follow_redirects=False,
                headers=headers,
            ) as client:
                current_url = url
                redirect_count = 0
                max_redirects = 5
                response = None

                while redirect_count <= max_redirects:
                    if self.enforce_ssrf:
                        ensure_safe_url(current_url)

                    with client.stream("GET", current_url) as resp:
                        # Handle redirect safely
                        if resp.status_code in (301, 302, 303, 307, 308):
                            location = resp.headers.get("Location")
                            if not location:
                                break
                            # Resolve relative redirect
                            import urllib.parse
                            current_url = urllib.parse.urljoin(current_url, location)
                            redirect_count += 1
                            continue

                        # Check HTTP status
                        if resp.status_code == 401:
                            return FetchedPage(
                                url=current_url,
                                status_code=401,
                                is_blocked=True,
                                block_reason="AUTHENTICATION_REQUIRED",
                                error="Page requires authentication.",
                            )
                        if resp.status_code == 403:
                            return FetchedPage(
                                url=current_url,
                                status_code=403,
                                is_blocked=True,
                                block_reason="ACCESS_DENIED_OR_BOT_PROTECTION",
                                error="Access denied (HTTP 403).",
                            )
                        if resp.status_code >= 400:
                            return FetchedPage(
                                url=current_url,
                                status_code=resp.status_code,
                                error=f"HTTP Error {resp.status_code}",
                            )

                        # Stream content with size limit
                        content_chunks = []
                        total_bytes = 0
                        for chunk in resp.iter_bytes():
                            content_chunks.append(chunk)
                            total_bytes += len(chunk)
                            if total_bytes > self.max_bytes:
                                break

                        content = b"".join(content_chunks)
                        text = content.decode("utf-8", errors="replace")
                        response = (resp.status_code, current_url, text)
                        break

                if not response:
                    return FetchedPage(
                        url=url,
                        status_code=400,
                        error="Too many redirects or empty response",
                    )

                status_code, final_url, html_content = response

        except httpx.TimeoutException:
            return FetchedPage(url=url, status_code=408, error="Request timed out")
        except SSRFSecurityError as e:
            return FetchedPage(
                url=url,
                status_code=400,
                error=f"SSRF violation on redirect: {e}",
                is_blocked=True,
                block_reason="SSRF_REDIRECT_BLOCKED",
            )
        except Exception as e:
            return FetchedPage(url=url, status_code=500, error=f"Fetch failed: {e}")

        # 5. Check for bot challenge or CAPTCHA inside page body
        for pattern in self.BLOCKED_PATTERNS:
            if pattern.search(html_content[:3000]):
                return FetchedPage(
                    url=final_url,
                    status_code=status_code,
                    is_blocked=True,
                    block_reason="CAPTCHA_OR_ANTI_BOT_CHALLENGE",
                    error="Target page returned anti-bot challenge or CAPTCHA.",
                )

        # 6. Extract clean text using BeautifulSoup
        title, desc, clean_text = self._extract_clean_text(html_content)

        return FetchedPage(
            url=final_url,
            status_code=status_code,
            title=title,
            description=desc,
            text_content=clean_text,
            raw_html=html_content,
            raw_html_snippet=html_content[:1000],
        )

    def _extract_clean_text(self, html: str) -> Tuple[str, str, str]:
        """Extract title, meta description, and cleaned text content from HTML."""
        soup = BeautifulSoup(html, "html.parser")

        # Extract title
        title = ""
        if soup.title and soup.title.string:
            title = soup.title.string.strip()

        # Extract meta description
        desc = ""
        meta_desc = soup.find("meta", attrs={"name": re.compile(r"description", re.I)})
        if meta_desc and meta_desc.get("content"):
            desc = meta_desc["content"].strip()

        # Remove irrelevant and script/style tags
        for element in soup(["script", "style", "noscript", "svg", "iframe", "form"]):
            element.decompose()

        # Get text
        text = soup.get_text(separator="\n", strip=True)

        # Normalize redundant whitespaces and line breaks
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        clean_text = "\n".join(lines)

        # Limit to reasonable token window (e.g. 15,000 chars)
        if len(clean_text) > 15000:
            clean_text = clean_text[:15000] + "\n...[truncated]"

        return title, desc, clean_text
