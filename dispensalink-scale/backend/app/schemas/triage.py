"""Pydantic schemas for triage API."""
from typing import List, Optional
from enum import Enum
from pydantic import BaseModel, Field


class AgeGroup(str, Enum):
    infant = "infant"
    child = "child"
    adult = "adult"
    elderly = "elderly"


class TriageResultState(str, Enum):
    self_care = "self_care"
    pharmacist_review = "pharmacist_review"
    urgent_referral = "urgent_referral"
    emergency_referral = "emergency_referral"


class TriageRequest(BaseModel):
    symptoms: List[str] = Field(..., min_length=1, max_length=20)
    age_group: AgeGroup = AgeGroup.adult
    is_pregnant: bool = False
    is_breastfeeding: bool = False
    current_medicines: List[str] = []
    chronic_diseases: List[str] = []
    allergies: List[str] = []
    symptom_duration_days: Optional[int] = Field(None, ge=0, le=365)


class TriageResultResponse(BaseModel):
    session_id: str
    result: TriageResultState
    conditions_matched: List[dict] = []
    medicines_recommended: List[dict] = []
    safety_flags: List[str] = []
    referral_issued: bool
    referral_reason: Optional[str] = None
    counselling_points: List[str] = []
    message: str
