"""Factory Flask, inizializzazione dei componenti e filtri Jinja condivisi."""

from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Classe base SQLAlchemy 2 usata da tutti i modelli dell'applicazione."""


db = SQLAlchemy(model_class=Base)

MESI = " gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split(" ")


def data_italiana(valore):
    """Trasforma una data in formato italiano (es. 05 dicembre 2026)."""
    return f"{valore.day:02d} {MESI[valore.month]} {valore.year}" if valore else ""


def create_app(config_override=None):
    """Crea, configura e restituisce l'applicazione Flask pronta all'uso."""
    app = Flask(__name__, instance_relative_config=True)

    from .config import configura_app

    configura_app(app, config_override=config_override)
    db.init_app(app)

    from .cli import registra_comandi_cli
    from .errori import registra_gestori_errori
    from .sicurezza import registra_protezione_csrf

    registra_protezione_csrf(app)
    registra_gestori_errori(app)
    registra_comandi_cli(app)
    app.jinja_env.filters["data_italiana"] = data_italiana

    from .account import account
    from .amministrazione import amministrazione
    from .catalogo import catalogo
    from .models import inizializza_database

    app.register_blueprint(catalogo)
    app.register_blueprint(account)
    app.register_blueprint(amministrazione)

    with app.app_context():
        inizializza_database()

    return app
