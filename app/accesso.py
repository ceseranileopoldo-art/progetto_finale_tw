"""Autenticazione, cache utente per richiesta e controlli di accesso condivisi."""

from functools import wraps
from typing import Any, Callable

from flask import abort, g, jsonify, redirect, request, session, url_for
from sqlalchemy import select

from . import db
from .models import Episodio, ProgressoEpisodio, Utente


def utente_corrente() -> Utente | None:
    """Restituisce l'account della sessione corrente, memorizzandolo in flask.g per la richiesta."""
    if "_utente_caricato" not in g:
        id_utente = session.get("utente_id")
        g._utente_corrente = db.session.get(Utente, id_utente) if id_utente else None
        g._utente_caricato = True
    return g._utente_corrente


def invalida_cache_utente() -> None:
    """Azzera la cache per-richiesta dopo login o logout."""
    g.pop("_utente_caricato", None)
    g.pop("_utente_corrente", None)


def id_episodi_salvati(utente: Utente | None) -> set[int]:
    """Prepara gli ID usati dai pulsanti di salvataggio nelle pagine."""
    if utente is None:
        return set()
    return {episodio.id for episodio in utente.episodi_salvati}


def login_richiesto(funzione: Callable) -> Callable:
    """Protegge una pagina HTML e reindirizza gli ospiti al login."""
    @wraps(funzione)
    def funzione_protetta(*args: Any, **kwargs: Any) -> Any:
        if utente_corrente() is None:
            return redirect(url_for("account.login", next=request.path))
        return funzione(*args, **kwargs)
    return funzione_protetta


def login_api_richiesto(funzione: Callable) -> Callable:
    """Protegge un endpoint JSON restituendo 401 invece di un redirect HTML."""
    @wraps(funzione)
    def funzione_protetta(*args: Any, **kwargs: Any) -> Any:
        if utente_corrente() is None:
            return jsonify(
                ok=False,
                errore="Sessione scaduta o accesso non effettuato. Effettua il login per continuare.",
            ), 401
        return funzione(*args, **kwargs)
    return funzione_protetta


def amministratore_richiesto(funzione: Callable) -> Callable:
    """Consente l'accesso alla rotta solo agli account con ruolo admin."""
    @wraps(funzione)
    def funzione_protetta(*args: Any, **kwargs: Any) -> Any:
        utente = utente_corrente()
        if utente is None or not utente.is_admin:
            abort(403)
        return funzione(*args, **kwargs)
    return funzione_protetta


def puo_vedere_contenuti_riservati(utente: Utente | None) -> bool:
    """Centralizza la regola d'accesso per utenti verificati e amministratori."""
    return bool(utente and utente.is_verificato)


def query_episodi_accessibili(utente: Utente | None):
    """Costruisce la query del catalogo rispettando i permessi dell'account."""
    query_episodi = select(Episodio)
    if not puo_vedere_contenuti_riservati(utente):
        query_episodi = query_episodi.where(Episodio.riservato.is_(False))
    return query_episodi


def episodio_accessibile(episodio: Episodio, utente: Utente | None) -> bool:
    """Verifica che il livello dell'account permetta di aprire l'episodio."""
    return not episodio.riservato or puo_vedere_contenuti_riservati(utente)


def recupera_o_crea_progresso(utente: Utente, episodio: Episodio) -> ProgressoEpisodio:
    """Restituisce il progresso esistente (chiave composta) o crea la prima voce di cronologia."""
    progresso = db.session.get(ProgressoEpisodio, (utente.id, episodio.id))
    if progresso is None:
        progresso = ProgressoEpisodio(utente_id=utente.id, episodio_id=episodio.id)
        db.session.add(progresso)
    return progresso


def alterna_salvataggio(episodio: Episodio, utente: Utente) -> bool:
    """Aggiunge o rimuove un episodio dai salvati; restituisce il nuovo stato."""
    if episodio in utente.episodi_salvati:
        utente.episodi_salvati.remove(episodio)
        return False
    utente.episodi_salvati.append(episodio)
    return True
