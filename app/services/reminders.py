"""Herinneringen: tijdstippen uitrekenen, laten afgaan en mailen."""

from __future__ import annotations

import logging
import smtplib
import threading
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models.reminder import Reminder
from app.models.user import User
from app.services.recurrence import _monthly_date

log = logging.getLogger(__name__)

REPEAT_LABELS = {
    "none": "Niet herhalen",
    "daily": "Elke dag",
    "weekly": "Elke week",
    "monthly": "Elke maand",
    "yearly": "Elk jaar",
}
DEFAULT_TZ = "Europe/Amsterdam"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
MAX_MAIL_ATTEMPTS = 5


def valid_tz(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_TZ
    return name


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def to_utc(local: datetime, tz: str) -> datetime:
    return local.replace(tzinfo=ZoneInfo(tz)).astimezone(UTC).replace(tzinfo=None)


def _nth(start: datetime, repeat: str, index: int) -> datetime:
    if repeat in ("daily", "weekly"):
        return start + timedelta(days=index * (1 if repeat == "daily" else 7))
    day = _monthly_date(start.date(), index * (1 if repeat == "monthly" else 12))
    return datetime.combine(day, start.time())


def next_fire_utc(start: datetime, repeat: str, tz: str, after: datetime) -> datetime | None:
    """Eerste voorkomen (als UTC) ná `after`; None als een eenmalige al geweest is."""
    if repeat == "none":
        due = to_utc(start, tz)
        return due if due > after else None
    per = {"daily": 1, "weekly": 7, "monthly": 31, "yearly": 366}[repeat]
    index = max(0, (after - to_utc(start, tz)).days // per - 1)
    while True:
        due = to_utc(_nth(start, repeat, index), tz)
        if due > after:
            return due
        index += 1


def dates_between(reminder: Reminder, start: date, end: date) -> list[date]:
    """Dagen binnen [start, end] waarop deze herinnering op de kalender staat."""
    first = reminder.due_local
    if reminder.repeat == "none":
        return [first.date()] if start <= first.date() <= end else []
    per = {"daily": 1, "weekly": 7, "monthly": 31, "yearly": 366}[reminder.repeat]
    index = max(0, (start - first.date()).days // per - 1)
    found: list[date] = []
    while (day := _nth(first, reminder.repeat, index).date()) <= end:
        if day >= start:
            found.append(day)
        index += 1
    return found


def mail_configured(user: User) -> bool:
    return bool(user.smtp_user and user.smtp_password)


def send_mail(user: User, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = user.smtp_user
    message["To"] = user.reminder_email or user.smtp_user
    message["Subject"] = " ".join(subject.split())
    message.set_content(body)
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as smtp:
        smtp.login(user.smtp_user, user.smtp_password)
        smtp.send_message(message)


def process_due(db: Session, now: datetime | None = None) -> None:
    """Zet voor alles wat aan de beurt is de popup en de mail klaar, en verstuur de mail.
    Gemiste herhalingen (app stond uit) worden niet stuk voor stuk ingehaald."""
    now = now or utc_now()
    due = db.query(Reminder).filter(or_(Reminder.next_utc <= now, Reminder.snooze_utc <= now)).all()
    for item in due:
        fired_utc = min(t for t in (item.next_utc, item.snooze_utc) if t is not None and t <= now)
        item.popup_at = fired_utc.replace(tzinfo=UTC).astimezone(ZoneInfo(item.tz)).replace(tzinfo=None)
        if item.next_utc is not None and item.next_utc <= now:
            item.next_utc = next_fire_utc(item.due_local, item.repeat, item.tz, now)
        if item.snooze_utc is not None and item.snooze_utc <= now:
            item.snooze_utc = None
        if item.send_email:
            item.mail_at, item.mail_attempts, item.mail_error = item.popup_at, 0, ""
    db.commit()

    for item in db.query(Reminder).filter(Reminder.mail_at.isnot(None)).all():
        user = db.get(User, item.user_id)
        if not mail_configured(user):
            item.mail_at, item.mail_error = None, "Mail is niet ingesteld (Settings → Herinneringsmail)."
        else:
            body = f"Herinnering: {item.title}\nTijd: {item.mail_at:%d-%m-%Y %H:%M}\n\n{item.message}".rstrip()
            try:
                send_mail(user, f"⏰ {item.title}", body + "\n")
                item.mail_at, item.mail_error = None, ""
            except (smtplib.SMTPException, OSError, ValueError) as exc:
                item.mail_attempts += 1
                item.mail_error = f"Mail niet verstuurd: {exc}"[:300]
                if item.mail_attempts >= MAX_MAIL_ATTEMPTS:
                    item.mail_at = None
        db.commit()


def start_reminder_scheduler() -> None:
    """Daemon-thread in de app zelf: geen extra container of cron nodig."""
    if not settings.reminders_enabled:
        return

    def loop() -> None:
        while True:
            try:
                with SessionLocal() as db:
                    process_due(db)
            except Exception:  # de thread mag nooit stoppen
                log.exception("Herinneringen verwerken mislukt")
            threading.Event().wait(30)

    threading.Thread(target=loop, name="reminders", daemon=True).start()
