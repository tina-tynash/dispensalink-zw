"""Pydantic v2 schemas for medicine API."""
from typing import List, Optional
from pydantic import BaseModel, Field


class MedicineBase(BaseModel):
    generic_name: str
    brand_names: List[str] = []
    category: str
    dosage_form: str
    strength: Optional[str] = None
    indications: List[str] = []
    contraindications: List[str] = []
    pregnancy_caution: Optional[str] = None
    lactation_caution: Optional[str] = None
    side_effects: List[str] = []
    adult_dose: Optional[str] = None
    child_dose: Optional[str] = None
    counselling_notes: List[str] = []
    storage: Optional[str] = None
    otc_legal_zw: bool = True


class MedicineCreate(MedicineBase):
    pass


class MedicineResponse(MedicineBase):
    id: str
    content_version: int
    model_config = {"from_attributes": True}


class MedicineListResponse(BaseModel):
    items: List[MedicineResponse]
    total: int
    page: int
    per_page: int
