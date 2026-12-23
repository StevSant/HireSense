from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from hiresense.shared.infrastructure.database import Base


class InterviewRoundOrm(Base):
    __tablename__ = "interview_rounds"
    __table_args__ = (Index("ix_interview_rounds_application_id", "application_id"),)

    id: Mapped[uuid_mod.UUID] = mapped_column(Uuid, primary_key=True)
    application_id: Mapped[uuid_mod.UUID] = mapped_column(
        Uuid, ForeignKey("tracked_applications.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    location: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    interviewer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AgendaSnoozeOrm(Base):
    __tablename__ = "agenda_snoozes"

    application_id: Mapped[uuid_mod.UUID] = mapped_column(
        Uuid, ForeignKey("tracked_applications.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
