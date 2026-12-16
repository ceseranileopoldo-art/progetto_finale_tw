"""Controlli di sicurezza applicativa: CSRF, rate limiting, validazione email e redirect."""

import hmac
import re
import secrets
import time
import unicodedata
from collections import defaultdict, deque
from urllib.parse import urlparse

from flask import Flask, abort, current_app, request, session

METODI_CON_MODIFICA = frozenset({"POST", "PUT", "PATCH", "DELETE"})
REGEX_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def ottieni_csrf_token() -> str:
    """Restituisce il token CSRF della sessione corrente, creandolo se manca."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verifica_csrf_richiesta() -> None:
    """Blocca le richieste che modificano dati se manca un token CSRF valido."""
    if not current_app.config.get("CSRF_ENABLED", True):
        return
    if request.method not in METODI_CON_MODIFICA:
        return

    token_atteso = session.get("_csrf_token")
    token_ricevuto = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
    if not token_atteso or not token_ricevuto:
        abort(400, description="Token di sicurezza CSRF mancante o sessione scaduta. Ricarica la pagina e riprova.")

    # Confronto a tempo costante contro timing attack.
    if not hmac.compare_digest(str(token_atteso), str(token_ricevuto)):
        abort(400, description="Token di sicurezza CSRF non valido. Ricarica la pagina e riprova.")


def registra_protezione_csrf(app: Flask) -> None:
    """Collega il controllo CSRF a ogni richiesta e lo espone nei template Jinja."""
    app.before_request(verifica_csrf_richiesta)
    app.jinja_env.globals["csrf_token"] = ottieni_csrf_token


def email_valida(email: str) -> bool:
    """Controlla forma e lunghezza massima di un indirizzo email."""
    return bool(email) and len(email) <= 160 and bool(REGEX_EMAIL.match(email))


def destinazione_interna(indirizzo: str) -> str | None:
    """Accetta solo percorsi locali per prevenire attacchi di open redirect."""
    if not indirizzo:
        return None

    analisi = urlparse(indirizzo)
    percorso_locale = (
        indirizzo.startswith("/")
        and not indirizzo.startswith("//")
        and not analisi.netloc
        and "\\" not in indirizzo
    )
    return indirizzo if percorso_locale else None


def genera_slug(testo: str) -> str:
    """Converte un nome di tema (anche con accenti) in uno slug URL pulito."""
    normalizzato = unicodedata.normalize("NFKD", testo).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", normalizzato.lower()).strip("-")


class LimitatoreTentativi:
    """Rate limiter leggero in memoria per rallentare tentativi ripetuti su login/registrazione."""

    def __init__(self, max_tentativi: int = 10, finestra_secondi: int = 300) -> None:
        self.max_tentativi = max_tentativi
        self.finestra_secondi = finestra_secondi
        self._archivio: dict[str, deque[float]] = defaultdict(deque)

    def _pulisci(self, chiave: str, adesso: float) -> deque[float]:
        coda = self._archivio[chiave]
        soglia = adesso - self.finestra_secondi
        while coda and coda[0] < soglia:
            coda.popleft()
        return coda

    def superato(self, chiave: str) -> bool:
        """Restituisce True se la chiave ha raggiunto il limite nella finestra corrente."""
        if not current_app.config.get("RATE_LIMIT_ENABLED", True):
            return False
        return len(self._pulisci(chiave, time.monotonic())) >= self.max_tentativi

    def registra_tentativo(self, chiave: str) -> None:
        if not current_app.config.get("RATE_LIMIT_ENABLED", True):
            return
        adesso = time.monotonic()
        self._pulisci(chiave, adesso).append(adesso)

    def azzera(self, chiave: str) -> None:
        self._archivio.pop(chiave, None)


limitatore_auth = LimitatoreTentativi(max_tentativi=10, finestra_secondi=300)
