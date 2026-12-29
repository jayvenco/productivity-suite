from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.auth.dependencies import get_current_user
from app.config import BASE_DIR, settings
from app.database import Base, SessionLocal, engine
from app.models.user import User
from app.routers import (
    account,
    ai,
    api,
    auth,
    calendar,
    clip,
    graph,
    inbox,
    kanban,
    mindmap,
    note_templates,
    notes,
    pwa,
    pomodoro,
    reminders,
    scratchpad,
    search,
    settings as settings_router,
    snippets,
    stats,
    stickies,
    tasks,
    voice,
)
from app.services.backup import start_backup_scheduler
from app.services.snippet_git import start_auto_push
from app.services.note_templates import seed_builtin_templates
from app.services.migrate import run_lightweight_migrations
from app.services.reminders import start_reminder_scheduler
from app.services.seed import seed_default_user_and_board
from app.services.tags import backfill_tag_colors

Base.metadata.create_all(bind=engine)
run_lightweight_migrations(engine)

with SessionLocal() as db:
    seed_default_user_and_board(db)
    backfill_tag_colors(db)
    seed_builtin_templates(db)

start_backup_scheduler()
start_auto_push()
start_reminder_scheduler()

app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")

app.include_router(pwa.router)
app.include_router(auth.router)
app.include_router(account.router)
app.include_router(ai.router)
app.include_router(tasks.router)
app.include_router(clip.router)
app.include_router(kanban.router)
app.include_router(mindmap.router)
app.include_router(note_templates.router)  # vóór notes: literal paden eerst
app.include_router(notes.router)
app.include_router(calendar.router)
app.include_router(reminders.router)
app.include_router(graph.router)
app.include_router(pomodoro.router)
app.include_router(inbox.router)
app.include_router(scratchpad.router)
app.include_router(snippets.router)
app.include_router(stickies.router)
app.include_router(settings_router.router)
app.include_router(stats.router)
app.include_router(voice.router)
app.include_router(search.router)
app.include_router(api.router)


@app.get("/")
def home(request: Request, user: User | None = Depends(get_current_user)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse("/calendar", status_code=303)
