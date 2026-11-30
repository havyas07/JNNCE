"""Data models for Sales Representatives and Lead Assignment (Agent 4)."""

from __future__ import annotations

from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class RepAvailability(str, Enum):
    AVAILABLE = "Available"
    BUSY = "Busy"
    UNAVAILABLE = "Unavailable"


class SalesRepresentative(BaseModel):
    """
    Sales Representative profile with territory coverage, specialties/expertise,
    workload limits, and availability status.
    """

    id: str = Field(description="Unique identifier for the sales representative")
    name: str = Field(description="Full name of the sales representative")
    email: Optional[str] = Field(default=None, description="Contact email")
    phone: Optional[str] = Field(default=None, description="Contact phone")
    assigned_territories: List[str] = Field(
        default_factory=list,
        description="Territories, cities, states, or regions covered (e.g. ['Bengaluru', 'Karnataka', 'South India'])",
    )
    expertise: List[str] = Field(
        default_factory=list,
        description="Specialties and domain expertise (e.g. ['Hospital', 'Oncology', 'Clinical Trials'])",
    )
    max_capacity: int = Field(default=20, ge=1, description="Maximum lead capacity")
    current_workload: int = Field(default=0, ge=0, description="Current number of assigned active leads")
    availability: RepAvailability = Field(
        default=RepAvailability.AVAILABLE,
        description="Availability status: Available, Busy, Unavailable",
    )

    @property
    def is_eligible(self) -> bool:
        """Representatives who are Unavailable or at/above max capacity cannot be assigned."""
        if self.availability == RepAvailability.UNAVAILABLE:
            return False
        if self.current_workload >= self.max_capacity:
            return False
        return True

    @property
    def available_capacity(self) -> int:
        return max(0, self.max_capacity - self.current_workload)


class LeadAssignment(BaseModel):
    """
    Agent 4 Assignment recommendation for a LeadRecord.
    """

    assigned: bool = Field(
        default=False,
        description="Whether a representative was successfully assigned or marked unassigned",
    )
    representative_id: Optional[str] = Field(
        default=None,
        description="ID of the recommended sales representative (None if unassigned)",
    )
    representative_name: str = Field(
        default="Unassigned — Manual Review",
        description="Name of the recommended representative, or 'Unassigned — Manual Review'",
    )
    match_score: int = Field(
        default=0,
        ge=0,
        le=100,
        description="Overall match percentage (0-100) combining Location, Expertise, Workload, and Availability",
    )
    location_match_score: int = Field(
        default=0, ge=0, le=100, description="Location match sub-score (0-100, weight 35%)"
    )
    expertise_match_score: int = Field(
        default=0, ge=0, le=100, description="Expertise match sub-score (0-100, weight 35%)"
    )
    workload_score: int = Field(
        default=0, ge=0, le=100, description="Workload balance sub-score (0-100, weight 20%)"
    )
    availability_score: int = Field(
        default=0, ge=0, le=100, description="Availability sub-score (0-100, weight 10%)"
    )
    rep_availability_status: Optional[str] = Field(
        default=None, description="Availability status of the assigned representative"
    )
    rep_current_workload: Optional[int] = Field(
        default=None, description="Current workload count of the assigned representative"
    )
    rep_max_capacity: Optional[int] = Field(
        default=None, description="Max capacity of the assigned representative"
    )
    assignment_explanation: str = Field(
        default="No suitable representative available for assignment.",
        description="Short assignment explanation (1-2 sentences)",
    )
    matched_territory: Optional[str] = Field(
        default=None, description="Matched territory keyword if location matched"
    )
    matched_expertise: List[str] = Field(
        default_factory=list, description="Specific matching expertise tags"
    )
