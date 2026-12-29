from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class Reminder(Base):
    """Een herinnering op een vast tijdstip. `due_local` is wat de gebruiker intikte, in
    tijdzone `tz` (van de browser); de *_utc-velden zijn naive UTC, zodat de tijdzone van
    de container niet uitmaakt."""

    __tablename__ = "reminders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text, default="")
    due_local: Mapped[datetime] = mapped_column(DateTime)
    tz: Mapped[str] = mapped_column(String(60))
    repeat: Mapped[str] = mapped_column(String(10), default="none")
    send_email: Mapped[bool] = mapped_column(Boolean, default=True)
    next_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    snooze_utc: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Het tijdstip (lokaal) waarvoor de popup nog niet weggeklikt is.
    popup_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mail_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mail_attempts: Mapped[int] = mapped_column(Integer, default=0)
    mail_error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
