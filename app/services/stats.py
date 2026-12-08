from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.kanban import KanbanBoard, KanbanCard
from app.models.note import Note
from app.models.pomodoro import PomodoroPhase, PomodoroSession, PomodoroStatus
from app.models.snippet import Snippet
from app.models.sticky import Sticky
from app.models.task import Task, TaskStatus

DAY_CHART_LENGTH = 14
WEEK_CHART_LENGTH = 8
MONTH_CHART_LENGTH = 6


def _week_start(today: date) -> datetime:
    return datetime.combine(today - timedelta(days=today.weekday()), time.min)


def _month_start(today: date) -> datetime:
    return datetime.combine(today.replace(day=1), time.min)


def compute_user_stats(db: Session, user_id: int) -> dict:
    """Simpele productiviteitsstatistieken voor de accountpagina. Bewust
    query-based (geen Python-side property-loops zoals Task.deadline_overdue)
    zodat dit ook bij veel taken/kaarten/notities snel blijft."""
    today = date.today()
    week_start = _week_start(today)
    month_start = _month_start(today)

    total_tasks = db.query(func.count(Task.id)).filter(Task.user_id == user_id).scalar() or 0
    done_tasks = (
        db.query(func.count(Task.id)).filter(Task.user_id == user_id, Task.status == TaskStatus.DONE).scalar() or 0
    )
    completion_rate = round((done_tasks / total_tasks) * 100) if total_tasks else 0

    high_priority_open = (
        db.query(func.count(Task.id))
        .filter(Task.user_id == user_id, Task.priority.is_(True), Task.status != TaskStatus.DONE)
        .scalar()
        or 0
    )

    # "Behaalde deadline" = afgeronde taak met een deadline, klaargezet vóór of op
    # die deadline. Er is geen apart "voltooid op"-veld, dus updated_at (dat
    # bijwerkt bij elke wijziging, inclusief het afvinken) is de beste proxy.
    deadlines_met = (
        db.query(func.count(Task.id))
        .filter(
            Task.user_id == user_id,
            Task.status == TaskStatus.DONE,
            Task.deadline.isnot(None),
            func.date(Task.updated_at) <= Task.deadline,
        )
        .scalar()
        or 0
    )
    deadlines_overdue_open = (
        db.query(func.count(Task.id))
        .filter(Task.user_id == user_id, Task.status != TaskStatus.DONE, Task.deadline.isnot(None), Task.deadline < today)
        .scalar()
        or 0
    )
    tasks_created_this_week = (
        db.query(func.count(Task.id)).filter(Task.user_id == user_id, Task.created_at >= week_start).scalar() or 0
    )
    tasks_created_this_month = (
        db.query(func.count(Task.id)).filter(Task.user_id == user_id, Task.created_at >= month_start).scalar() or 0
    )

    total_notes = db.query(func.count(Note.id)).filter(Note.user_id == user_id).scalar() or 0
    notes_created_this_week = (
        db.query(func.count(Note.id)).filter(Note.user_id == user_id, Note.created_at >= week_start).scalar() or 0
    )
    notes_created_this_month = (
        db.query(func.count(Note.id)).filter(Note.user_id == user_id, Note.created_at >= month_start).scalar() or 0
    )

    card_query = db.query(func.count(KanbanCard.id)).join(
        KanbanBoard, KanbanCard.board_id == KanbanBoard.id
    ).filter(KanbanBoard.user_id == user_id)
    total_cards = card_query.scalar() or 0
    cards_created_this_week = card_query.filter(KanbanCard.created_at >= week_start).scalar() or 0
    cards_created_this_month = card_query.filter(KanbanCard.created_at >= month_start).scalar() or 0

    work_sessions = db.query(PomodoroSession).filter(
        PomodoroSession.user_id == user_id, PomodoroSession.phase == PomodoroPhase.WORK
    )
    sessions_started = work_sessions.count()
    completed_sessions = work_sessions.filter(PomodoroSession.status == PomodoroStatus.COMPLETED)
    sessions_completed = completed_sessions.count()
    focus_minutes_total = (
        db.query(func.coalesce(func.sum(PomodoroSession.planned_minutes), 0))
        .filter(
            PomodoroSession.user_id == user_id,
            PomodoroSession.phase == PomodoroPhase.WORK,
            PomodoroSession.status == PomodoroStatus.COMPLETED,
        )
        .scalar()
        or 0
    )
    focus_minutes_this_week = (
        db.query(func.coalesce(func.sum(PomodoroSession.planned_minutes), 0))
        .filter(
            PomodoroSession.user_id == user_id,
            PomodoroSession.phase == PomodoroPhase.WORK,
            PomodoroSession.status == PomodoroStatus.COMPLETED,
            PomodoroSession.started_at >= week_start,
        )
        .scalar()
        or 0
    )

    return {
        "tasks": {
            "total": total_tasks,
            "done": done_tasks,
            "completion_rate": completion_rate,
            "high_priority_open": high_priority_open,
            "deadlines_met": deadlines_met,
            "deadlines_overdue_open": deadlines_overdue_open,
            "created_this_week": tasks_created_this_week,
            "created_this_month": tasks_created_this_month,
        },
        "notes": {
            "total": total_notes,
            "created_this_week": notes_created_this_week,
            "created_this_month": notes_created_this_month,
        },
        "kanban": {
            "total": total_cards,
            "created_this_week": cards_created_this_week,
            "created_this_month": cards_created_this_month,
        },
        "pomodoro": {
            "sessions_started": sessions_started,
            "sessions_completed": sessions_completed,
            "focus_minutes_total": focus_minutes_total,
            "focus_minutes_this_week": focus_minutes_this_week,
        },
    }


