from abc import ABC, abstractmethod
from typing import List, Optional
from app.models.lead import DiscoverySource


class BaseSearchProvider(ABC):
    """Abstract interface for web discovery search providers."""

    @abstractmethod
    def search(
        self,
        query: str,
        max_results: int = 5,
        context: Optional[str] = None,
    ) -> List[DiscoverySource]:
        """
        Execute a search and return discovered web sources.
        """
        pass
