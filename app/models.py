"""Modelli ORM del catalogo, degli account e delle attività utente."""

from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import db


def _adesso_utc() -> datetime:
    """Restituisce data e ora correnti in UTC (sostituisce datetime.utcnow, deprecato)."""
    return datetime.now(timezone.utc)


# Tabelle ponte many-to-many senza attributi aggiuntivi.
episodi_salvati = Table(
    "episodi_salvati",
    db.metadata,
    Column("utente_id", ForeignKey("utenti.id", ondelete="CASCADE"), primary_key=True),
    Column("episodio_id", ForeignKey("episodi.id", ondelete="CASCADE"), primary_key=True),
)

episodi_tematiche = Table(
    "episodio_temi",
    db.metadata,
    Column("episodio_id", ForeignKey("episodi.id", ondelete="CASCADE"), primary_key=True),
    Column("tema_id", ForeignKey("temi.id", ondelete="CASCADE"), primary_key=True),
)


class Utente(db.Model):
    """Account registrato: separa il ruolo applicativo dallo stato di verifica."""

    __tablename__ = "utenti"
    __table_args__ = (
        CheckConstraint("ruolo IN ('utente', 'admin')", name="ck_utenti_ruolo"),
        CheckConstraint(
            "stato_verifica IN ('civile', 'in_attesa', 'verificato')",
            name="ck_utenti_stato_verifica",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    creato_il: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_adesso_utc, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Ruolo e verifica sono distinti: un admin può usare anche il profilo personale
    # e in futuro è facile aggiungere ruoli intermedi (es. redattore) senza toccare le verifiche.
    ruolo: Mapped[str] = mapped_column(String(20), default="utente", nullable=False)
    stato_verifica: Mapped[str] = mapped_column(String(20), default="civile", nullable=False)
    richiesta_verifica: Mapped[str | None] = mapped_column(Text, nullable=True)
    richiesta_verifica_il: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    episodi_salvati: Mapped[list["Episodio"]] = relationship(
        secondary=episodi_salvati,
        back_populates="utenti_che_salvano",
    )
    progressi: Mapped[list["ProgressoEpisodio"]] = relationship(
        back_populates="utente",
        cascade="all, delete-orphan",
    )

    @property
    def is_admin(self) -> bool:
        return self.ruolo == "admin"

    @property
    def is_verificato(self) -> bool:
        return self.stato_verifica == "verificato" or self.is_admin


class Tema(db.Model):
    """Tema editoriale usato per classificare e filtrare gli episodi."""

    __tablename__ = "temi"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    episodi: Mapped[list["Episodio"]] = relationship(
        secondary=episodi_tematiche,
        back_populates="temi",
    )


class Episodio(db.Model):
    """Contenuto principale del catalogo podcast (audio o video + audio estratto)."""

    __tablename__ = "episodi"

    id: Mapped[int] = mapped_column(primary_key=True)
    titolo: Mapped[str] = mapped_column(String(160), nullable=False)
    descrizione: Mapped[str] = mapped_column(Text, nullable=False)
    data_pubblicazione: Mapped[date] = mapped_column(Date, nullable=False)
    durata_minuti: Mapped[int | None] = mapped_column(Integer, nullable=True)
    forza_armata: Mapped[str | None] = mapped_column(String(80), nullable=True)
    in_evidenza: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    visualizzazioni: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    copertina_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Ogni episodio podcast ha obbligatoriamente una traccia audio (MP3 o estratta dal video).
    audio_url: Mapped[str] = mapped_column(String(300), nullable=False)
    riservato: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    temi: Mapped[list[Tema]] = relationship(
        secondary=episodi_tematiche,
        back_populates="episodi",
    )
    utenti_che_salvano: Mapped[list[Utente]] = relationship(
        secondary=episodi_salvati,
        back_populates="episodi_salvati",
    )
    tracce_video: Mapped[list["TracciaVideo"]] = relationship(
        back_populates="episodio",
        cascade="all, delete-orphan",
        order_by="TracciaVideo.id",
    )
    progressi: Mapped[list["ProgressoEpisodio"]] = relationship(
        back_populates="episodio",
        cascade="all, delete-orphan",
    )


class TracciaVideo(db.Model):
    """Traccia video opzionale di un episodio: (0,N) lato Episodio, (1,1) lato TracciaVideo."""

    __tablename__ = "tracce_video"

    id: Mapped[int] = mapped_column(primary_key=True)
    episodio_id: Mapped[int] = mapped_column(
        ForeignKey("episodi.id", ondelete="CASCADE"),
        nullable=False,
    )
    risoluzione: Mapped[str] = mapped_column(String(20), nullable=False)
    video_url: Mapped[str] = mapped_column(String(300), nullable=False)
    episodio: Mapped[Episodio] = relationship(back_populates="tracce_video")


class ProgressoEpisodio(db.Model):
    """Associazione N:M con attributi tra Utente ed Episodio (chiave primaria composta)."""

    __tablename__ = "progressi_episodio"

    utente_id: Mapped[int] = mapped_column(ForeignKey("utenti.id", ondelete="CASCADE"), primary_key=True)
    episodio_id: Mapped[int] = mapped_column(ForeignKey("episodi.id", ondelete="CASCADE"), primary_key=True)
    posizione_secondi: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    completato: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    aggiornato_il: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_adesso_utc,
        onupdate=_adesso_utc,
        nullable=False,
    )
    utente: Mapped[Utente] = relationship(back_populates="progressi")
    episodio: Mapped[Episodio] = relationship(back_populates="progressi")


@event.listens_for(Engine, "connect")
def _attiva_foreign_keys_sqlite(dbapi_connection, _connection_record) -> None:
    """Abilita PRAGMA foreign_keys=ON su SQLite così ON DELETE CASCADE funziona davvero."""
    if "sqlite" in type(dbapi_connection).__module__:
        cursore = dbapi_connection.cursor()
        cursore.execute("PRAGMA foreign_keys=ON")
        cursore.close()


def inizializza_database() -> None:
    """Crea le tabelle mancanti usando i modelli definiti in questo modulo."""
    db.create_all()
