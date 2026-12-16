"""Comandi CLI Flask per amministrare l'applicazione senza toccare SQLite a mano."""

import shutil
from datetime import date, timedelta
from pathlib import Path

import click
from flask import Flask, current_app
from sqlalchemy import or_, select
from werkzeug.security import generate_password_hash

from . import db
from .media import estrai_audio_e_durata, leggi_durata_audio
from .models import Episodio, Tema, TracciaVideo, Utente
from .sicurezza import email_valida, genera_slug

TEMI_PREDEFINITI = (
    "Geopolitica",
    "Cyber e Sicurezza",
    "Difesa Aerea e Spazio",
    "Strategia Navale",
    "Logistica e Innovazione",
)

# 3 account di prova (admin, utente verificato, utente civile) per test rapidi.
UTENTI_DEMO = (
    ("admin_demo", "admin@difesacast.local", "Password123!", "admin", "verificato"),
    ("verificato_demo", "verificato@difesacast.local", "Password123!", "utente", "verificato"),
    ("utente_demo", "utente@difesacast.local", "Password123!", "utente", "civile"),
)

# 20 episodi realistici di prova: alternano video/audio, copertina, forze armate, temi, riservati e date.
EPISODI_DEMO = (
    ("Droni autonomi e difesa dello spazio aereo", "Analisi dei sistemi anti-drone e del coordinamento radar nei nuovi scenari operativi.", "Aeronautica", True, False, True, True, 1840, 1, (2, 4)),
    ("Sicurezza dei cavi sottomarini nel Mediterraneo", "Infrastrutture critiche, pattugliamento navale e sorveglianza acustica dei fondali.", "Marina", True, False, True, True, 1520, 2, (3, 0)),
    ("Difesa cyber delle reti istituzionali", "Come funzionano i centri operativi di sicurezza e la risposta agli incidenti informatici.", "Interforze", True, False, False, True, 1390, 4, (1, 4)),
    ("Satelliti in orbita bassa e osservazione tattica", "Nuove costellazioni spaziali per comunicazioni sicure e monitoraggio in tempo reale.", "Aeronautica", False, True, True, True, 980, 5, (2, 0)),
    ("Logistica rapida e mobilità terrestre europea", "Corridoi ferroviari, ponte aereo e interoperabilità dei mezzi sul terreno.", "Esercito", False, False, False, False, 740, 7, (4, 0)),
    ("Guerra elettronica e protezione dello spettro", "Disturbo dei segnali, resilienza GPS e contromisure moderne sul campo.", "Interforze", True, True, True, True, 1210, 9, (1, 2)),
    ("Nuove fregate e sensori multifunzione", "Evoluzione della flotta di superficie e integrazione tra sistemi di comando e droni navali.", "Marina", False, False, True, True, 860, 11, (3, 4)),
    ("Intelligenza artificiale nell'analisi d'intelligence", "Supporto decisionale, filtraggio dei dati satellitari e limiti etici dell'automazione.", "Altro", True, False, False, True, 1105, 13, (1, 4)),
    ("Addestramento immersivo con simulatori VR", "Riduzione dei costi e scenari realistici per equipaggi terrestri e piloti.", "Esercito", False, False, True, False, 530, 16, (4,)),
    ("Scenari geopolitici nell'Indo-Pacifico", "Rotte commerciali, alleanze regionali e deterrenza marittima nel prossimo decennio.", "Interforze", False, False, False, True, 920, 19, (0, 3)),
    ("Difesa missilistica integrata a lungo raggio", "Architetture a più livelli per intercettazione e allerta precoce.", "Aeronautica", False, True, True, True, 675, 22, (2, 0)),
    ("Micro-reti energetiche per basi operative avanzate", "Autonomia energetica, pannelli mobili e riduzione dei convogli carburante.", "Esercito", False, False, False, True, 410, 25, (4,)),
    ("Protezione dei porti strategici e droni subacquei", "Veicoli senza pilota per ispezione scafi e bonifica delle acque costiere.", "Marina", False, False, True, False, 615, 28, (3, 4)),
    ("Crittografia post-quantistica nelle comunicazioni", "Preparare le infrastrutture sensibili alla prossima generazione di calcolo.", "Interforze", False, True, False, True, 890, 31, (1,)),
    ("Aviazione di sesta generazione e gregari robotici", "Interazione uomo-macchina, sensori distribuiti e cooperazione in volo.", "Aeronautica", True, False, True, True, 1450, 34, (2, 4)),
    ("Artico e nuove rotte strategiche globali", "Cambiamento climatico, presenza navale e sicurezza delle rotte polari.", "Marina", False, False, False, False, 495, 38, (0, 3)),
    ("Resilienza delle filiere industriali della difesa", "Semiconduttori, materie prime critiche e autonomia tecnologica europea.", "Altro", False, False, True, True, 780, 42, (0, 4)),
    ("Mezzi corazzati digitalizzati e sensori a 360 gradi", "Visione aumentata per gli equipaggi e sistemi di protezione attiva.", "Esercito", False, False, True, True, 640, 46, (4, 1)),
    ("Disinformazione e dominio cognitivo", "Come riconoscere campagne coordinate e difendere lo spazio informativo.", "Altro", False, False, False, False, 1020, 50, (0, 1)),
    ("Cooperazione interforze nelle missioni internazionali", "Comando congiunto, standard NATO e gestione delle emergenze complesse.", "Interforze", False, False, True, True, 560, 55, (0, 4)),
)


