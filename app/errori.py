"""Gestione uniforme delle risposte di errore (HTML per le pagine, JSON per API/AJAX)."""

from flask import Flask, jsonify, render_template, request

from .accesso import utente_corrente

MESSAGGI_ERRORE = {
    400: ("Richiesta non valida", "I dati inviati non sono validi oppure la sessione di sicurezza è scaduta."),
    403: ("Accesso non consentito", "Non hai i permessi necessari per aprire questa pagina."),
    404: ("Pagina non trovata", "La risorsa richiesta non esiste oppure è stata rimossa."),
    413: ("File troppo grande", "Il file inviato supera la dimensione massima consentita (2 GB)."),
    429: ("Troppi tentativi", "Hai effettuato troppi tentativi ravvicinati. Attendi qualche minuto e riprova."),
    500: ("Errore interno", "Si è verificato un problema imprevisto. Riprova tra qualche istante."),
}


def _risposta_errore(codice: int):
    titolo, messaggio = MESSAGGI_ERRORE.get(codice, ("Errore", "Si è verificato un errore."))
    if request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify(ok=False, errore=messaggio), codice

    return render_template(
        "errore.html",
        utente=utente_corrente(),
        codice=codice,
        titolo=titolo,
        messaggio=messaggio,
    ), codice


def registra_gestori_errori(app: Flask) -> None:
    """Registra un unico gestore per tutti i principali errori HTTP."""

    def gestisci_errore(errore):
        codice = getattr(errore, "code", 500) or 500
        return _risposta_errore(codice)

    for codice in (400, 403, 404, 413, 429, 500):
        app.register_error_handler(codice, gestisci_errore)