def _last_n_days(n: int, today: date) -> list[date]:
    return [today - timedelta(days=offset) for offset in range(n - 1, -1, -1)]


def _last_n_week_starts(n: int, today: date) -> list[date]:
    this_week_start = today - timedelta(days=today.weekday())
    return [this_week_start - timedelta(weeks=offset) for offset in range(n - 1, -1, -1)]


def _last_n_months(n: int, today: date) -> list[tuple[int, int]]:
    months = []
    year, month = today.year, today.month
    for _ in range(n):
        months.append((year, month))
        month -= 1
        if month == 0:
            month, year = 12, year - 1
    return list(reversed(months))


def _pct(value: float, max_value: float) -> int:
    return round((value / max_value) * 100) if max_value else 0


def _bars(buckets: dict, keys: list, *, label_fn) -> dict:
    """Zet een {key: aantal}-mapping om naar chart-punten met een percentage
    t.o.v. de hoogste waarde in de reeks -- zodat de template puur op basis
    van `pct` de balkhoogte kan zetten -- plus het gemiddelde van de reeks
    (zowel als getal als als `avg_pct`, zodat een gemiddelde-lijn op dezelfde
    schaal als de balken getekend kan worden)."""
    values = [buckets[key] for key in keys]
    max_value = max(values) if values else 0
    avg = round(sum(values) / len(values), 1) if values else 0
    return {
        "points": [
            {"label": label_fn(key), "value": buckets[key], "pct": _pct(buckets[key], max_value)} for key in keys
        ],
        "avg": avg,
        "avg_pct": _pct(avg, max_value),
    }


def _grouped_bars(created: dict, done: dict, keys: list, *, label_fn) -> dict:
    max_value = max([*created.values(), *done.values()]) if keys else 0
    created_values = [created[key] for key in keys]
    done_values = [done[key] for key in keys]
    avg_created = round(sum(created_values) / len(created_values), 1) if created_values else 0
    avg_done = round(sum(done_values) / len(done_values), 1) if done_values else 0
    points = []
    for key in keys:
        c, d = created[key], done[key]
        points.append(
            {
                "label": label_fn(key),
                "created": c,
                "done": d,
                "created_pct": _pct(c, max_value),
                "done_pct": _pct(d, max_value),
            }
        )
    return {
        "points": points,
        "avg_created": avg_created,
        "avg_created_pct": _pct(avg_created, max_value),
        "avg_done": avg_done,
        "avg_done_pct": _pct(avg_done, max_value),
    }


