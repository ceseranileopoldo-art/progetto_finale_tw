"""Configurazione centralizzata dell'applicazione letta dall'ambiente."""

import os
import secrets
from pathlib import Path


def _secret_key(cartella_instance: Path) -> str:
    """Legge SECRET_KEY dall'ambiente o la persiste in instance/.secret_key per uso locale."""
    if chiave := os.environ.get("SECRET_KEY"):
        return chiave

    file_chiave = cartella_instance / ".secret_key"
    chiave = file_chiave.read_text(encoding="utf-8").strip() if file_chiave.is_file() else ""
    if not chiave:
        chiave = secrets.token_hex(32)
        file_chiave.write_text(chiave, encoding="utf-8")
    return chiave


def configura_app(app, config_override=None) -> None:
    """Applica la configurazione predefinita all'istanza Flask con eventuali override."""
    cartella_instance = Path(app.instance_path)
    cartella_instance.mkdir(parents=True, exist_ok=True)

    app.config.from_mapping(
        SECRET_KEY=_secret_key(cartella_instance),
        SQLALCHEMY_DATABASE_URI=os.environ.get(
            "DATABASE_URL",
            f"sqlite:///{cartella_instance / 'difesacast.db'}",
        ),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE") == "1",
        DIFESACAST_MEDIA_FOLDER=str(Path(app.root_path) / "media"),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024 * 1024,
        CSRF_ENABLED=True,
        RATE_LIMIT_ENABLED=True,
        EPISODI_PER_PAGINA=8,
    )

    if config_override:
        app.config.from_mapping(config_override)
