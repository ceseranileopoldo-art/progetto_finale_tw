"""Pagine pubbliche del catalogo, player, file media protetti e API JSON."""

import math
from datetime import date, timedelta
from typing import Any

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import or_, select, update
from sqlalchemy.orm import selectinload

from . import db
from .accesso import (
    alterna_salvataggio,
    episodio_accessibile,
    id_episodi_salvati,
    login_api_richiesto,
    query_episodi_accessibili,
    recupera_o_crea_progresso,
    utente_corrente,
)
from .media import invia_media_locale
from .models import Episodio, Tema, TracciaVideo

catalogo = Blueprint("catalogo", __name__)


def serializza_episodio(episodio: Episodio, episodi_salvati: set[int]) -> dict[str, Any]:
    """Serializza un episodio per le API JSON usando solo gli indirizzi protetti dell'app."""
    tracce_video = [
        {
            "risoluzione": traccia.risoluzione,
            "video_url": url_for(
                "catalogo.media_video",
                episodio_id=episodio.id,
                track_id=traccia.id,
            ),
        }
        for traccia in episodio.tracce_video
    ]

    copertina_url = (
        url_for("catalogo.media_copertina", episodio_id=episodio.id)
        if episodio.copertina_url
        else None
    )

    return {
        "id": episodio.id,
        "titolo": episodio.titolo,
        "descrizione": episodio.descrizione,
        "data_pubblicazione": (
            episodio.data_pubblicazione.isoformat()
            if episodio.data_pubblicazione
            else None
        ),
        "durata_minuti": episodio.durata_minuti,
        "forza_armata": episodio.forza_armata,
        "in_evidenza": episodio.in_evidenza,
        "visualizzazioni": episodio.visualizzazioni,
        "riservato": episodio.riservato,
        "copertina_url": copertina_url,
        "audio_url": url_for("catalogo.media_audio", episodio_id=episodio.id),
        "temi": [{"nome": tema.nome, "slug": tema.slug} for tema in episodio.temi],
        "tracce_video": tracce_video,
        "salvato": episodio.id in episodi_salvati,
    }


def _incrementa_visualizzazioni(episodio: Episodio) -> None:
    """Incrementa le visualizzazioni direttamente in SQL in modo atomico ad ogni apertura."""
    # SQLAlchemy 2 sincronizza automaticamente l'attributo in memoria dopo l'UPDATE atomico.
    db.session.execute(
        update(Episodio)
        .where(Episodio.id == episodio.id)
        .values(visualizzazioni=Episodio.visualizzazioni + 1)
    )


@catalogo.get("/")
def index() -> str:
    """Mostra home e sezioni del catalogo filtrate secondo i permessi dell'utente."""
    utente = utente_corrente()
    query_episodi = query_episodi_accessibili(utente).options(
        selectinload(Episodio.temi),
        selectinload(Episodio.tracce_video),
    )
    episodi = db.session.scalars(
        query_episodi.order_by(Episodio.id.desc())
    ).all()

    data_limite = date.today() - timedelta(days=14)
    in_evidenza = [
        episodio for episodio in episodi
        if episodio.in_evidenza or episodio.data_pubblicazione >= data_limite
    ]
    popolari = sorted(episodi, key=lambda ep: ep.visualizzazioni, reverse=True)
    per_pagina = int(current_app.config.get("EPISODI_PER_PAGINA", 8))
    da_esplorare = episodi[:per_pagina]
    temi = db.session.scalars(select(Tema).order_by(Tema.nome)).all()
    forze_armate = sorted({ep.forza_armata for ep in episodi if ep.forza_armata})

    return render_template(
        "index.html",
        in_evidenza=in_evidenza,
        popolari=popolari,
        esplora=da_esplorare,
        totale_episodi=len(episodi),
        ha_altri_episodi=len(episodi) > per_pagina,
        per_pagina=per_pagina,
        temi=temi,
        forze_armate=forze_armate,
        salvati_ids=id_episodi_salvati(utente),
        utente=utente,
    )


@catalogo.get("/episodio/<int:episodio_id>")
def dettaglio_episodio(episodio_id: int):
    """Mostra il player di dettaglio, aggiorna le visualizzazioni e prepara la ripresa."""
    episodio = db.session.scalar(
        select(Episodio)
        .options(
            selectinload(Episodio.temi),
            selectinload(Episodio.tracce_video),
        )
        .where(Episodio.id == episodio_id)
    )
    if episodio is None:
        abort(404)

    utente = utente_corrente()
    if not episodio_accessibile(episodio, utente):
        if utente is None:
            flash("Accedi con un account verificato per vedere questo contenuto.", "error")
            return redirect(url_for("account.login", next=request.path))
        flash("Questo contenuto è disponibile solo per account verificati.", "error")
        return redirect(url_for("account.profilo"))

    _incrementa_visualizzazioni(episodio)
    progresso = recupera_o_crea_progresso(utente, episodio) if utente else None
    db.session.commit()

    return render_template(
        "episodio.html",
        episodio=episodio,
        salvato=episodio.id in id_episodi_salvati(utente),
        utente=utente,
        progresso=progresso,
    )


