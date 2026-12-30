from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import require_user
from app.database import get_db
from app.models.user import User
from app.services import backgrounds
from app.services.navigation import NAV_MODULE_KEYS, NAV_MODULES

router = APIRouter(prefix="/settings", tags=["settings"])

AVAILABLE_THEMES = [
    "dracula", "one-dark-pro", "nord", "light", "nexmail", "macos-light", "anchor", "anchor-solid", "white",
    "bubbles",
]

# (id, label). id is ook de data-font-waarde die app.css afvangt met
# [data-font="..."] om --font-sans/--font-heading te zetten.
AVAILABLE_FONTS = [
    ("system", "Systeemstandaard"),
    ("inter", "Inter"),
    ("roboto", "Roboto"),
    ("open-sans", "Open Sans"),
    ("lato", "Lato"),
    ("poppins", "Poppins"),
    ("nunito", "Nunito"),
    ("source-sans", "Source Sans 3"),
    ("merriweather", "Merriweather"),
    ("fira-sans", "Fira Sans"),
    ("dm-sans", "DM Sans"),
    ("playfair-display", "Playfair Display"),
    ("alegreya-sans", "Alegreya Sans"),
    ("bitter", "Bitter"),
    ("exo-2", "Exo 2"),
    ("cuprum", "Cuprum"),
    ("carrois-gothic", "Carrois Gothic"),
    ("bebas-neue", "Bebas Neue"),
    ("hack", "Hack (monospace)"),
    ("jetbrains-mono", "JetBrains Mono (monospace)"),
    ("fira-code", "Fira Code (monospace)"),
    ("consolas", "Consolas (monospace, alleen als lokaal geïnstalleerd)"),
]
AVAILABLE_FONT_IDS = {font_id for font_id, _ in AVAILABLE_FONTS}

AVAILABLE_FONT_SIZES = [11, 12, 13, 14, 15, 16, 17, 18]

AVAILABLE_DENSITIES = [
    ("comfortable", "Comfortabel"),
    ("compact", "Compact"),
    ("xcompact", "Extra compact"),
]

# (id, label). id is ook de data-accent-waarde; "theme" = de eigen kleur van het thema.
AVAILABLE_ACCENTS = [
    ("theme", "Van het thema"),
    ("orange", "Oranje"),
    ("green", "Groen"),
    ("blue", "Blauw"),
    ("azure", "Azuur"),
    ("grey", "Grijs"),
    ("tan", "Lichtbruin"),
]

# (id, label). id is ook de data-line-spacing-waarde die app.css afvangt (--line-height/--para-gap).
AVAILABLE_LINE_SPACINGS = [
    ("minimal", "Minimaal"),
    ("compact", "Compact"),
    ("normal", "Normaal"),
    ("relaxed", "Ruim"),
]

# (id, label). id is ook de data-background-waarde die app.css afvangt om de
# juiste afbeelding uit app/static/images/backgrounds/ te tonen.
AVAILABLE_BACKGROUNDS = [
    ("none", "Geen"),
    ("nature", "Natuur (bos)"),
    ("mountains", "Bergen (schemer)"),
    ("space", "Heelal (sterrenhemel)"),
]
AVAILABLE_BACKGROUND_IDS = {bg_id for bg_id, _ in AVAILABLE_BACKGROUNDS}

MIN_BACKGROUND_OPACITY = 10
MAX_BACKGROUND_OPACITY = 70


@router.post("/theme")
def set_theme(
    theme: str = Form(...),
    redirect_to: str = Form("/"),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    if theme in AVAILABLE_THEMES:
        user.theme = theme
        db.commit()
    return RedirectResponse(redirect_to, status_code=303)


@router.post("/accent")
def set_accent(
    accent: str = Form(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    if accent in {accent_id for accent_id, _ in AVAILABLE_ACCENTS}:
        user.accent_color = accent
        db.commit()
    return RedirectResponse("/account", status_code=303)


@router.post("/navigation")
async def set_navigation(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Zichtbaarheid per module in het navigatiemenu. De module-sleutels die NIET zijn
    aangevinkt worden verborgen; minstens één module moet zichtbaar blijven."""
    form = await request.form()
    visible = {k for k in form.getlist("visible") if k in NAV_MODULE_KEYS}
    if visible:
        user.hidden_modules = ",".join(key for key, _ in NAV_MODULES if key not in visible)
        db.commit()
    return RedirectResponse(form.get("redirect_to") or "/account", status_code=303)


@router.post("/appearance")
def set_appearance(
    font_family: str = Form(...),
    font_size: int = Form(...),
    density: str = Form(...),
    line_spacing: str = Form("minimal"),
    background: str = Form("none"),
    background_opacity: int = Form(30),
    cursor_style: str = Form("default"),
    redirect_to: str = Form("/account"),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    if font_family in AVAILABLE_FONT_IDS:
        user.font_family = font_family
    if font_size in AVAILABLE_FONT_SIZES:
        user.font_size = font_size
    if density in {density_id for density_id, _ in AVAILABLE_DENSITIES}:
        user.density = density
    if line_spacing in {spacing_id for spacing_id, _ in AVAILABLE_LINE_SPACINGS}:
        user.line_spacing = line_spacing
    if background in AVAILABLE_BACKGROUND_IDS or (background == "custom" and backgrounds.find(user.id)):
        user.background = background
    if MIN_BACKGROUND_OPACITY <= background_opacity <= MAX_BACKGROUND_OPACITY:
        user.background_opacity = background_opacity
    if cursor_style in ("default", "block"):
        user.cursor_style = cursor_style
    db.commit()
    return RedirectResponse(redirect_to, status_code=303)


@router.post("/background/upload")
def upload_background(
    image: UploadFile = File(...),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    try:
        backgrounds.save(user.id, image.file.read(backgrounds.MAX_BYTES + 1))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    user.background = "custom"
    db.commit()
    return RedirectResponse("/account#eigen-achtergrond", status_code=303)


@router.get("/background/image")
def background_image(user: User = Depends(require_user)):
    path = backgrounds.find(user.id)
    if path is None:
        raise HTTPException(status_code=404, detail="Geen eigen achtergrond")
    return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})


@router.post("/background/remove")
def remove_background(user: User = Depends(require_user), db: Session = Depends(get_db)):
    backgrounds.delete(user.id)
    if user.background == "custom":
        user.background = "none"
        db.commit()
    return RedirectResponse("/account#eigen-achtergrond", status_code=303)
