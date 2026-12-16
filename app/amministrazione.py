"""Area amministrativa: verifiche account, gestione temi e catalogo episodi."""

import subprocess
from datetime import date
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.functions import count

from . import db
from .accesso import amministratore_richiesto, utente_corrente
from .media import (
    ESTENSIONI_AUDIO,
    ESTENSIONI_VIDEO,
    elimina_file_temporanei,
    elimina_media_se_non_usato,
    percorsi_media_episodio,
    prepara_media_caricato,
    salva_copertina_caricata,
)
from .models import Episodio, Tema, TracciaVideo, Utente
from .sicurezza import genera_slug

FORZE_ARMATE = ("Aeronautica", "Esercito", "Interforze", "Marina", "Altro")
amministrazione = Blueprint("amministrazione", __name__)


def _valida_form_episodio(*, media_obbligatorio: bool):
    """Valida i campi del form episodio e restituisce (dati_validi, errore)."""
    titolo = request.form.get("titolo", "").strip()
    descrizione = request.form.get("descrizione", "").strip()
    forza_armata = request.form.get("forza_armata", "").strip()
    rimuovi_copertina = request.form.get("rimuovi_copertina") == "on"

    file_media = request.files.get("file_media")
    ha_media = bool(file_media and file_media.filename)
    estensione_media = Path(file_media.filename or "").suffix.lower() if ha_media else ""

    file_copertina = request.files.get("file_copertina")
    ha_copertina = bool(file_copertina and file_copertina.filename)

    try:
        data_pubblicazione = date.fromisoformat(request.form.get("data_pubblicazione", ""))
    except (TypeError, ValueError):
        data_pubblicazione = None

    try:
        id_temi = {int(x) for x in request.form.getlist("tema_ids")}
        temi_trovati = db.session.scalars(select(Tema).where(Tema.id.in_(id_temi))).all() if id_temi else []
        temi_validi = len(temi_trovati) == len(id_temi)
    except ValueError:
        id_temi, temi_trovati, temi_validi = set(), [], False

    errore = None
    if not titolo or not descrizione:
        errore = "Titolo e descrizione sono obbligatori."
    elif len(titolo) > 160 or len(forza_armata) > 80:
        errore = "Titolo o categoria troppo lunga."
    elif data_pubblicazione is None:
        errore = "Inserisci una data di pubblicazione valida."
    elif forza_armata not in FORZE_ARMATE:
        errore = "Scegli una categoria valida tra quelle disponibili."
    elif media_obbligatorio and not ha_media:
        errore = "Seleziona un file MP3, MP4 o WebM."
    elif ha_media and estensione_media not in ESTENSIONI_VIDEO | ESTENSIONI_AUDIO:
        errore = "Puoi caricare un file MP3, MP4 o WebM."
    elif ha_copertina and rimuovi_copertina:
        errore = "Carica una nuova copertina oppure scegli di rimuovere quella attuale."
    elif not temi_validi:
        errore = "Uno dei temi selezionati non esiste."

    if errore:
        return None, errore

    dati = {
        "titolo": titolo,
        "descrizione": descrizione,
        "data_pubblicazione": data_pubblicazione,
        "forza_armata": forza_armata,
        "temi": temi_trovati,
        "riservato": request.form.get("riservato") == "on",
        "in_evidenza": request.form.get("in_evidenza") == "on",
        "rimuovi_copertina": rimuovi_copertina,
        "file_media": file_media if ha_media else None,
        "estensione_media": estensione_media,
        "file_copertina": file_copertina if ha_copertina else None,
    }
    return dati, None


def _salva_allegati(dati: dict):
    """Salva copertina e media su disco; in caso di errore elimina i file parziali."""
    cartella = Path(current_app.config["DIFESACAST_MEDIA_FOLDER"]) / "uploads"
    file_salvati: list[Path] = []
    try:
        url_copertina, file_copertina = salva_copertina_caricata(dati["file_copertina"], cartella)
        if file_copertina:
            file_salvati.append(file_copertina)

        media = None
        if dati["file_media"] is not None:
            media = prepara_media_caricato(dati["file_media"], cartella)
            file_salvati.extend(media["file_salvati"])
        return media, url_copertina, file_salvati
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError):
        elimina_file_temporanei(file_salvati)
        raise


