import re
from typing import List, Tuple
from urllib.parse import urljoin, urlparse, urlunparse
from bs4 import BeautifulSoup


class LinkDiscoveryTool:
    """Discovers, filters, and ranks internal links within a website."""

    # Keywords that indicate high value for pharma lead intelligence
    RELEVANT_PATTERNS = [
        re.compile(r"about", re.I),
        re.compile(r"contact", re.I),
        re.compile(r"service", re.I),
        re.compile(r"specialt", re.I),
        re.compile(r"department", re.I),
        re.compile(r"doctor|physician|faculty|team|leadership", re.I),
        re.compile(r"clinical[-_]?trial|research|study|studies", re.I),
        re.compile(r"diagnostic|pathology|lab|laboratory", re.I),
        re.compile(r"product|technology|solution", re.I),
        re.compile(r"location|facility|facilities|branch", re.I),
        re.compile(r"partner|collaborat", re.I),
    ]

    # Non-useful links to skip
    SKIP_EXTENSIONS = (
        ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg",
        ".mp4", ".mp3", ".zip", ".tar", ".gz", ".exe", ".css", ".js",
    )
    SKIP_KEYWORDS = [
        re.compile(r"privacy[-_]?policy", re.I),
        re.compile(r"terms[-_]?(of[-_]?service|and[-_]?conditions)", re.I),
        re.compile(r"cookie", re.I),
        re.compile(r"login|signin|signup|register", re.I),
        re.compile(r"cart|checkout|basket", re.I),
        re.compile(r"wp-json|feed|rss", re.I),
    ]

    @classmethod
    def discover_links(
        cls,
        base_url: str,
        html: str,
        max_links: int = 15,
        focus_areas: Optional[List[str]] = None,
    ) -> List[Tuple[str, str, int]]:
        """
        Extracts internal links from HTML.
        Returns a list of tuples: (url, anchor_text, relevance_score) sorted by relevance.
        Prioritizes user-supplied focus areas in addition to standard high-value pharma sections.
        """
        parsed_base = urlparse(base_url)
        base_domain = parsed_base.netloc.lower()

        soup = BeautifulSoup(html, "html.parser")
        discovered: List[Tuple[str, str, int]] = []
        seen_urls = set()

        # Build dynamic patterns for focus areas if provided
        focus_patterns = []
        if focus_areas:
            for fa in focus_areas:
                fa_words = [w for w in re.split(r"\W+", fa.strip()) if len(w) > 2]
                if fa_words:
                    pattern_str = "|".join(re.escape(w) for w in fa_words)
                    focus_patterns.append(re.compile(pattern_str, re.I))

        for a in soup.find_all("a", href=True):
            raw_href = a["href"].strip()
            anchor_text = a.get_text(separator=" ", strip=True)

            # Skip mailto, tel, javascript
            if raw_href.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue

            # Resolve relative link
            resolved = urljoin(base_url, raw_href)
            parsed_resolved = urlparse(resolved)

            # Only http/https
            if parsed_resolved.scheme not in ("http", "https"):
                continue

            # Must belong to same domain
            resolved_domain = parsed_resolved.netloc.lower()
            if resolved_domain != base_domain and not resolved_domain.endswith("." + base_domain):
                continue

            # Skip binary files
            path_lower = parsed_resolved.path.lower()
            if any(path_lower.endswith(ext) for ext in cls.SKIP_EXTENSIONS):
                continue

            # Clean URL: remove fragment and query tracking params
            clean_url = urlunparse((
                parsed_resolved.scheme,
                parsed_resolved.netloc,
                parsed_resolved.path.rstrip("/"),
                "", "", ""
            ))
            if not clean_url.endswith(("/", "")) and "." not in clean_url.split("/")[-1]:
                clean_url += "/"

            # Normalize base_url to avoid matching homepage
            clean_base = base_url.rstrip("/")
            if not clean_base.endswith(("/", "")) and "." not in clean_base.split("/")[-1]:
                clean_base += "/"

            if clean_url in seen_urls or clean_url == clean_base or clean_url == clean_base.rstrip("/"):
                continue

            # Check skip patterns
            combined_text = f"{path_lower} {anchor_text.lower()}"
            if any(p.search(combined_text) for p in cls.SKIP_KEYWORDS):
                continue

            # Score relevance
            score = 0
            for pattern in cls.RELEVANT_PATTERNS:
                if pattern.search(combined_text):
                    score += 2

            # Boost score for matches against user focus areas
            for fp in focus_patterns:
                if fp.search(combined_text):
                    score += 3

            # Give a default positive score if it's a short 1-depth internal path
            path_depth = len([p for p in parsed_resolved.path.split("/") if p])
            if path_depth <= 2:
                score += 1

            seen_urls.add(clean_url)
            discovered.append((clean_url, anchor_text, score))

        # Sort by score descending
        discovered.sort(key=lambda x: x[2], reverse=True)
        return discovered[:max_links]
