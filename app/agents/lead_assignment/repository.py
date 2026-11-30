"""Sales representative repository with sample representatives data."""

from __future__ import annotations

import copy
from typing import List, Optional
from app.models.assignment import RepAvailability, SalesRepresentative


SAMPLE_SALES_REPRESENTATIVES: List[SalesRepresentative] = [
    SalesRepresentative(
        id="REP-001",
        name="Vikram Malhotra",
        email="vikram.malhotra@pharmalead.ai",
        phone="+91-80-4123-5501",
        assigned_territories=[
            "Bengaluru",
            "Karnataka",
            "Mysuru",
            "South India",
            "Hyderabad",
            "Telangana",
        ],
        expertise=[
            "Hospital",
            "Quaternary Care",
            "Oncology",
            "Clinical Trials",
            "Cardiology",
            "Research Institution/CRO",
        ],
        max_capacity=15,
        current_workload=5,
        availability=RepAvailability.AVAILABLE,
    ),
    SalesRepresentative(
        id="REP-002",
        name="Priya Sengupta",
        email="priya.sengupta@pharmalead.ai",
        phone="+91-22-6789-1102",
        assigned_territories=[
            "Mumbai",
            "Maharashtra",
            "Pune",
            "West India",
            "Goa",
            "Gujarat",
            "Ahmedabad",
        ],
        expertise=[
            "Diagnostic Laboratory",
            "Pathology",
            "Genomics",
            "Molecular Diagnostics",
            "Biochemistry",
            "Clinic",
        ],
        max_capacity=20,
        current_workload=8,
        availability=RepAvailability.AVAILABLE,
    ),
    SalesRepresentative(
        id="REP-003",
        name="Arjun Verma",
        email="arjun.verma@pharmalead.ai",
        phone="+91-11-2345-8803",
        assigned_territories=[
            "New Delhi",
            "Delhi",
            "NCR",
            "Noida",
            "Gurugram",
            "North India",
            "Chandigarh",
            "Punjab",
            "Haryana",
        ],
        expertise=[
            "Pharmaceutical Company",
            "Wholesaler",
            "Distributor",
            "Supply Chain",
            "Pharmacy",
            "Hospital",
        ],
        max_capacity=18,
        current_workload=6,
        availability=RepAvailability.AVAILABLE,
    ),
    SalesRepresentative(
        id="REP-004",
        name="Dr. Sneha Kulkarni",
        email="sneha.kulkarni@pharmalead.ai",
        phone="+91-44-2456-9904",
        assigned_territories=[
            "Chennai",
            "Tamil Nadu",
            "Coimbatore",
            "Kochi",
            "Kerala",
            "South India",
        ],
        expertise=[
            "Medical College",
            "Research Institution/CRO",
            "Clinical Trials",
            "Hospital",
            "Doctor",
            "Academic Medicine",
        ],
        max_capacity=12,
        current_workload=3,
        availability=RepAvailability.AVAILABLE,
    ),
    SalesRepresentative(
        id="REP-005",
        name="Rajesh Patel",
        email="rajesh.patel@pharmalead.ai",
        phone="+91-79-4001-2205",
        assigned_territories=[
            "Ahmedabad",
            "Gujarat",
            "Vadodara",
            "Surat",
            "West India",
        ],
        expertise=[
            "Wholesaler",
            "Distributor",
            "Pharmacy",
            "Bulk Drug",
            "Formulations",
        ],
        max_capacity=15,
        current_workload=13,
        availability=RepAvailability.BUSY,
    ),
    SalesRepresentative(
        id="REP-006",
        name="Ananya Roy",
        email="ananya.roy@pharmalead.ai",
        phone="+91-33-2210-4406",
        assigned_territories=[
            "Kolkata",
            "West Bengal",
            "Bhubaneswar",
            "Odisha",
            "East India",
            "Guwahati",
            "Assam",
        ],
        expertise=[
            "Hospital",
            "Clinic",
            "Doctor",
            "Diagnostic Laboratory",
            "Primary Care",
        ],
        max_capacity=10,
        current_workload=10,  # At max capacity!
        availability=RepAvailability.AVAILABLE,
    ),
    SalesRepresentative(
        id="REP-007",
        name="Rohan Mehra",
        email="rohan.mehra@pharmalead.ai",
        phone="+91-11-4567-3307",
        assigned_territories=[
            "Delhi",
            "NCR",
            "Jaipur",
            "Rajasthan",
            "North India",
        ],
        expertise=[
            "Hospital",
            "Oncology",
            "Cardiology",
        ],
        max_capacity=15,
        current_workload=2,
        availability=RepAvailability.UNAVAILABLE,  # Unavailable!
    ),
]


class SalesRepresentativeRepository:
    """
    In-memory / modular store for Sales Representatives.
    Can be replaced or extended with a Database, CRM (Salesforce/HubSpot), or REST API.
    """

    def __init__(self, initial_reps: Optional[List[SalesRepresentative]] = None):
        if initial_reps is not None:
            self._reps: List[SalesRepresentative] = [rep.model_copy() for rep in initial_reps]
        else:
            self._reps = [rep.model_copy() for rep in SAMPLE_SALES_REPRESENTATIVES]

    def get_all(self) -> List[SalesRepresentative]:
        """Returns all registered sales representatives."""
        return [rep.model_copy() for rep in self._reps]

    def get_eligible_reps(self) -> List[SalesRepresentative]:
        """Returns sales representatives eligible for assignment."""
        return [rep for rep in self._reps if rep.is_eligible]

    def get_by_id(self, rep_id: str) -> Optional[SalesRepresentative]:
        """Finds representative by ID."""
        for rep in self._reps:
            if rep.id == rep_id:
                return rep.model_copy()
        return None

    def increment_workload(self, rep_id: str, count: int = 1) -> bool:
        """Increments current workload when a lead is assigned."""
        for rep in self._reps:
            if rep.id == rep_id:
                rep.current_workload += count
                if rep.current_workload >= rep.max_capacity:
                    rep.availability = RepAvailability.BUSY
                return True
        return False

    def reset(self):
        """Resets the repository to sample defaults."""
        self._reps = [rep.model_copy() for rep in SAMPLE_SALES_REPRESENTATIVES]