def _applica_dati_episodio(episodio: Episodio, dati: dict, media: dict | None, url_copertina: str | None) -> None:
    """Aggiorna i campi dell'episodio in memoria (da confermare poi con db.session.commit)."""
    episodio.titolo = dati["titolo"]
    episodio.descrizione = dati["descrizione"]
    episodio.data_pubblicazione = dati["data_pubblicazione"]
    episodio.forza_armata = dati["forza_armata"]
    episodio.temi = dati["temi"]
    episodio.riservato = dati["riservato"]
    episodio.in_evidenza = dati["in_evidenza"]

    if media:
        episodio.audio_url = media["audio_url"]
        episodio.durata_minuti = media["durata_minuti"]
        episodio.tracce_video = (
            [TracciaVideo(risoluzione=media["risoluzione"], video_url=media["video_url"])]
            if media["video_url"] else []
        )

    if url_copertina:
        episodio.copertina_url = url_copertina
    elif dati["rimuovi_copertina"]:
        episodio.copertina_url = None


def _gestisci_form_episodio(episodio: Episodio | None = None):
    """Flusso unico per creazione (episodio=None) e modifica: GET mostra il form, POST risponde JSON."""
    in_modifica = episodio is not None

    if request.method == "GET":
        template = "admin_modifica_episodio.html" if in_modifica else "admin_nuovo_episodio.html"
        temi = db.session.scalars(select(Tema).order_by(Tema.nome)).all()
        return render_template(
            template,
            utente=utente_corrente(),
            episodio=episodio,
            temi=temi,
            temi_selezionati={t.id for t in episodio.temi} if in_modifica else set(),
            forze_armate=FORZE_ARMATE,
            oggi=date.today().isoformat(),
        )

    dati, errore = _valida_form_episodio(media_obbligatorio=not in_modifica)
    if errore:
        return jsonify(ok=False, errore=errore), 400

    try:
        media, url_copertina, file_salvati = _salva_allegati(dati)
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        return jsonify(ok=False, errore=str(exc) or "Non è stato possibile elaborare il file."), 400

    media_vecchi = percorsi_media_episodio(episodio) if in_modifica else set()
    if not in_modifica:
        episodio = Episodio()
        db.session.add(episodio)

    _applica_dati_episodio(episodio, dati, media, url_copertina)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        elimina_file_temporanei(file_salvati)
        raise

    for percorso_locale in media_vecchi:
        elimina_media_se_non_usato(percorso_locale)

    if in_modifica:
        messaggio = f"Episodio aggiornato: {episodio.titolo}."
    elif dati["estensione_media"] in ESTENSIONI_AUDIO:
        messaggio = "Podcast MP3 caricato e durata rilevata automaticamente."
    else:
        messaggio = "Video caricato, audio estratto e durata rilevata automaticamente."

    flash(messaggio, "success")
    return jsonify(ok=True, redirect=url_for("amministrazione.admin_contenuti"))


# --- Dashboard e verifiche account ---

@amministrazione.get("/admin")
@amministratore_richiesto
def area_admin():
    """Dashboard principale dell'amministratore con contatori rapidi e contenuti riservati."""
    richieste_in_attesa = db.session.scalar(
        select(count(Utente.id)).where(Utente.stato_verifica == "in_attesa")
    ) or 0
    totale_temi = db.session.scalar(select(count(Tema.id))) or 0
    totale_episodi = db.session.scalar(select(count(Episodio.id))) or 0
    episodi_riservati = db.session.scalars(
        select(Episodio).where(Episodio.riservato.is_(True)).order_by(Episodio.id.desc())
    ).all()
    return render_template(
        "admin.html",
        utente=utente_corrente(),
        richieste_in_attesa=richieste_in_attesa,
        totale_temi=totale_temi,
        totale_episodi=totale_episodi,
        episodi_riservati=episodi_riservati,
    )


@amministrazione.get("/admin/verifiche")
@amministratore_richiesto
def admin_verifiche():
    """Elenca sia le richieste in attesa sia gli account verificati."""
    richieste = db.session.scalars(
        select(Utente)
        .where(Utente.stato_verifica == "in_attesa")
        .order_by(Utente.richiesta_verifica_il.asc().nullslast(), Utente.creato_il.asc())
    ).all()
    verificati = db.session.scalars(
        select(Utente)
        .where(Utente.stato_verifica == "verificato", Utente.ruolo != "admin")
        .order_by(Utente.username.asc())
    ).all()
    return render_template(
        "admin_verifiche.html",
        utente=utente_corrente(),
        richieste=richieste,
        verificati=verificati,
    )


@amministrazione.post("/admin/verifiche/<int:utente_id>")
@amministratore_richiesto
def decidi_verifica_utente(utente_id: int):
    """Approva o rifiuta una richiesta di verifica in attesa."""
    utente = db.session.get(Utente, utente_id)
    if utente is None or utente.stato_verifica != "in_attesa":
        abort(404)

    decisione = request.form.get("decisione")
    if decisione not in {"approva", "rifiuta"}:
        abort(400, description="Decisione non valida.")

    utente.stato_verifica = "verificato" if decisione == "approva" else "civile"
    if decisione == "rifiuta":
        utente.richiesta_verifica = None
        utente.richiesta_verifica_il = None
    db.session.commit()
    flash(f"Account {utente.username}: stato aggiornato a {utente.stato_verifica}.", "success")
    return redirect(url_for("amministrazione.admin_verifiche"))


