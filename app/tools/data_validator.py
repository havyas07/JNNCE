import re
from typing import Optional
from app.models.lead import LeadRecord


class DataValidationTool:
    """Validates, sanitizes, and evaluates completeness of extracted lead records."""

    EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    PROMPT_INJECTION_PATTERNS = [
        re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.I),
        re.compile(r"you\s+are\s+now\s+in\s+developer\s+mode", re.I),
        re.compile(r"<\|?system\|?>", re.I),
        re.compile(r"disregard\s+(all\s+)?rules", re.I),
    ]

    @classmethod
    def sanitize_untrusted_text(cls, text: Optional[str]) -> Optional[str]:
        """Strips potential prompt injection markers and abnormal formatting."""
        if not text or not isinstance(text, str):
            return text
        sanitized = text
        for pattern in cls.PROMPT_INJECTION_PATTERNS:
            sanitized = pattern.sub("[REDACTED_SUSPICIOUS_CONTENT]", sanitized)
        return sanitized.strip()

    @classmethod
    def validate_and_normalize(cls, lead: LeadRecord) -> LeadRecord:
        """
        Validates lead fields, sanitizes content, normalizes email and phone,
        and computes the data completeness score.
        """
        # Sanitize text fields
        lead.organization_name = (
            cls.sanitize_untrusted_text(lead.organization_name) or "Unknown Organization"
        )
        lead.description = cls.sanitize_untrusted_text(lead.description)
        lead.relevance_summary = cls.sanitize_untrusted_text(lead.relevance_summary) or ""

        # Normalize email
        if lead.business_email:
            email = lead.business_email.strip().lower()
            if cls.EMAIL_PATTERN.match(email):
                lead.business_email = email
            else:
                lead.business_email = None

        # Clean phone
        if lead.business_phone:
            lead.business_phone = lead.business_phone.strip()

        # Clean list fields
        lead.services = [cls.sanitize_untrusted_text(s) for s in lead.services if s and s.strip()]
        lead.departments = [cls.sanitize_untrusted_text(d) for d in lead.departments if d and d.strip()]
        lead.products_or_technologies = [
            cls.sanitize_untrusted_text(p) for p in lead.products_or_technologies if p and p.strip()
        ]

        # Calculate completeness
        lead.calculate_completeness()
        return lead
