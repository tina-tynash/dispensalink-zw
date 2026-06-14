import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, Boolean, Integer, DateTime, JSON, Text, func, Index
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base

def _uuid(): return str(uuid.uuid4())

class TriageSession(Base):
    __tablename__ = "triage_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    facility_id: Mapped[Optional[str]] = mapped_column(String(36), index=True)
    symptoms: Mapped[list] = mapped_column(JSON, nullable=False)
    age_group: Mapped[str] = mapped_column(String(20), nullable=False)
    is_pregnant: Mapped[bool] = mapped_column(Boolean, default=False)
    is_breastfeeding: Mapped[bool] = mapped_column(Boolean, default=False)
    current_medicines: Mapped[list] = mapped_column(JSON, default=list)
    chronic_diseases: Mapped[list] = mapped_column(JSON, default=list)
    allergies: Mapped[list] = mapped_column(JSON, default=list)
    symptom_duration_days: Mapped[Optional[int]] = mapped_column(Integer)
    triage_result: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    conditions_matched: Mapped[list] = mapped_column(JSON, default=list)
    medicines_recommended: Mapped[list] = mapped_column(JSON, default=list)
    safety_flags: Mapped[list] = mapped_column(JSON, default=list)
    referral_issued: Mapped[bool] = mapped_column(Boolean, default=False)
    referral_reason: Mapped[Optional[str]] = mapped_column(Text)
    synced: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (
        Index("ix_triage_user_date", "user_id", "created_at"),
        Index("ix_triage_facility_date", "facility_id", "created_at"),
        Index("ix_triage_result", "triage_result"),
    )


class ReferralRule(Base):
    __tablename__ = "referral_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    rule_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trigger_type: Mapped[str] = mapped_column(String(50), nullable=False)
    trigger_value: Mapped[dict] = mapped_column(JSON, nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=5)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    content_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
