import uuid
from datetime import datetime
from typing import Optional
from sqlalchemy import String, Boolean, Integer, Text, DateTime, JSON, Index, func
from sqlalchemy.orm import Mapped, mapped_column
from ..core.database import Base

def _uuid(): return str(uuid.uuid4())

class Condition(Base):
    __tablename__ = "conditions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    body_system: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    symptoms: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    red_flags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    otc_manageable: Mapped[bool] = mapped_column(Boolean, default=True)
    recommended_med_ids: Mapped[list] = mapped_column(JSON, default=list)
    counselling_points: Mapped[list] = mapped_column(JSON, default=list)
    referral_criteria: Mapped[list] = mapped_column(JSON, default=list)
    severity_level: Mapped[str] = mapped_column(String(20), default="mild")
    content_version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
