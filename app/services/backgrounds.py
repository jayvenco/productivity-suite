"""Eigen achtergrondafbeelding: één bestand per gebruiker in het data-volume."""

from __future__ import annotations

from pathlib import Path

from app.config import DATA_DIR

BACKGROUND_DIR = DATA_DIR / "backgrounds"
MAX_BYTES = 10 * 1024 * 1024


def _extension(data: bytes) -> str | None:
    """Type op basis van de inhoud, niet de bestandsnaam. SVG kan script bevatten en
    staat er bewust niet bij."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def find(user_id: int) -> Path | None:
    return next(iter(sorted(BACKGROUND_DIR.glob(f"user-{user_id}.*"))), None)


def delete(user_id: int) -> None:
    for path in BACKGROUND_DIR.glob(f"user-{user_id}.*"):
        path.unlink(missing_ok=True)


def save(user_id: int, data: bytes) -> None:
    if len(data) > MAX_BYTES:
        raise ValueError("De afbeelding is groter dan 10 MB.")
    extension = _extension(data)
    if extension is None:
        raise ValueError("Kies een JPG-, PNG-, WebP- of GIF-afbeelding.")
    BACKGROUND_DIR.mkdir(parents=True, exist_ok=True)
    delete(user_id)
    (BACKGROUND_DIR / f"user-{user_id}.{extension}").write_bytes(data)


def url(user_id: int) -> str | None:
    path = find(user_id)
    # De wijzigingstijd in de URL: een nieuwe afbeelding wordt meteen getoond.
    return f"/settings/background/image?v={path.stat().st_mtime_ns}" if path else None
