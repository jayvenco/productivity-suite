from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.auth.dependencies import require_user
from app.auth.security import hash_password, verify_password
from app.config import settings
from app.database import Base, engine, get_db
from app.models.user import User
from app.routers.settings import (
    AVAILABLE_ACCENTS,
    AVAILABLE_BACKGROUNDS,
    AVAILABLE_DENSITIES,
    AVAILABLE_FONT_SIZES,
    AVAILABLE_FONTS,
    AVAILABLE_LINE_SPACINGS,
    AVAILABLE_THEMES,
)
from app.services import backup as backup_service
from app.services import snippet_git
from app.services.api_tokens import generate_api_token, hash_api_token
from app.services.navigation import NAV_MODULES
from app.services.migrate import run_lightweight_migrations
from app.templating import templates

router = APIRouter(prefix="/account", tags=["account"])


def _sqlite_path_from_url(url: str) -> Path:
    """Leidt het bestandspad af uit settings.database_url i.p.v. een vast
    "app.db" aan te nemen -- moet ook kloppen als DATABASE_URL afwijkt (bv. in
    tests, die een eigen test.db gebruiken)."""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        raise RuntimeError("Backup/restore wordt alleen voor SQLite ondersteund")
    return Path(url[len(prefix) :])


DB_PATH = _sqlite_path_from_url(settings.database_url)
# Tabellen die in elke versie van deze app al bestonden -- een backup die dit
# mist is geen (herkenbare) Productivity Suite-database.
_REQUIRED_TABLES = {"users", "tasks", "tags"}


def _appearance_context() -> dict:
    return {
        "available_fonts": AVAILABLE_FONTS,
        "available_font_sizes": AVAILABLE_FONT_SIZES,
        "available_densities": AVAILABLE_DENSITIES,
        "available_themes": AVAILABLE_THEMES,
        "available_accents": AVAILABLE_ACCENTS,
        "available_line_spacings": AVAILABLE_LINE_SPACINGS,
        "available_backgrounds": AVAILABLE_BACKGROUNDS,
        "nav_modules": NAV_MODULES,
    }


def _account_context(
    db: Session,
    user_id: int,
    *,
    error: str | None = None,
    success: str | None = None,
    new_api_token: str | None = None,
) -> dict:
    return {
        "error": error,
        "success": success,
        "new_api_token": new_api_token,
        "monthly_backups": [
            {"name": p.name, "size_kb": max(1, p.stat().st_size // 1024), "modified": datetime.fromtimestamp(p.stat().st_mtime)}
            for p in backup_service.list_monthly_backups()
        ],
        "git_configured": snippet_git.is_configured(),
        "git_repo": snippet_git.get_config()["repo"],
        "git_branch": snippet_git.get_config()["branch"],
        "git_has_token": bool(snippet_git.get_config()["token"]),
        "git_auto": snippet_git.get_config()["auto"],
        "git_status": snippet_git.last_status(),
        "monthly_backup_dir": str(backup_service.MONTHLY_DIR),
        **_appearance_context(),
    }


@router.get("")
def account_form(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "account/form.html", {"user": user, **_account_context(db, user.id)})


@router.post("")
def update_account(
    request: Request,
    current_password: str = Form(...),
    new_username: str = Form(...),
    new_password: str = Form(""),
    new_password_confirm: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    if not verify_password(current_password, user.password_hash):
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Huidig wachtwoord klopt niet")},
            status_code=401,
        )

    if new_password and new_password != new_password_confirm:
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Nieuwe wachtwoorden komen niet overeen")},
            status_code=400,
        )

    existing = db.query(User).filter(User.username == new_username, User.id != user.id).first()
    if existing is not None:
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Gebruikersnaam is al in gebruik")},
            status_code=400,
        )

    user.username = new_username.strip()
    if new_password:
        user.password_hash = hash_password(new_password)
        user.using_default_password = False
    db.commit()

    return templates.TemplateResponse(
        request, "account/form.html", {"user": user, **_account_context(db, user.id, success="Opgeslagen")}
    )


# ---- API-token (voor externe agents/scripts, zie /api/v1/...) ----


@router.post("/api-token/generate")
def generate_api_token_route(
    request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)
):
    token = generate_api_token()
    user.api_token_hash = hash_api_token(token)
    db.commit()
    return templates.TemplateResponse(
        request, "account/form.html", {"user": user, **_account_context(db, user.id, new_api_token=token)}
    )


@router.post("/api-token/revoke")
def revoke_api_token_route(user: User = Depends(require_user), db: Session = Depends(get_db)):
    user.api_token_hash = None
    db.commit()
    return RedirectResponse("/account", status_code=303)


