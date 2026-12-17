"""Validazione, salvataggio, conversione e invio protetto dei file media locali."""

import math
import mimetypes
import re
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

import imageio_ffmpeg
from flask import abort, current_app, send_from_directory
from sqlalchemy import or_, select
from werkzeug.utils import secure_filename

from . import db
from .models import Episodio, TracciaVideo

ESTENSIONI_VIDEO = {".mp4", ".webm"}
ESTENSIONI_AUDIO = {".mp3"}
ESTENSIONI_IMMAGINE = {".jpg", ".jpeg", ".png", ".webp"}
DIMENSIONE_MASSIMA_COPERTINA = 15 * 1024 * 1024


def _verifica_firma_immagine(intestazione: bytes, estensione: str) -> bool:
    """Verifica i magic bytes del file per evitare file camuffati con estensione immagine."""
    if estensione in {".jpg", ".jpeg"}:
        return intestazione.startswith(b"\xff\xd8\xff")
    if estensione == ".png":
        return intestazione.startswith(b"\x89PNG\r\n\x1a\n")
    if estensione == ".webp":
        return len(intestazione) >= 12 and intestazione[:4] == b"RIFF" and intestazione[8:12] == b"WEBP"
    return False


def estrai_audio_e_durata(percorso_video: Path, percorso_audio: Path) -> tuple[int, str]:
    """Estrae la traccia audio M4A dal video e ricava durata in minuti e risoluzione."""
    comando = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-hide_banner", "-y", "-i", str(percorso_video),
        "-map", "0:a:0", "-vn", "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart", str(percorso_audio),
    ]
    risultato = subprocess.run(
        comando,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=3600,
        check=False,
    )

    informazioni = risultato.stderr
    durata_trovata = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", informazioni)
    video_trovato = re.search(
        r"Stream #\d+:\d+.*Video:.*?(\d{2,5})x(\d{2,5})(?:[,\s\[])",
        informazioni,
    )
    if risultato.returncode != 0 or durata_trovata is None or video_trovato is None:
        raise ValueError(
            "Non riesco a leggere il video o a estrarne l'audio. "
            "Usa un MP4 o WebM che contenga sia video sia audio."
        )

    ore, minuti, secondi = durata_trovata.groups()
    durata_secondi = int(ore) * 3600 + int(minuti) * 60 + float(secondi)
    larghezza, altezza = video_trovato.groups()
    if durata_secondi <= 0 or not percorso_audio.is_file() or percorso_audio.stat().st_size == 0:
        raise ValueError("Il video non contiene una traccia audio valida.")

    return max(1, math.ceil(durata_secondi / 60)), f"{larghezza}x{altezza}"


def leggi_durata_audio(percorso_audio: Path) -> int:
    """Legge la durata di un MP3 validandone solo l'inizio (-t 0.1) per non decodificare tutto il file."""
    risultato = subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-hide_banner", "-i", str(percorso_audio),
            "-t", "0.1", "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )

    durata_trovata = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", risultato.stderr)
    if risultato.returncode != 0 or durata_trovata is None:
        raise ValueError("Non riesco a leggere la durata del file MP3.")

    ore, minuti, secondi = durata_trovata.groups()
    durata_secondi = int(ore) * 3600 + int(minuti) * 60 + float(secondi)
    if durata_secondi <= 0:
        raise ValueError("Il file MP3 non contiene una durata valida.")

    return max(1, math.ceil(durata_secondi / 60))


def elimina_file_temporanei(file_salvati: list[Path]) -> None:
    """Rimuove i file salvati su disco se il caricamento o il commit DB fallisce."""
    for percorso in file_salvati:
        try:
            percorso.unlink(missing_ok=True)
        except OSError:
            pass


def prepara_media_caricato(file_media, cartella_caricamenti: Path) -> dict[str, Any]:
    """Salva un MP3 oppure un video (estraendo l'audio) e restituisce percorsi e metadati."""
    estensione = Path(file_media.filename or "").suffix.lower()
    if estensione not in ESTENSIONI_VIDEO | ESTENSIONI_AUDIO:
        raise ValueError("Puoi caricare un file MP3, MP4 o WebM.")

    cartella_caricamenti.mkdir(parents=True, exist_ok=True)
    nome_base = uuid4().hex
    file_salvati: list[Path] = []

    try:
        if estensione in ESTENSIONI_AUDIO:
            nome_audio = f"{nome_base}.mp3"
            percorso_audio = cartella_caricamenti / nome_audio
            file_salvati.append(percorso_audio)
            file_media.save(percorso_audio)
            durata_minuti = leggi_durata_audio(percorso_audio)
            return {
                "video_url": None,
                "audio_url": f"local:uploads/{nome_audio}",
                "durata_minuti": durata_minuti,
                "risoluzione": None,
                "file_salvati": file_salvati,
            }

        nome_video = f"{nome_base}{estensione}"
        nome_audio = f"{nome_base}.m4a"
        percorso_video = cartella_caricamenti / nome_video
        percorso_audio = cartella_caricamenti / nome_audio
        file_salvati.extend((percorso_video, percorso_audio))
        file_media.save(percorso_video)
        durata_minuti, risoluzione = estrai_audio_e_durata(percorso_video, percorso_audio)
        return {
            "video_url": f"local:uploads/{nome_video}",
            "audio_url": f"local:uploads/{nome_audio}",
            "durata_minuti": durata_minuti,
            "risoluzione": risoluzione,
            "file_salvati": file_salvati,
        }
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ValueError):
        elimina_file_temporanei(file_salvati)
        raise