def compute_activity_charts(db: Session, user_id: int) -> dict:
    """Grafiekdata voor de statistiekenpagina: focustijd en aangemaakte/afgeronde
    items per dag/week/maand. Bewust in Python gebucket (i.p.v. SQL GROUP BY per
    databasedialect) -- bij een persoonlijke app is het datavolume klein genoeg
    en blijft de logica zo makkelijk leesbaar en te testen."""
    today = date.today()
    days = _last_n_days(DAY_CHART_LENGTH, today)
    week_starts = _last_n_week_starts(WEEK_CHART_LENGTH, today)
    months = _last_n_months(MONTH_CHART_LENGTH, today)
    range_start = datetime.combine(date(months[0][0], months[0][1], 1), time.min)

    created_timestamps: list[datetime] = []
    for ts, in db.query(Task.created_at).filter(Task.user_id == user_id, Task.created_at >= range_start):
        created_timestamps.append(ts)
    for ts, in db.query(Note.created_at).filter(Note.user_id == user_id, Note.created_at >= range_start):
        created_timestamps.append(ts)
    card_created = (
        db.query(KanbanCard.created_at)
        .join(KanbanBoard, KanbanCard.board_id == KanbanBoard.id)
        .filter(KanbanBoard.user_id == user_id, KanbanCard.created_at >= range_start)
    )
    for ts, in card_created:
        created_timestamps.append(ts)

    done_timestamps = [
        ts
        for ts, in db.query(Task.updated_at).filter(
            Task.user_id == user_id, Task.status == TaskStatus.DONE, Task.updated_at >= range_start
        )
    ]

    focus_rows = db.query(PomodoroSession.started_at, PomodoroSession.planned_minutes).filter(
        PomodoroSession.user_id == user_id,
        PomodoroSession.phase == PomodoroPhase.WORK,
        PomodoroSession.status == PomodoroStatus.COMPLETED,
        PomodoroSession.started_at >= range_start,
    )

    def _week_start_of(d: date) -> date:
        return d - timedelta(days=d.weekday())

    created_by_day = {d: 0 for d in days}
    created_by_week = {w: 0 for w in week_starts}
    created_by_month = {m: 0 for m in months}
    for ts in created_timestamps:
        d = ts.date()
        if d in created_by_day:
            created_by_day[d] += 1
        w = _week_start_of(d)
        if w in created_by_week:
            created_by_week[w] += 1
        ym = (ts.year, ts.month)
        if ym in created_by_month:
            created_by_month[ym] += 1

    done_by_day = {d: 0 for d in days}
    done_by_week = {w: 0 for w in week_starts}
    done_by_month = {m: 0 for m in months}
    for ts in done_timestamps:
        d = ts.date()
        if d in done_by_day:
            done_by_day[d] += 1
        w = _week_start_of(d)
        if w in done_by_week:
            done_by_week[w] += 1
        ym = (ts.year, ts.month)
        if ym in done_by_month:
            done_by_month[ym] += 1

    focus_by_day = {d: 0 for d in days}
    focus_by_month = {m: 0 for m in months}
    for started_at, minutes in focus_rows:
        d = started_at.date()
        if d in focus_by_day:
            focus_by_day[d] += minutes
        ym = (started_at.year, started_at.month)
        if ym in focus_by_month:
            focus_by_month[ym] += minutes

    days_elapsed_this_month = today.day
    focus_avg_per_day_this_month = round(focus_by_month[(today.year, today.month)] / days_elapsed_this_month, 1)

    return {
        "focus_by_day": _bars(focus_by_day, days, label_fn=lambda d: d.strftime("%d/%m")),
        "focus_by_month": _bars(focus_by_month, months, label_fn=lambda ym: date(ym[0], ym[1], 1).strftime("%b")),
        "focus_avg_per_day_this_month": focus_avg_per_day_this_month,
        "items_by_day": _grouped_bars(created_by_day, done_by_day, days, label_fn=lambda d: d.strftime("%d/%m")),
        "items_by_week": _grouped_bars(
            created_by_week, done_by_week, week_starts, label_fn=lambda w: w.strftime("%d/%m")
        ),
        "items_by_month": _grouped_bars(
            created_by_month, done_by_month, months, label_fn=lambda ym: date(ym[0], ym[1], 1).strftime("%b")
        ),
    }


