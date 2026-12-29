from __future__ import annotations

import smtplib
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import require_user
from app.database import get_db
from app.models.reminder import Reminder
from app.models.user import User
from app.services import reminders as service
from app.templating import templates

router = APIRouter(prefix="/reminders", tags=["reminders"])


def _get_or_404(db: Session, reminder_id: int, user_id: int) -> Reminder:
    item = db.query(Reminder).filter(Reminder.id == reminder_id, Reminder.user_id == user_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Herinnering niet gevonden")
    return item


def _page(request: Request, db: Session, user: User, **extra):
    items = db.query(Reminder).filter(Reminder.user_id == user.id).all()
    items.sort(key=lambda r: (r.next_utc is None, r.next_utc or r.due_local))
    context = {
        "user": user,
        "reminders": items,
        "item": None,
        "error": None,
        "default_date": date.today().isoformat(),
        "repeat_labels": service.REPEAT_LABELS,
        "mail_ready": service.mail_configured(user),
        **extra,
    }
    status = 400 if context["error"] else 200
    return templates.TemplateResponse(request, "reminders/list.html", context, status_code=status)


@router.get("")
def list_reminders(
    request: Request,
    on: str = "",
    edit: int | None = None,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    item = _get_or_404(db, edit, user.id) if edit else None
    extra = {"default_date": on} if on else {}
    return _page(request, db, user, item=item, **extra)


def _save(request, db, user, item, title, on, at, tz, repeat, message, send_email):
    try:
        due = datetime.fromisoformat(f"{on}T{at}")
    except ValueError:
        return _page(request, db, user, item=item, error="Vul een geldige datum en tijd in.")
    repeat = repeat if repeat in service.REPEAT_LABELS else "none"
    tz = service.valid_tz(tz)
    next_utc = service.next_fire_utc(due, repeat, tz, service.utc_now())
    if next_utc is None:
        return _page(request, db, user, item=item, error="Dat tijdstip is al voorbij.")
    if item is None:
        item = Reminder(user_id=user.id)
        db.add(item)
    item.title = title.strip()[:200] or "Herinnering"
    item.message = message.strip()
    item.due_local, item.tz, item.repeat, item.next_utc = due, tz, repeat, next_utc
    item.send_email = send_email
    item.snooze_utc = item.popup_at = item.mail_at = None
    item.mail_error = ""
    db.commit()
    return RedirectResponse("/reminders", status_code=303)


@router.post("")
def create_reminder(
    request: Request,
    title: str = Form(""),
    on: str = Form(...),
    at: str = Form(...),
    tz: str = Form(""),
    repeat: str = Form("none"),
    message: str = Form(""),
    send_email: bool = Form(False),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _save(request, db, user, None, title, on, at, tz, repeat, message, send_email)


@router.get("/due")
def due_popups(user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Popups die nog niet weggeklikt zijn (zie static/js/reminders.js)."""
    items = (
        db.query(Reminder)
        .filter(Reminder.user_id == user.id, Reminder.popup_at.isnot(None))
        .order_by(Reminder.popup_at)
        .all()
    )
    return [
        {"id": r.id, "title": r.title, "message": r.message, "when": f"{r.popup_at:%d-%m-%Y %H:%M}"}
        for r in items
    ]


@router.post("/test-mail")
def test_mail(user: User = Depends(require_user)) -> dict:
    if not service.mail_configured(user):
        raise HTTPException(status_code=400, detail="Sla eerst je Gmail-adres en app-wachtwoord op.")
    try:
        service.send_mail(user, "⏰ Testmail", "De herinneringsmail van Productivity Suite werkt.\n")
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Versturen mislukt: {exc}"[:300]) from exc
    return {"ok": True}


@router.post("/{reminder_id}")
def update_reminder(
    reminder_id: int,
    request: Request,
    title: str = Form(""),
    on: str = Form(...),
    at: str = Form(...),
    tz: str = Form(""),
    repeat: str = Form("none"),
    message: str = Form(""),
    send_email: bool = Form(False),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    item = _get_or_404(db, reminder_id, user.id)
    return _save(request, db, user, item, title, on, at, tz, repeat, message, send_email)


@router.post("/{reminder_id}/dismiss")
def dismiss(reminder_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict:
    _get_or_404(db, reminder_id, user.id).popup_at = None
    db.commit()
    return {"ok": True}


@router.post("/{reminder_id}/snooze")
def snooze(
    reminder_id: int,
    minutes: int = Form(10),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict:
    item = _get_or_404(db, reminder_id, user.id)
    item.popup_at = None
    item.snooze_utc = service.utc_now() + timedelta(minutes=min(max(minutes, 1), 7 * 24 * 60))
    db.commit()
    return {"ok": True}


@router.post("/{reminder_id}/delete")
def delete_reminder(reminder_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    db.delete(_get_or_404(db, reminder_id, user.id))
    db.commit()
    return RedirectResponse("/reminders", status_code=303)