def salva_copertina_caricata(file_copertina, cartella_caricamenti: Path) -> tuple[str | None, Path | None]:
    """Valida estensione, peso (max 15 MB) e firma binaria prima di scrivere la copertina."""
    if not file_copertina or not file_copertina.filename:
        return None, None

    estensione = Path(file_copertina.filename).suffix.lower()
    if estensione not in ESTENSIONI_IMMAGINE:
        raise ValueError("La copertina deve essere JPG, PNG o WebP.")

    # Legge al massimo 15 MB + 1 byte per rifiutare file troppo grandi senza saturare la RAM.
    contenuto = file_copertina.stream.read(DIMENSIONE_MASSIMA_COPERTINA + 1)
    if not contenuto:
        raise ValueError("Il file della copertina è vuoto.")
    if len(contenuto) > DIMENSIONE_MASSIMA_COPERTINA:
        raise ValueError("La copertina non può superare 15 MB.")
    if not _verifica_firma_immagine(contenuto[:16], estensione):
        raise ValueError("Il file scelto non è un'immagine JPG, PNG o WebP valida.")

    cartella_caricamenti.mkdir(parents=True, exist_ok=True)
    nome_file = f"{uuid4().hex}{estensione}"
    percorso = cartella_caricamenti / nome_file
    percorso.write_bytes(contenuto)
    return f"local:uploads/{nome_file}", percorso


def cartella_e_nome_media(percorso_locale: str) -> tuple[Path, str] | None:
    """Risolve in sicurezza il nome di un file all'interno di media/uploads."""
    if not percorso_locale.startswith("local:uploads/"):
        return None

    nome_file = secure_filename(percorso_locale.removeprefix("local:uploads/"))
    if not nome_file:
        return None

    cartella = Path(current_app.config["DIFESACAST_MEDIA_FOLDER"]) / "uploads"
    return cartella, nome_file


def invia_media_locale(percorso_locale: str, mimetype: str | None = None):
    """Invia un file locale con supporto ai Range request (necessario per lo seek audio/video)."""
    media_locale = cartella_e_nome_media(percorso_locale)
    if media_locale is None:
        abort(404)

    cartella, nome_file = media_locale
    if not (cartella / nome_file).is_file():
        abort(404)

    tipo_media = mimetype or mimetypes.guess_type(nome_file)[0]
    #conditional=True abilita cache HTTP (304) e Range Requests (206 Partial Content),
    # indispensabili ai player <audio>/<video> per fare seek avanti/indietro e riprendere da una posizione salvata.
    return send_from_directory(cartella, nome_file, mimetype=tipo_media, conditional=True)


def percorsi_media_episodio(episodio: Episodio) -> set[str]:
    """Raccoglie tutti i riferimenti locali (audio, video, copertina) associati all'episodio."""
    percorsi = {episodio.audio_url, episodio.copertina_url}
    for traccia in episodio.tracce_video:
        percorsi.add(traccia.video_url)
    return {percorso for percorso in percorsi if percorso and percorso.startswith("local:")}


def elimina_media_se_non_usato(percorso_locale: str) -> None:
    """Cancella un file caricato solo se nessun altro record del DB lo referenzia più."""
    media_locale = cartella_e_nome_media(percorso_locale)
    if media_locale is None:
        return
    cartella, nome_file = media_locale
    cartella_upload = Path(current_app.config["DIFESACAST_MEDIA_FOLDER"]) / "uploads"
    if cartella != cartella_upload:
        return

    riferimento_episodio = db.session.scalar(
        select(Episodio.id).where(
            or_(Episodio.audio_url == percorso_locale, Episodio.copertina_url == percorso_locale)
        ).limit(1)
    )
    riferimento_video = db.session.scalar(
        select(TracciaVideo.id).where(TracciaVideo.video_url == percorso_locale).limit(1)
    )
    if not any((riferimento_episodio, riferimento_video)):
        try:
            (cartella / nome_file).unlink(missing_ok=True)
        except OSError:
            # Evita errori 500 su Windows se il file è ancora aperto in streaming da un client.
            pass