HEATMAP_TYPES = [
    ("all", "Alles"),
    ("notes", "Notities"),
    ("tasks", "Taken"),
    ("cards", "Kanban-kaarten"),
    ("snippets", "Snippets"),
    ("stickies", "Stickies"),
]
HEATMAP_PERIODS = [(3, "3 maanden"), (6, "6 maanden"), (12, "1 jaar")]
_MONTH_NAMES = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def _created_dates(db: Session, user_id: int, kind: str, since: datetime) -> list[date]:
    queries = {
        "notes": db.query(Note.created_at).filter(Note.user_id == user_id, Note.created_at >= since),
        "tasks": db.query(Task.created_at).filter(Task.user_id == user_id, Task.created_at >= since),
        "cards": db.query(KanbanCard.created_at)
        .join(KanbanBoard, KanbanCard.board_id == KanbanBoard.id)
        .filter(KanbanBoard.user_id == user_id, KanbanCard.created_at >= since),
        "snippets": db.query(Snippet.created_at).filter(Snippet.user_id == user_id, Snippet.created_at >= since),
        "stickies": db.query(Sticky.created_at).filter(Sticky.user_id == user_id, Sticky.created_at >= since),
    }
    selected = queries.values() if kind == "all" else [queries[kind]]
    return [created.date() for query in selected for (created,) in query if created]


def compute_heatmap(db: Session, user_id: int, kind: str = "all", months: int = 12) -> dict:
    """Aantal aangemaakte items per dag, als weekkolommen (maandag bovenaan) zoals een
    GitHub-heatmap. Alleen items die nog bestaan tellen mee."""
    kind = kind if kind in dict(HEATMAP_TYPES) else "all"
    months = months if months in dict(HEATMAP_PERIODS) else 12
    today = date.today()
    start = today - timedelta(days=round(months * 365 / 12) - 1)

    counts: dict[date, int] = {}
    for day in _created_dates(db, user_id, kind, datetime.combine(start, time.min)):
        if day <= today:
            counts[day] = counts.get(day, 0) + 1
    highest = max(counts.values(), default=0)

    weeks = []
    cursor = start - timedelta(days=start.weekday())
    previous_month = None
    while cursor <= today:
        days = []
        for offset in range(7):
            day = cursor + timedelta(days=offset)
            if day < start or day > today:
                days.append(None)
                continue
            count = counts.get(day, 0)
            level = min(4, -(-count * 4 // highest)) if count else 0
            days.append({"date": day.isoformat(), "count": count, "level": level})
        first = max(cursor, start)
        label = _MONTH_NAMES[first.month - 1] if first.month != previous_month else ""
        previous_month = first.month
        weeks.append({"label": label, "days": days})
        cursor += timedelta(days=7)
    # Een eerste maand met maar één kolom zou over het volgende label heen vallen.
    if len(weeks) > 1 and weeks[1]["label"]:
        weeks[0]["label"] = ""

    return {
        "kind": kind,
        "months": months,
        "weeks": weeks,
        "total": sum(counts.values()),
        "active_days": len(counts),
        "highest": highest,
        "types": HEATMAP_TYPES,
        "periods": HEATMAP_PERIODS,
    }
