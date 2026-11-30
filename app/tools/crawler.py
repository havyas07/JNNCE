import logging
import re
from typing import List, Optional, Set
from pydantic import BaseModel, Field

from app.tools.link_discovery import LinkDiscoveryTool
from app.tools.web_fetcher import FetchedPage, WebFetcher

logger = logging.getLogger(__name__)


class CrawlResult(BaseModel):
    """Aggregated result of multi-page website exploration."""

    root_url: str
    visited_urls: List[str] = Field(default_factory=list)
    page_titles: List[str] = Field(default_factory=list)
    combined_content: str = ""
    discovered_emails: List[str] = Field(default_factory=list)
    discovered_phones: List[str] = Field(default_factory=list)
    total_pages_crawled: int = 0
    errors: List[str] = Field(default_factory=list)


class WebsiteCrawler:
    """Explores relevant pages of a website to gather organization intelligence."""

    EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
    PHONE_REGEX = re.compile(r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}")

    def __init__(self, fetcher: Optional[WebFetcher] = None):
        self.fetcher = fetcher or WebFetcher()

    def crawl_site(
        self,
        start_url: str,
        max_pages: int = 5,
        focus_areas: Optional[List[str]] = None,
    ) -> CrawlResult:
        """
        Crawls start_url and its most relevant internal pages up to max_pages.
        Prioritizes user-requested focus areas and key organizational sections.
        """
        result = CrawlResult(root_url=start_url)
        visited: Set[str] = set()
        to_visit: List[str] = [start_url]
        content_sections: List[str] = []

        all_emails: Set[str] = set()
        all_phones: Set[str] = set()

        while to_visit and len(visited) < max_pages:
            current_url = to_visit.pop(0)
            if current_url in visited:
                continue

            page: FetchedPage = self.fetcher.fetch(current_url)
            visited.add(current_url)

            if page.error:
                result.errors.append(f"{current_url}: {page.error}")
                if page.is_blocked:
                    # Target blocked or CAPTCHA detected; do not crawl further on this host
                    break
                continue

            result.visited_urls.append(page.url)
            if page.title:
                result.page_titles.append(page.title)

            # Extract raw regex hints for email and phone numbers
            for email in self.EMAIL_REGEX.findall(page.text_content):
                # Filter out image/code noise
                if not any(email.lower().endswith(x) for x in (".png", ".jpg", ".webp", ".svg", ".js")):
                    all_emails.add(email)

            for phone in self.PHONE_REGEX.findall(page.text_content):
                if len(phone.strip()) >= 10:
                    all_phones.add(phone.strip())

            # Format page content section
            header = f"\n=== Page: {page.url} ({page.title}) ===\n"
            content_sections.append(header + page.text_content[:8000])

            # If we need more pages, discover and queue internal links from full HTML
            if len(visited) < max_pages:
                html_to_parse = (
                    page.raw_html
                    if getattr(page, "raw_html", None)
                    else (page.raw_html_snippet or page.text_content)
                )
                new_links = LinkDiscoveryTool.discover_links(
                    base_url=page.url,
                    html=html_to_parse,
                    max_links=max_pages * 3,
                    focus_areas=focus_areas,
                )
                for link_url, _, _ in new_links:
                    if link_url not in visited and link_url not in to_visit:
                        to_visit.append(link_url)

        result.combined_content = "\n".join(content_sections)
        result.discovered_emails = list(all_emails)[:10]
        result.discovered_phones = list(all_phones)[:10]
        result.total_pages_crawled = len(result.visited_urls)

        return result
