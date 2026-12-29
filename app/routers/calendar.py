from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, selectinload

from app.auth.dependencies import require_user
from app.database import get_db
from app.models.calendar_event import CalendarEvent
from app.models.kanban import KanbanBoard, KanbanCard
from app.models.note import Note
from app.models.reminder import Reminder
from app.models.task import Task, TaskStatus
from app.models.user import User
from app.services.calendar_grid import DUTCH_MONTHS, DUTCH_WEEKDAYS, add_months, month_weeks, week_dates
from app.services.reminders import dates_between
from app.services.recurrence import RECURRENCE_LABELS, next_occurrence, occurrences
from app.services.tags import resolve_tags
from app.templating import templates

router = APIRouter(prefix="/calendar", tags=["calendar"])


def _get_event_or_404(db: Session, event_id: int, user_id: int) -> CalendarEvent:
    event = (
        db.query(CalendarEvent)
        .options(selectinload(CalendarEvent.tags))
        .filter(CalendarEvent.id == event_id, CalendarEvent.user_id == user_id)
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Afspraak niet gevonden")
    return event


def _events_in_range(user_id: int, start: date, end: date):
    """Losse afspraken in het bereik, plus herhalende die al begonnen zijn en nog niet
    afgelopen (de exacte voorkomens worden daarna in Python uitgerekend)."""
    return and_(
        CalendarEvent.user_id == user_id,
        or_(
            and_(CalendarEvent.recurrence.in_(["weekly", "monthly"]), CalendarEvent.event_date <= end,
                 or_(CalendarEvent.recurrence_until.is_(None), CalendarEvent.recurrence_until >= start)),
            and_(CalendarEvent.event_date >= start, CalendarEvent.event_date <= end),
        ),
    )


def _apply_recurrence(event: CalendarEvent, recurrence: str, until: str) -> None:
    event.recurrence = recurrence if recurrence in ("weekly", "monthly") else "none"
    event.recurrence_until = date.fromisoformat(until) if until and event.recurrence != "none" else None


def _items_by_date(
    days: list[date], user_id: int, db: Session
) -> tuple[dict[date, list[Task]], dict[date, list[CalendarEvent]]]:
    start, end = days[0], days[-1]
    tasks = (
        db.query(Task)
        .filter(
            Task.user_id == user_id,
            Task.archived_at.is_(None),
            Task.deadline.isnot(None),
            Task.deadline >= start,
            Task.deadline <= end,
        )
        .all()
    )
    events = (
        db.query(CalendarEvent)
        .options(selectinload(CalendarEvent.tags))
        .filter(_events_in_range(user_id, start, end))
        .all()
    )

    tasks_by_date: dict[date, list[Task]] = {}
    for task in tasks:
        tasks_by_date.setdefault(task.deadline, []).append(task)

    events_by_date: dict[date, list[CalendarEvent]] = {}
    for event in events:
        for occurrence in occurrences(event.event_date, event.recurrence, event.recurrence_until, start, end):
            events_by_date.setdefault(occurrence, []).append(event)

    return tasks_by_date, events_by_date


def _reminders_by_date(days: list[date], user_id: int, db: Session) -> dict[date, list[Reminder]]:
    result: dict[date, list[Reminder]] = {}
    for item in db.query(Reminder).filter(Reminder.user_id == user_id).all():
        for day in dates_between(item, days[0], days[-1]):
            result.setdefault(day, []).append(item)
    for items in result.values():
        items.sort(key=lambda r: r.due_local.time())
    return result


def _overview(user_id: int, db: Session) -> dict:
    """Snel overzicht onder de kalender: waar loopt het nu op, zonder apart naar
    Taken/Notities/Kanban te hoeven navigeren. Bewust klein gehouden (top 3 per
    categorie) -- dit is een samenvatting, geen vervanging van de volle lijsten."""
    high_priority_tasks = (
        db.query(Task)
        .filter(Task.user_id == user_id, Task.priority.is_(True), Task.status != TaskStatus.DONE)
        .order_by(Task.deadline.is_(None), Task.deadline)
        .all()
    )
    recent_notes = (
        db.query(Note).filter(Note.user_id == user_id).order_by(Note.updated_at.desc()).limit(3).all()
    )
    recent_cards = (
        db.query(KanbanCard)
        .options(selectinload(KanbanCard.column))
        .join(KanbanBoard, KanbanCard.board_id == KanbanBoard.id)
        .filter(KanbanBoard.user_id == user_id)
        .order_by(KanbanCard.created_at.desc())
        .limit(3)
        .all()
    )
    today = date.today()
    recurring = []
    for event in (
        db.query(CalendarEvent)
        .filter(CalendarEvent.user_id == user_id, CalendarEvent.recurrence.in_(["weekly", "monthly"]))
        .all()
    ):
        upcoming = next_occurrence(event.event_date, event.recurrence, event.recurrence_until, today)
        if upcoming is not None:  # al afgelopen reeksen horen niet meer in het overzicht
            recurring.append((upcoming, event))
    recurring.sort(key=lambda item: item[0])
    return {
        "recurring_events": recurring,
        "high_priority_tasks": high_priority_tasks,
        "recent_notes": recent_notes,
        "recent_cards": recent_cards,
    }


def _marked_dates(days: list[date], user_id: int, db: Session) -> set[date]:
    """Dagen binnen dit bereik die een taak-deadline of afspraak hebben --
    voor de rode stipjes in het mini-kalender-widgetje in de sidebar."""
    start, end = days[0], days[-1]
    task_dates = {
        row[0]
        for row in db.query(Task.deadline)
        .filter(
            Task.user_id == user_id,
            Task.archived_at.is_(None),
            Task.deadline.isnot(None),
            Task.deadline >= start,
            Task.deadline <= end,
        )
        .all()
    }
    event_dates = {
        occurrence
        for event in db.query(CalendarEvent).filter(_events_in_range(user_id, start, end)).all()
        for occurrence in occurrences(event.event_date, event.recurrence, event.recurrence_until, start, end)
    }
    return task_dates | event_dates | set(_reminders_by_date(days, user_id, db))


@router.get("/widget")
def calendar_widget(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Kleine JSON-feed voor het mini-kalender-widgetje in de sidebar (zelfde
    opzet als /tasks/upcoming voor de deadlines-widget)."""
    today = date.today()
    year = year or today.year
    month = month or today.month
    weeks = month_weeks(year, month)
    days = [d for week in weeks for d in week]
    marked = _marked_dates(days, user.id, db)
    prev_year, prev_month = add_months(year, month, -1)
    next_year, next_month = add_months(year, month, 1)

    return {
        "label": f"{DUTCH_MONTHS[month - 1]} {year}",
        "day_labels": DUTCH_WEEKDAYS,
        "prev": {"year": prev_year, "month": prev_month},
        "next": {"year": next_year, "month": next_month},
        "weeks": [
            [
                {
                    "date": d.isoformat(),
                    "day": d.day,
                    "in_month": d.month == month,
                    "is_today": d == today,
                    "has_items": d in marked,
                }
                for d in week
            ]
            for week in weeks
        ],
    }


@router.get("")
def calendar_view(
    request: Request,
    view: str = "month",
    year: int | None = None,
    month: int | None = None,
    day: str | None = None,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    today = date.today()
    view = view if view in {"month", "week"} else "month"
    current_month: int | None = None

    if view == "week":
        reference = date.fromisoformat(day) if day else today
        days = week_dates(reference)
        weeks = [days]
        prev_url = f"/calendar?view=week&day={(days[0] - timedelta(days=7)).isoformat()}"
        next_url = f"/calendar?view=week&day={(days[0] + timedelta(days=7)).isoformat()}"
        title = f"Week van {days[0].day} {DUTCH_MONTHS[days[0].month - 1]} {days[0].year}"
    else:
        year = year or today.year
        month = month or today.month
        current_month = month
        weeks = month_weeks(year, month)
        days = [d for week in weeks for d in week]
        prev_year, prev_month = add_months(year, month, -1)
        next_year, next_month = add_months(year, month, 1)
        prev_url = f"/calendar?year={prev_year}&month={prev_month}"
        next_url = f"/calendar?year={next_year}&month={next_month}"
        title = f"{DUTCH_MONTHS[month - 1]} {year}"

    tasks_by_date, events_by_date = _items_by_date(days, user.id, db)
    overview = _overview(user.id, db)

    return templates.TemplateResponse(
        request,
        "calendar/board.html",
        {
            "user": user,
            "view": view,
            "weeks": weeks,
            "title": title,
            "prev_url": prev_url,
            "next_url": next_url,
            "today": today,
            "current_month": current_month,
            "tasks_by_date": tasks_by_date,
            "events_by_date": events_by_date,
            "reminders_by_date": _reminders_by_date(days, user.id, db),
            "day_labels": DUTCH_WEEKDAYS,
            **overview,
        },
    )


@router.get("/events/new")
def new_event_form(request: Request, on: str | None = None, user: User = Depends(require_user)):
    return templates.TemplateResponse(
        request, "calendar/form.html", {"user": user, "event": None, "default_date": on or date.today().isoformat(), "recurrence_labels": RECURRENCE_LABELS}
    )


@router.post("/events")
def create_event(
    title: str = Form(...),
    event_date: str = Form(...),
    description: str = Form(""),
    tags: str = Form(""),
    recurrence: str = Form("none"),
    recurrence_until: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    parsed_date = date.fromisoformat(event_date)
    event = CalendarEvent(user_id=user.id, title=title.strip(), event_date=parsed_date, description=description)
    _apply_recurrence(event, recurrence, recurrence_until)
    event.tags = resolve_tags(db, tags)
    db.add(event)
    db.commit()
    return RedirectResponse(f"/calendar?year={parsed_date.year}&month={parsed_date.month}", status_code=303)


@router.get("/events/{event_id}/edit")
def edit_event_form(
    event_id: int, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
):
    event = _get_event_or_404(db, event_id, user.id)
    return templates.TemplateResponse(
        request, "calendar/form.html", {"user": user, "event": event, "default_date": None, "recurrence_labels": RECURRENCE_LABELS}
    )


@router.post("/events/{event_id}")
def update_event(
    event_id: int,
    title: str = Form(...),
    event_date: str = Form(...),
    description: str = Form(""),
    tags: str = Form(""),
    recurrence: str = Form("none"),
    recurrence_until: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    event = _get_event_or_404(db, event_id, user.id)
    parsed_date = date.fromisoformat(event_date)
    _apply_recurrence(event, recurrence, recurrence_until)
    event.title = title.strip()
    event.event_date = parsed_date
    event.description = description
    event.tags = resolve_tags(db, tags)
    db.commit()
    return RedirectResponse(f"/calendar?year={parsed_date.year}&month={parsed_date.month}", status_code=303)


@router.post("/events/{event_id}/delete")
def delete_event(event_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    event = _get_event_or_404(db, event_id, user.id)
    year, month = event.event_date.year, event.event_date.month
    db.delete(event)
    db.commit()
    return RedirectResponse(f"/calendar?year={year}&month={month}", status_code=303)


@router.post("/events/{event_id}/stop-recurrence")
def stop_recurrence(event_id: int, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Stopt de herhaling vanaf nu: voorkomens tot en met vandaag blijven staan, daarna
    verdwijnen ze (recurrence_until = laatste voorkomen tot en met vandaag)."""
    event = _get_event_or_404(db, event_id, user.id)
    if event.recurrence != "none":
        today = date.today()
        past = occurrences(event.event_date, event.recurrence, event.recurrence_until, event.event_date, today)
        event.recurrence_until = past[-1] if past else event.event_date
        if event.recurrence_until == event.event_date:
            event.recurrence = "none"
            event.recurrence_until = None
        db.commit()
    return RedirectResponse("/calendar", status_code=303)