@amministrazione.post("/admin/verifiche/<int:utente_id>/revoca")
@amministratore_richiesto
def revoca_verifica_utente(utente_id: int):
    """Riporta allo stato civile un utente verificato (non applicabile agli admin)."""
    utente = db.session.get(Utente, utente_id)
    if utente is None or utente.is_admin or utente.stato_verifica != "verificato":
        abort(404)

    utente.stato_verifica = "civile"
    utente.richiesta_verifica = None
    utente.richiesta_verifica_il = None
    db.session.commit()
    flash(f"Verifica revocata per l'account {utente.username}.", "success")
    return redirect(url_for("amministrazione.admin_verifiche"))


# --- Gestione temi ---

@amministrazione.route("/admin/temi", methods=["GET", "POST"])
@amministratore_richiesto
def admin_temi():
    """Gestisce i temi editoriali usati nei filtri del catalogo e nei form episodio."""
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        slug = genera_slug(nome)
        if not 2 <= len(nome) <= 100 or not slug:
            flash("Inserisci un nome di tema valido (da 2 a 100 caratteri).", "error")
        elif db.session.scalar(select(Tema.id).where(or_(Tema.nome == nome, Tema.slug == slug))):
            flash("Esiste già un tema con questo nome o slug.", "error")
        else:
            db.session.add(Tema(nome=nome, slug=slug))
            db.session.commit()
            flash(f"Tema creato: {nome}.", "success")
        return redirect(url_for("amministrazione.admin_temi"))

    temi = db.session.scalars(
        select(Tema).options(selectinload(Tema.episodi)).order_by(Tema.nome)
    ).all()
    return render_template("admin_temi.html", utente=utente_corrente(), temi=temi)


@amministrazione.post("/admin/temi/<int:tema_id>/elimina")
@amministratore_richiesto
def elimina_tema(tema_id: int):
    """Elimina un tema e lo scollega dagli episodi associati."""
    tema = db.session.get(Tema, tema_id)
    if tema is None:
        abort(404)
    nome = tema.nome
    tema.episodi.clear()
    db.session.delete(tema)
    db.session.commit()
    flash(f"Tema eliminato: {nome}.", "success")
    return redirect(url_for("amministrazione.admin_temi"))


# --- Gestione episodi ---

@amministrazione.get("/admin/contenuti")
@amministratore_richiesto
def admin_contenuti():
    """Elenca tutti gli episodi del catalogo con i controlli di visibilità."""
    episodi = db.session.scalars(select(Episodio).order_by(Episodio.id.desc())).all()
    return render_template("admin_contenuti.html", utente=utente_corrente(), episodi=episodi)


@amministrazione.route("/admin/episodi/nuovo", methods=["GET", "POST"])
@amministratore_richiesto
def nuovo_episodio():
    """Carica un nuovo podcast audio o video."""
    return _gestisci_form_episodio(episodio=None)


@amministrazione.route("/admin/episodi/<int:episodio_id>/modifica", methods=["GET", "POST"])
@amministratore_richiesto
def modifica_episodio(episodio_id: int):
    """Modifica metadati, temi o file di un episodio esistente."""
    episodio = db.session.get(Episodio, episodio_id)
    if episodio is None:
        abort(404)
    return _gestisci_form_episodio(episodio=episodio)


@amministrazione.post("/admin/contenuti/riservati")
@amministratore_richiesto
def aggiorna_visibilita_episodi():
    """Aggiorna la visibilità riservata di tutti gli episodi in un solo salvataggio."""
    id_riservati = set(request.form.getlist("episodi_riservati", type=int))
    for episodio in db.session.scalars(select(Episodio)).all():
        episodio.riservato = episodio.id in id_riservati
    db.session.commit()
    flash("Visibilità dei contenuti aggiornata.", "success")
    return redirect(url_for("amministrazione.admin_contenuti"))


@amministrazione.post("/admin/episodi/<int:episodio_id>/elimina")
@amministratore_richiesto
def elimina_episodio(episodio_id: int):
    """Elimina un episodio, le sue relazioni e i file non più referenziati."""
    episodio = db.session.get(Episodio, episodio_id)
    if episodio is None:
        abort(404)

    titolo = episodio.titolo
    file_media = percorsi_media_episodio(episodio)
    db.session.delete(episodio)
    db.session.commit()

    for percorso_locale in file_media:
        elimina_media_se_non_usato(percorso_locale)
    flash(f"Episodio eliminato: {titolo}.", "success")
    return redirect(url_for("amministrazione.admin_contenuti"))
