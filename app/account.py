"""Registrazione, autenticazione e area personale dell'utente."""

from datetime import datetime, timezone

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload
from werkzeug.security import check_password_hash, generate_password_hash

from . import db
from .accesso import (
    invalida_cache_utente,
    login_richiesto,
    puo_vedere_contenuti_riservati,
    utente_corrente,
)
from .models import Episodio, ProgressoEpisodio, Utente
from .sicurezza import destinazione_interna, email_valida, limitatore_auth

account = Blueprint("account", __name__)


def _chiave_limite(azione: str) -> str:
    ip = request.remote_addr or "locale"
    return f"{azione}:{ip}"


@account.route("/registrati", methods=["GET", "POST"])
def registrati():
    """Crea un account utente e, se richiesto, registra la richiesta di verifica."""
    if utente_corrente():
        return redirect(url_for("account.profilo"))
    if request.method == "GET":
        return render_template("registrati.html", utente=None)

    chiave_rate = _chiave_limite("registrati")
    if limitatore_auth.superato(chiave_rate):
        abort(429)

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    conferma_password = request.form.get("conferma_password", "")
    chiede_verifica = request.form.get("richiedi_verifica") == "on"
    motivazione = request.form.get("nota_verifica", "").strip()

    errore = None
    if not 3 <= len(username) <= 80:
        errore = "Lo username deve contenere da 3 a 80 caratteri."
    elif not email_valida(email):
        errore = "Inserisci un indirizzo email valido."
    elif len(password) < 8:
        errore = "La password deve contenere almeno 8 caratteri."
    elif password != conferma_password:
        errore = "Le password non coincidono."
    elif chiede_verifica and len(motivazione) < 10:
        errore = "Per richiedere la verifica, descrivi il motivo in almeno 10 caratteri."

    if errore:
        limitatore_auth.registra_tentativo(chiave_rate)
        flash(errore, "error")
        return render_template("registrati.html", utente=None), 400

    account_esistente = db.session.scalar(
        select(Utente.id).where(or_(Utente.username == username, Utente.email == email))
    )
    if account_esistente is not None:
        limitatore_auth.registra_tentativo(chiave_rate)
        flash("Username o email già registrati.", "error")
        return render_template("registrati.html", utente=None), 409

    adesso = datetime.now(timezone.utc)
    nuovo_utente = Utente(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        ruolo="utente",
        stato_verifica="in_attesa" if chiede_verifica else "civile",
        richiesta_verifica=motivazione[:1000] if chiede_verifica else None,
        richiesta_verifica_il=adesso if chiede_verifica else None,
    )
    db.session.add(nuovo_utente)
    db.session.commit()

    session.clear()
    session["utente_id"] = nuovo_utente.id
    invalida_cache_utente()
    limitatore_auth.azzera(chiave_rate)

    flash(
        "Account creato. La richiesta di verifica è in attesa di approvazione."
        if chiede_verifica else "Account creato. Benvenuto su Difesa.cast!",
        "success",
    )
    return redirect(url_for("account.profilo"))


@account.route("/login", methods=["GET", "POST"])
def login():
    """Autentica un account e reindirizza alla pagina richiesta o alla dashboard."""
    utente = utente_corrente()
    if utente:
        destinazione = "amministrazione.area_admin" if utente.is_admin else "account.profilo"
        return redirect(url_for(destinazione))

    if request.method == "GET":
        return render_template("login.html", utente=None, next_url=request.args.get("next", ""))

    chiave_rate = _chiave_limite("login")
    if limitatore_auth.superato(chiave_rate):
        abort(429)

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    utente = db.session.scalar(select(Utente).where(Utente.email == email))

    password_errata = (
        utente is None
        or not utente.password_hash
        or not check_password_hash(utente.password_hash, password)
    )
    if password_errata:
        limitatore_auth.registra_tentativo(chiave_rate)
        flash("Email o password non corretti.", "error")
        return render_template(
            "login.html", utente=None, next_url=request.form.get("next", "")
        ), 401

    # Rigenera la sessione dopo il login (previene session fixation).
    session.clear()
    session["utente_id"] = utente.id
    invalida_cache_utente()
    limitatore_auth.azzera(chiave_rate)

    flash(f"Bentornato, {utente.username}.", "success")
    destinazione = destinazione_interna(request.form.get("next", ""))
    if destinazione:
        return redirect(destinazione)
    if utente.is_admin:
        return redirect(url_for("amministrazione.area_admin"))
    return redirect(url_for("account.profilo"))


@account.post("/logout")
def logout():
    """Chiude la sessione corrente."""
    session.clear()
    invalida_cache_utente()
    flash("Hai effettuato la disconnessione.", "success")
    return redirect(url_for("catalogo.index"))


@account.get("/profilo")
@login_richiesto
def profilo():
    """Mostra progressi, salvati e cronologia di qualsiasi utente autenticato (anche admin)."""
    utente = utente_corrente()
    query_progressi = (
        select(ProgressoEpisodio)
        .options(selectinload(ProgressoEpisodio.episodio))
        .join(ProgressoEpisodio.episodio)
        .where(ProgressoEpisodio.utente_id == utente.id)
    )
    if not puo_vedere_contenuti_riservati(utente):
        query_progressi = query_progressi.where(Episodio.riservato.is_(False))

    progressi = db.session.scalars(
        query_progressi.order_by(ProgressoEpisodio.aggiornato_il.desc())
    ).all()
    da_riprendere = [
        progresso for progresso in progressi
        if not progresso.completato and progresso.posizione_secondi > 1
    ]
    salvati = list(utente.episodi_salvati)
    if not puo_vedere_contenuti_riservati(utente):
        salvati = [episodio for episodio in salvati if not episodio.riservato]

    return render_template(
        "profilo.html",
        utente=utente,
        progressi=progressi,
        continua=da_riprendere,
        salvati=salvati,
    )


@account.post("/profilo/richiedi-verifica")
@login_richiesto
def richiedi_verifica():
    """Invia una richiesta di verifica alla coda amministrativa."""
    utente = utente_corrente()
    if utente.is_admin or utente.stato_verifica != "civile":
        flash("La verifica è già stata richiesta o concessa.", "error")
    else:
        motivazione = request.form.get("nota_verifica", "").strip()
        if len(motivazione) < 10:
            flash("Descrivi brevemente il motivo della richiesta (almeno 10 caratteri).", "error")
        else:
            utente.richiesta_verifica = motivazione[:1000]
            utente.richiesta_verifica_il = datetime.now(timezone.utc)
            utente.stato_verifica = "in_attesa"
            db.session.commit()
            flash("Richiesta inviata. L'accesso sarà attivato dopo l'approvazione.", "success")
    return redirect(url_for("account.profilo"))
