"""SQLAlchemy ORM models — medicines, conditions, triage, users."""
import uuid
from datetime import datetime
from typing import List, Optional
from sqlalchemy import (
    String, Boolean, Integer, Text, DateTime, ForeignKey,
    Index, func, JSON
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from ..core.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Medicine(Base):
    __tablename__ = "medicines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    generic_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    brand_names: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    dosage_form: Mapped[str] = mapped_column(String(100), nullable=False)
    strength: Mapped[Optional[str]] = mapped_column(String(100))
    indications: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    contraindications: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    age_restrictions: Mapped[Optional[dict]] = mapped_column(JSON)
    pregnancy_caution: Mapped[Optional[str]] = mapped_column(Text)
    lactation_caution: Mapped[Optional[str]] = mapped_column(Text)
    side_effects: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    interactions: Mapped[list] = mapped_column(JSON, default=list)
    adult_dose: Mapped[Optional[str]] = mapped_column(Text)
    child_dose: Mapped[Optional[str]] = mapped_column(Text)
    counselling_notes: Mapped[list] = mapped_column(JSON, default=list)
    storage: Mapped[Optional[str]] = mapped_column(Text)
    otc_legal_zw: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    content_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_medicines_active_category", "is_active", "category"),
        Index("ix_medicines_generic_lower", func.lower("generic_name")),
    )