# ---- OpenAI API-sleutel (voor voice-commando-interpretatie, zie app/routers/voice.py) ----


@router.post("/openai-key")
def save_openai_key(
    openai_api_key: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    if openai_api_key.strip():
        user.openai_api_key = openai_api_key.strip()
        db.commit()
    return RedirectResponse("/account", status_code=303)


@router.post("/openai-key/clear")
def clear_openai_key(user: User = Depends(require_user), db: Session = Depends(get_db)):
    user.openai_api_key = None
    db.commit()
    return RedirectResponse("/account", status_code=303)


@router.post("/reminder-mail")
def save_reminder_mail(
    smtp_user: str = Form(...),
    smtp_password: str = Form(""),
    reminder_email: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    user.smtp_user = smtp_user.strip()
    password = "".join(smtp_password.split())  # Google toont het app-wachtwoord met spaties
    if password:
        user.smtp_password = password
    user.reminder_email = reminder_email.strip() or None
    db.commit()
    return RedirectResponse("/account#reminder-mail", status_code=303)


@router.post("/reminder-mail/clear")
def clear_reminder_mail(user: User = Depends(require_user), db: Session = Depends(get_db)):
    user.smtp_user = user.smtp_password = user.reminder_email = None
    db.commit()
    return RedirectResponse("/account#reminder-mail", status_code=303)


@router.post("/openai-key/test")
async def test_openai_key(openai_api_key: str = Form(""), user: User = Depends(require_user)) -> dict:
    """Test de sleutel die in het formulierveld staat (nog niet per se opgeslagen) tegen
    de OpenAI API, i.p.v. altijd de al-opgeslagen sleutel -- zo kun je een nieuwe sleutel
    controleren vóórdat je 'm opslaat. Gebruikt het lichtste mogelijke endpoint
    (modellen opvragen) zodat testen geen tokens/kosten met zich meebrengt."""
    key = openai_api_key.strip() or (user.openai_api_key or "")
    if not key:
        return {"valid": False, "message": "Vul eerst een sleutel in."}

    try:
        async with httpx.AsyncClient(timeout=15) as http_client:
            response = await http_client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {key}"},
            )
    except httpx.HTTPError:
        return {"valid": False, "message": "Kon geen verbinding maken met de OpenAI API."}

    if response.status_code == 200:
        return {"valid": True, "message": "Sleutel werkt."}
    if response.status_code == 401:
        return {"valid": False, "message": "Ongeldige sleutel (401 Unauthorized)."}
    return {"valid": False, "message": f"OpenAI gaf een foutmelding ({response.status_code})."}


# ---- Whisper/Speaches-instellingen (voice-notities, zie app/routers/voice.py) ----
# De verbindingstest zelf staat in app/routers/voice.py (POST /voice/test-connection),
# dicht bij de rest van de Whisper-aanroeplogica.


@router.post("/whisper-settings")
def save_whisper_settings(
    whisper_service_url: str = Form(""),
    whisper_model: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    user.whisper_service_url = whisper_service_url.strip() or None
    user.whisper_model = whisper_model.strip() or None
    db.commit()
    return RedirectResponse("/account", status_code=303)


@router.post("/whisper-settings/clear")
def clear_whisper_settings(user: User = Depends(require_user), db: Session = Depends(get_db)):
    user.whisper_service_url = None
    user.whisper_model = None
    db.commit()
    return RedirectResponse("/account", status_code=303)


# ---- Backup (export/import van de hele SQLite-database) ----


@router.get("/backup/export")
def export_backup(user: User = Depends(require_user)):
    """Exporteert een consistente snapshot via VACUUM INTO -- dat werkt veilig
    naast een lopende app (i.p.v. het live .db-bestand zelf kopiëren), en
    compact meteen mee."""
    fd, tmp_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(tmp_path)  # VACUUM INTO eist een doelpad dat nog niet bestaat

    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute("VACUUM INTO ?", (tmp_path,))
    finally:
        conn.close()

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"productivity-suite-backup-{timestamp}.db"
    return FileResponse(
        tmp_path,
        filename=filename,
        media_type="application/octet-stream",
        background=BackgroundTask(os.remove, tmp_path),
    )


@router.post("/backup/import")
async def import_backup(
    request: Request,
    backup_file: UploadFile = File(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    contents = await backup_file.read()
    if not contents.startswith(b"SQLite format 3\x00"):
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Dit is geen geldig SQLite-databasebestand.")},
            status_code=400,
        )

    fd, tmp_path = tempfile.mkstemp(suffix=".db")
    with os.fdopen(fd, "wb") as f:
        f.write(contents)

    try:
        check_conn = sqlite3.connect(tmp_path)
        try:
            tables = {row[0] for row in check_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            check_conn.close()
    except sqlite3.DatabaseError:
        os.remove(tmp_path)
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Bestand kon niet als database gelezen worden.")},
            status_code=400,
        )

    if not _REQUIRED_TABLES.issubset(tables):
        os.remove(tmp_path)
        return templates.TemplateResponse(
            request,
            "account/form.html",
            {"user": user, **_account_context(db, user.id, error="Dit lijkt geen Productivity Suite-back-up te zijn.")},
            status_code=400,
        )

    # Deze request se eigen db-sessie moet dicht vóórdat we het bestand vervangen,
    # en de connectie-pool erna leeggemaakt zodat volgende requests het nieuwe
    # bestand oppikken i.p.v. een al-open handle naar het oude.
    db.close()
    engine.dispose()

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    safety_copy = DB_PATH.parent / f"{DB_PATH.name}.before-import-{timestamp}"
    if DB_PATH.exists():
        shutil.copy2(DB_PATH, safety_copy)
    shutil.move(tmp_path, DB_PATH)

    # De geïmporteerde back-up kan van een oudere appversie zijn -- vul
    # ontbrekende tabellen/kolommen aan zodat de huidige code er meteen mee werkt.
    Base.metadata.create_all(bind=engine)
    run_lightweight_migrations(engine)

    return RedirectResponse("/login", status_code=303)


# ---- Maandelijkse backups in de map "backup": nu maken, downloaden, terugzetten ----


@router.post("/backup/monthly/run")
def run_monthly_backup(user: User = Depends(require_user)):
    backup_service.backup_monthly(force=True)
    return RedirectResponse("/account#backup", status_code=303)


@router.get("/backup/monthly/{name}/download")
def download_monthly_backup(name: str, user: User = Depends(require_user)):
    path = backup_service.resolve_monthly_backup(name)
    if path is None:
        return RedirectResponse("/account#backup", status_code=303)
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@router.post("/backup/monthly/{name}/restore")
def restore_monthly_backup(
    name: str,
    request: Request,
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    path = backup_service.resolve_monthly_backup(name)
    error = None
    if path is None:
        error = "Backup niet gevonden."
    else:
        try:
            check = sqlite3.connect(path)
            try:
                tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            finally:
                check.close()
            if not _REQUIRED_TABLES.issubset(tables):
                error = "Dit lijkt geen Productivity Suite-back-up te zijn."
        except sqlite3.DatabaseError:
            error = "Bestand kon niet als database gelezen worden."
    if error:
        return templates.TemplateResponse(
            request, "account/form.html", {"user": user, **_account_context(db, user.id, error=error)}, status_code=400
        )

    db.close()
    engine.dispose()
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    if DB_PATH.exists():  # vangnet: de huidige stand blijft bewaard naast de database
        shutil.copy2(DB_PATH, DB_PATH.parent / f"{DB_PATH.name}.before-restore-{timestamp}")
    shutil.copy2(path, DB_PATH)
    Base.metadata.create_all(bind=engine)
    run_lightweight_migrations(engine)
    return RedirectResponse("/login", status_code=303)


# ---- Snippets naar git pushen ----


@router.post("/snippets-git/push")
def push_snippets_to_git(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        message = snippet_git.push_snippets(db)
        ctx = _account_context(db, user.id, success=message)
        status = 200
    except snippet_git.GitPushError as exc:
        ctx = _account_context(db, user.id, error=f"Pushen naar git mislukt: {exc}")
        status = 400
    return templates.TemplateResponse(request, "account/form.html", {"user": user, **ctx}, status_code=status)


@router.post("/snippets-git/settings")
def save_snippets_git_settings(
    request: Request,
    repo: str = Form(""),
    token: str = Form(""),
    branch: str = Form("main"),
    auto: str = Form(""),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    repo = repo.strip()
    if repo and not repo.startswith("https://"):
        ctx = _account_context(db, user.id, error="Gebruik de https-URL van de repo (https://github.com/jij/snippets.git).")
        return templates.TemplateResponse(request, "account/form.html", {"user": user, **ctx}, status_code=400)
    snippet_git.save_config(repo, token, branch, bool(auto))
    ctx = _account_context(db, user.id, success="Git-instellingen opgeslagen.")
    return templates.TemplateResponse(request, "account/form.html", {"user": user, **ctx})


@router.post("/snippets-git/clear")
def clear_snippets_git_settings(user: User = Depends(require_user)):
    snippet_git.clear_config()
    return RedirectResponse("/account#snippets-git", status_code=303)
