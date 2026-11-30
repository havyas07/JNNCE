"""Data models for Next Best Action Recommendation (Agent 5)."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class ActionType(str, Enum):
    CALL = "Call"
    EMAIL = "Email"
    SCHEDULE_MEETING = "Schedule Meeting"
    FOLLOW_UP = "Follow Up"
    RESEARCH_FIRST = "Research First"


class ActionUrgency(str, Enum):
    IMMEDIATE = "Immediate"
    HIGH = "High"
    NORMAL = "Normal"
    LOW = "Low"


class InteractionHistory(BaseModel):
    """
    Optional historical interaction context (e.g. past calls, emails, responses).
    Never fabricated; provided only when an actual CRM record or user input exists.
    """

    last_interaction_type: Optional[str] = Field(
        default=None, description="Type of last interaction: 'email', 'call', 'meeting'"
    )
    last_interaction_date: Optional[str] = Field(
        default=None, description="ISO date of last interaction"
    )
    outcome: Optional[str] = Field(
        default=None, description="Outcome: 'response_pending', 'call_completed', 'info_requested'"
    )
    notes: Optional[str] = Field(
        default=None, description="Notes from previous interaction"
    )


class ActionRecommendation(BaseModel):
    """
    Agent 5 recommended next best action for a lead record.
    """

    action_type: ActionType = Field(
        description="Recommended action: Call, Email, Schedule Meeting, Follow Up, Research First"
    )
    urgency: ActionUrgency = Field(
        description="Urgency tier: Immediate, High, Normal, Low"
    )
    recommended_timing: str = Field(
        description="Realistic timeframe for the action (e.g. 'Within 24 hours', 'Within 1–2 days', 'Within 3–5 business days', 'When convenient')"
    )
    reason: str = Field(
        description="Concise, evidence-based reason for this recommendation (1-2 sentences)"
    )
    action_goal: str = Field(
        description="Clear objective for the sales representative during this action"
    )
    talking_point: str = Field(
        description="Evidence-based talking point grounded in verified services, specialties, or opportunities"
    )
    confidence: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Confidence in this recommendation based on evidence completeness (0.0 to 1.0)",
    )
    required_contact_method: Optional[str] = Field(
        default=None,
        description="Required contact channel: 'phone', 'email', 'in_person', or 'desk_research'",
    )
    research_tasks: List[str] = Field(
        default_factory=list,
        description="Key information-gathering tasks required when action_type is Research First",
    )
