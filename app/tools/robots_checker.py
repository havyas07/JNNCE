import logging
from typing import Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx

logger = logging.getLogger(__name__)


class RobotsChecker:
    """Manages robots.txt caching and path permission checks."""

    def __init__(self, user_agent: str = "PharmaLeadAI-Bot", timeout: float = 5.0):
        self.user_agent = user_agent
        self.timeout = timeout
        self._cache: Dict[str, Optional[RobotFileParser]] = {}

    def is_allowed(self, url: str) -> bool:
        """
        Check if URL path can be fetched according to the domain's robots.txt.
        If robots.txt is unavailable or times out, defaults to True.
        """
        try:
            parsed = urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                return False

            base_domain = f"{parsed.scheme}://{parsed.netloc}"
            parser = self._get_parser(base_domain)
            if parser is None:
                # If robots.txt could not be fetched, permit crawling
                return True

            return parser.can_fetch(self.user_agent, url)
        except Exception as e:
            logger.debug("Robots check error for %s: %s", url, e)
            return True

    def _get_parser(self, base_domain: str) -> Optional[RobotFileParser]:
        if base_domain in self._cache:
            return self._cache[base_domain]

        robots_url = f"{base_domain}/robots.txt"
        parser = RobotFileParser()
        parser.set_url(robots_url)

        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.get(robots_url)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                    self._cache[base_domain] = parser
                    return parser
                else:
                    self._cache[base_domain] = None
                    return None
        except Exception:
            self._cache[base_domain] = None
            return None