def _assicura_temi_base() -> list[Tema]:
    """Inserisce i temi predefiniti se mancanti e li restituisce nell'ordine di TEMI_PREDEFINITI."""
    risultato: list[Tema] = []
    for nome in TEMI_PREDEFINITI:
        slug = genera_slug(nome)
        tema = db.session.scalar(select(Tema).where(or_(Tema.nome == nome, Tema.slug == slug)))
        if tema is None:
            tema = Tema(nome=nome, slug=slug)
            db.session.add(tema)
        risultato.append(tema)
    db.session.flush()
    return risultato


def registra_comandi_cli(app: Flask) -> None:
    """Aggiunge i comandi `crea-admin`, `promuovi-admin`, `seed-temi`, `seed-episodi` e `seed-utenti`."""

    @app.cli.command("crea-admin")
    @click.option("--username", prompt="Username admin")
    @click.option("--email", prompt="Email admin")
    @click.option("--password", prompt=True, hide_input=True, confirmation_prompt=True)
    def crea_admin(username: str, email: str, password: str) -> None:
        """Crea un nuovo account amministratore direttamente da terminale."""
        username = username.strip()
        email = email.strip().lower()
        if not 3 <= len(username) <= 80:
            raise click.ClickException("Lo username deve contenere da 3 a 80 caratteri.")
        if not email_valida(email):
            raise click.ClickException("Inserisci un indirizzo email valido.")
        if len(password) < 8:
            raise click.ClickException("La password deve contenere almeno 8 caratteri.")

        esistente = db.session.scalar(
            select(Utente.id).where(or_(Utente.username == username, Utente.email == email))
        )
        if esistente is not None:
            raise click.ClickException("Esiste già un account con questo username o email.")

        admin = Utente(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            ruolo="admin",
            stato_verifica="verificato",
        )
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Amministratore creato: {admin.username} ({admin.email}).")

    @app.cli.command("promuovi-admin")
    @click.argument("email")
    def promuovi_admin(email: str) -> None:
        """Promuove al ruolo amministratore un utente già registrato."""
        utente = db.session.scalar(select(Utente).where(Utente.email == email.strip().lower()))
        if utente is None:
            raise click.ClickException(f"Nessun utente trovato con email '{email}'.")
        utente.ruolo = "admin"
        utente.stato_verifica = "verificato"
        utente.richiesta_verifica = None
        utente.richiesta_verifica_il = None
        db.session.commit()
        click.echo(f"Utente '{utente.username}' promosso ad amministratore.")

    @app.cli.command("seed-temi")
    def seed_temi() -> None:
        """Inserisce i temi editoriali di base se non sono già presenti."""
        aggiunti = 0
        for nome in TEMI_PREDEFINITI:
            slug = genera_slug(nome)
            esiste = db.session.scalar(select(Tema.id).where(or_(Tema.nome == nome, Tema.slug == slug)))
            if esiste is None:
                db.session.add(Tema(nome=nome, slug=slug))
                aggiunti += 1
        db.session.commit()
        click.echo(f"Temi inseriti: {aggiunti}.")

    @app.cli.command("seed-episodi")
    def seed_episodi() -> None:
        """Popola il catalogo con 20 episodi di prova usando i file in file_di_prova/."""
        cartella_prova = Path(current_app.root_path).parent / "file_di_prova"
        sorgente_video = cartella_prova / "video_prova.mp4"
        sorgente_audio = cartella_prova / "audio_prova.mp3"
        sorgente_copertina = cartella_prova / "copertina_prova.png"

        for file_richiesto in (sorgente_video, sorgente_audio, sorgente_copertina):
            if not file_richiesto.is_file():
                raise click.ClickException(f"File di prova mancante: {file_richiesto}")

        # Copia una sola volta i file di prova in app/media/uploads/ ed estrae l'audio del video con ffmpeg.
        cartella_upload = Path(current_app.config["DIFESACAST_MEDIA_FOLDER"]) / "uploads"
        cartella_upload.mkdir(parents=True, exist_ok=True)

        dest_video = cartella_upload / "demo_video.mp4"
        dest_audio_video = cartella_upload / "demo_video_audio.m4a"
        dest_audio_mp3 = cartella_upload / "demo_audio.mp3"
        dest_copertina = cartella_upload / "demo_copertina.png"

        shutil.copy2(sorgente_video, dest_video)
        shutil.copy2(sorgente_audio, dest_audio_mp3)
        shutil.copy2(sorgente_copertina, dest_copertina)

        durata_video, risoluzione = estrai_audio_e_durata(dest_video, dest_audio_video)
        durata_audio = leggi_durata_audio(dest_audio_mp3)

        temi = _assicura_temi_base()
        titoli_esistenti = set(db.session.scalars(select(Episodio.titolo)).all())
        oggi = date.today()
        inseriti = 0

        for (
            titolo,
            descrizione,
            forza_armata,
            in_evidenza,
            riservato,
            con_video,
            con_copertina,
            visualizzazioni,
            giorni_fa,
            indici_temi,
        ) in EPISODI_DEMO:
            if titolo in titoli_esistenti:
                continue

            episodio = Episodio(
                titolo=titolo,
                descrizione=descrizione,
                data_pubblicazione=oggi - timedelta(days=giorni_fa),
                durata_minuti=durata_video if con_video else durata_audio,
                forza_armata=forza_armata,
                in_evidenza=in_evidenza,
                visualizzazioni=visualizzazioni,
                copertina_url="local:uploads/demo_copertina.png" if con_copertina else None,
                audio_url="local:uploads/demo_video_audio.m4a" if con_video else "local:uploads/demo_audio.mp3",
                riservato=riservato,
                temi=[temi[i] for i in indici_temi if i < len(temi)],
            )
            if con_video:
                episodio.tracce_video.append(
                    TracciaVideo(risoluzione=risoluzione, video_url="local:uploads/demo_video.mp4")
                )
            db.session.add(episodio)
            inseriti += 1

        db.session.commit()
        click.echo(f"Episodi di prova inseriti: {inseriti} (saltati perché già presenti: {len(EPISODI_DEMO) - inseriti}).")

    @app.cli.command("seed-utenti")
    def seed_utenti() -> None:
        """Crea 3 account di prova: un admin, un utente verificato e un utente civile."""
        creati = 0
        for username, email, password, ruolo, stato_verifica in UTENTI_DEMO:
            esiste = db.session.scalar(
                select(Utente.id).where(or_(Utente.username == username, Utente.email == email))
            )
            if esiste is not None:
                continue
            db.session.add(
                Utente(
                    username=username,
                    email=email,
                    password_hash=generate_password_hash(password),
                    ruolo=ruolo,
                    stato_verifica=stato_verifica,
                )
            )
            creati += 1

        db.session.commit()
        click.echo(f"Utenti di prova creati: {creati} (saltati perché già presenti: {len(UTENTI_DEMO) - creati}).")
        for username, email, password, ruolo, stato_verifica in UTENTI_DEMO:
            click.echo(f"  - {ruolo}/{stato_verifica}: {email} | password: {password} (username: {username})")