@catalogo.get("/media/video/<int:episodio_id>/<int:track_id>")
def media_video(episodio_id: int, track_id: int):
    """Serve un video locale solo se l'utente corrente può accedere all'episodio."""
    episodio = db.session.get(Episodio, episodio_id)
    traccia = db.session.get(TracciaVideo, track_id)
    if episodio is None or traccia is None or traccia.episodio_id != episodio.id:
        abort(404)
    if not episodio_accessibile(episodio, utente_corrente()):
        abort(403)
    if not traccia.video_url.startswith("local:"):
        abort(404)
    return invia_media_locale(traccia.video_url)


@catalogo.get("/media/audio/<int:episodio_id>")
def media_audio(episodio_id: int):
    """Serve la traccia audio obbligatoria dell'episodio, verificando i permessi."""
    episodio = db.session.get(Episodio, episodio_id)
    if episodio is None:
        abort(404)
    if not episodio_accessibile(episodio, utente_corrente()):
        abort(403)
    if not episodio.audio_url.startswith("local:"):
        abort(404)
    return invia_media_locale(episodio.audio_url)


@catalogo.get("/media/copertina/<int:episodio_id>")
def media_copertina(episodio_id: int):
    """Serve la copertina locale solo a chi può accedere all'episodio."""
    episodio = db.session.get(Episodio, episodio_id)
    if episodio is None or not episodio.copertina_url:
        abort(404)
    if not episodio_accessibile(episodio, utente_corrente()):
        abort(403)
    if not episodio.copertina_url.startswith("local:"):
        abort(404)
    return invia_media_locale(episodio.copertina_url)


def _filtra_episodi(query, args):
    tema = args.get("tema", "").strip()
    forza_armata = args.get("forza_armata", "").strip()
    ricerca = args.get("q", "").strip()

    if tema:
        query = query.where(Episodio.temi.any(Tema.slug == tema))
    if forza_armata:
        query = query.where(Episodio.forza_armata == forza_armata)
    if ricerca:
        pattern = f"%{ricerca}%"
        query = query.where(
            or_(
                Episodio.titolo.ilike(pattern),
                Episodio.descrizione.ilike(pattern),
            )
        )
    return query


@catalogo.get("/api/episodi")
def api_episodi():
    """Restituisce in JSON gli episodi accessibili, filtrati e (opzionalmente) paginati."""
    utente = utente_corrente()
    query = query_episodi_accessibili(utente).options(
        selectinload(Episodio.temi),
        selectinload(Episodio.tracce_video),
    )
    query = _filtra_episodi(query, request.args).order_by(Episodio.id.desc())
    episodi = list(db.session.scalars(query).all())
    totale = len(episodi)

    # Supporto opzionale alla paginazione (es. ?pagina=1&per_pagina=8 dal bottone "Mostra altri").
    pagina_testo = request.args.get("pagina")
    ha_altri = False
    pagina_corrente = 1
    if pagina_testo is not None:
        try:
            pagina_corrente = max(1, int(pagina_testo))
            per_pagina = max(1, min(50, int(request.args.get("per_pagina", current_app.config.get("EPISODI_PER_PAGINA", 8)))))
        except ValueError:
            abort(400, description="Parametri di paginazione non validi.")
        inizio = (pagina_corrente - 1) * per_pagina
        fine = inizio + per_pagina
        ha_altri = fine < totale
        episodi = episodi[inizio:fine]

    salvati = id_episodi_salvati(utente)
    risultato = [serializza_episodio(ep, salvati) for ep in episodi]
    return jsonify(
        episodi=risultato,
        totale=totale,
        pagina=pagina_corrente,
        ha_altri=ha_altri,
    )


@catalogo.post("/api/episodi/<int:episodio_id>/salva")
@login_api_richiesto
def alterna_episodio_salvato(episodio_id: int):
    """Aggiunge o rimuove un episodio dalla raccolta personale dell'utente."""
    episodio = db.session.get(Episodio, episodio_id)
    utente = utente_corrente()
    if episodio is None:
        abort(404)
    if not episodio_accessibile(episodio, utente):
        abort(403)

    salvato = alterna_salvataggio(episodio, utente)
    db.session.commit()
    return jsonify(
        ok=True,
        episodio_id=episodio.id,
        salvato=salvato,
        totale_salvati=sum(
            1 for ep in utente.episodi_salvati if episodio_accessibile(ep, utente)
        ),
    )


@catalogo.post("/api/episodi/<int:episodio_id>/progresso")
@login_api_richiesto
def aggiorna_progresso(episodio_id: int):
    """Memorizza posizione di ascolto e stato di completamento del player."""
    episodio = db.session.get(Episodio, episodio_id)
    utente = utente_corrente()
    if episodio is None:
        abort(404)
    if not episodio_accessibile(episodio, utente):
        abort(403)

    dati = request.get_json(silent=True) or {}
    try:
        posizione = float(dati.get("posizione_secondi", 0))
    except (TypeError, ValueError):
        abort(400, description="Posizione di riproduzione non valida.")
    if not math.isfinite(posizione):
        abort(400, description="Posizione di riproduzione non valida.")

    progresso = recupera_o_crea_progresso(utente, episodio)
    progresso.posizione_secondi = max(0.0, posizione)
    progresso.completato = bool(dati.get("completato", False))
    db.session.commit()
    return jsonify(ok=True, posizione_secondi=progresso.posizione_secondi)
