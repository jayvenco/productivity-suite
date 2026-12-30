from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    theme: Mapped[str] = mapped_column(String(50), default="dracula")
    font_family: Mapped[str] = mapped_column(String(50), default="system")
    font_size: Mapped[int] = mapped_column(Integer, default=14)
    density: Mapped[str] = mapped_column(String(20), default="comfortable")
    accent_color: Mapped[str] = mapped_column(String(20), default="theme")
    line_spacing: Mapped[str] = mapped_column(String(20), default="minimal")
    cursor_style: Mapped[str] = mapped_column(String(10), default="default")
    background: Mapped[str] = mapped_column(String(30), default="none")
    background_opacity: Mapped[int] = mapped_column(Integer, default=30)
    # True zolang het wachtwoord nog het seed-standaardwachtwoord is -- stuurt de
    # waarschuwingsbanner die aanzet tot wachtwoord wijzigen via /account.
    using_default_password: Mapped[bool] = mapped_column(Boolean, default=True)
    # SHA-256-hash van het API-token (nooit het token zelf) -- zelfde patroon als
    # password_hash. None zolang er geen token gegenereerd is.
    api_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # In tegenstelling tot api_token_hash bewust WEL leesbaar opgeslagen (niet gehasht):
    # de app moet 'm zelf meesturen bij calls naar de OpenAI API voor de
    # voice-commando-interpretatie, dus een hash (die je niet kunt terugdraaien) volstaat
    # hier niet. Blijft binnen de eigen SQLite-database, wordt nooit naar de client gestuurd.
    openai_api_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Overschrijft de WHISPER_SERVICE_URL/WHISPER_MODEL env vars (app/config.py) als ze
    # hier gezet zijn -- zo hoef je niet per se de container-omgeving aan te passen, maar
    # kan het ook gewoon via de Settings-pagina. None = val terug op de env var/default.
    whisper_service_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    whisper_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Gmail voor herinneringsmails. Zoals de OpenAI-sleutel leesbaar opgeslagen (nodig om te
    # versturen) en nooit teruggestuurd naar de browser.
    smtp_user: Mapped[str | None] = mapped_column(String(255), nullable=True)
    smtp_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reminder_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Komma-gescheiden module-sleutels die uit het navigatiemenu verborgen zijn
    # (zie app/services/navigation.py).
    hidden_modules: Mapped[str] = mapped_column(String(200), default="stats")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def custom_background_url(self) -> str | None:
        from app.services.backgrounds import url

        return url(self.id)

    def module_visible(self, key: str) -> bool:
        from app.services.navigation import parse_hidden

        return key not in parse_hidden(self.hidden_modules)
