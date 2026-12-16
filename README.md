# Difesa.cast

Applicazione web Flask per pubblicare, scoprire, ascoltare e gestire podcast (audio e video) dedicati a difesa, sicurezza, geopolitica e tecnologie.

## Obiettivo e problema risolto

L'idea di **Difesa.cast** nasce dall'esigenza di raccogliere in un'unica piattaforma web contenuti audio e video di approfondimento su difesa nazionale, sicurezza, geopolitica e innovazione tecnologica, ordinati per tematica e Forza Armata e fruibili con un'esperienza moderna sia dal pubblico generale sia da utenti verificati con accesso a contenuti riservati.

La piattaforma integra in un solo ambiente:
- un **catalogo pubblico e filtrabile** per tema, Forza Armata e ricerca testuale, con sezioni editoriali (*In evidenza*, *Più ascoltati*, *Esplora*);
- un **player audio/video integrato** con cambio velocità, passaggio dinamico da video a solo audio e ripresa automatica dell'ascolto dal punto esatto lasciato;
- un'**area personale** per gestire gli episodi salvati, riprendere la riproduzione e consultare la cronologia di ascolto;
- un **flusso di verifica degli account** (`civile` → `in_attesa` → `verificato`) e una **console amministrativa** per caricare podcast (fino a 2 GB con barra di avanzamento reale), gestire temi, visibilità riservata e approvazione degli utenti.

## Funzionalità principali

- **Catalogo ed esplorazione** — Homepage con caroselli orizzontali (*In evidenza* e *Più ascoltati*) e griglia *Esplora* con ricerca testuale con debounce (300 ms), filtri combinati per Forza Armata e chip tematici, paginazione dinamica (*Mostra altri episodi*) e aggiornamento automatico delle visualizzazioni al ritorno dalla cronologia browser (`bfcache`).
- **Player audio/video e salvataggio progresso** — Riproduzione di episodi video (`MP4`/`WebM`) e solo audio (`MP3`) tramite endpoint protetti con supporto HTTP Range Request (`206 Partial Content`); selettore velocità (`0.75x`–`2x`), passaggio bidirezionale video ⇄ solo audio mantenendo posizione e riproduzione, salvataggio periodico del progresso su DB e ripresa automatica.
- **Autenticazione, profilo e verifica account** — Registrazione e login con password salvate come hash (`Werkzeug`), rate limiting anti brute-force, protezione da Open Redirect sul parametro `next`, raccolta personale (*Episodi salvati* con rimozione asincrona), sezione *Riprendi da dove hai lasciato* e *Cronologia*; richiesta di verifica con motivazione per accedere ai contenuti riservati.
- **Console amministratore** — Dashboard con contatori rapidi e lista contenuti riservati; gestione verifiche account (*Approva*, *Rifiuta*, *Revoca*); CRUD di temi editoriali (con generazione automatica di `slug` univoci) ed episodi; upload asincrono con `XMLHttpRequest` e barra di avanzamento reale, estrazione automatica della traccia audio `.m4a` e rilevamento durata/risoluzione tramite `ffmpeg`, gestione massiva della visibilità riservata e pulizia automatica dei file orfani su disco.
- **Sicurezza applicativa** — Protezione CSRF globale (`before_request`) su tutte le richieste di modifica (form HTML e header `X-CSRFToken` per AJAX/`fetch`) con confronto a tempo costante (`hmac.compare_digest`), cookie `HttpOnly` e `SameSite=Lax`, validazione dei magic bytes delle copertine, protezione da Path Traversal e difesa XSS lato server e client.

## Architettura e motivazione delle scelte (Tech Stack)

| Livello | Tecnologia / Libreria |
|---|---|
| Web framework | Flask (`3.1.3`) |
| ORM | Flask-SQLAlchemy (`3.1.1`) / SQLAlchemy (`2.1.9`) |
| Elaborazione media | `imageio-ffmpeg` (`0.8.1`, binario `ffmpeg` integrato) |
| Sicurezza e utilità | Werkzeug (`3.1.9`), Click (`8.5.1`), itsdangerous (`2.2.0`) |
| Frontend | Jinja2 (`3.1.6`), CSS responsive, Vanilla JavaScript (`fetch`, `XMLHttpRequest`) |
| Database | SQLite (predefinito, con `PRAGMA foreign_keys=ON`) |

### Scelte progettuali e trade-off

- **Flask con Application Factory (`create_app`) e Blueprint modulari (`catalogo`, `account`, `amministrazione`)**: separa chiaramente le rotte applicative dai moduli trasversali (`sicurezza.py`, `accesso.py`, `media.py`, `errori.py`, `cli.py`), mantenendo il codice leggibile, estendibile e facile da testare.
- **SQLAlchemy 2 ORM + SQLite con `PRAGMA foreign_keys=ON`**: modella 5 entità principali (`Utente`, `Tema`, `Episodio`, `TracciaVideo`, `ProgressoEpisodio`) e 2 tabelle ponte N:M (`episodi_salvati`, `episodio_temi`) con `ON DELETE CASCADE`, separando il `ruolo` (`utente`/`admin`) dallo `stato_verifica` (`civile`/`in_attesa`/`verificato`). Non richiede un server DB esterno in locale ed è pronto per PostgreSQL/MySQL tramite `DATABASE_URL`.
- **Frontend Jinja2 + Vanilla JavaScript (`app.js`)**: rendering iniziale server-side immediato arricchito da interazioni dinamiche senza ricaricamento pagina (`fetch` per filtri, paginazione, salvataggi e progresso player; `XMLHttpRequest` usato specificamente per l'upload admin perché espone l'evento `upload.progress` per la barra percentuale reale su file fino a 2 GB).
- **File media protetti fuori da `app/static/`**: video, audio estratti e copertine vengono salvati in `app/media/uploads/` con nomi casuali UUID (e verifica magic bytes per le immagini) e consegnati esclusivamente tramite rotte Flask protette (`/media/video/...`, `/media/audio/...`, `/media/copertina/...`), che controllano i permessi sull'episodio prima di inviare il file con `send_from_directory(..., conditional=True)`.

## Struttura del progetto

### Backend (`app/`, `run.py`)

```text
app/
  __init__.py          # Application factory create_app, filtro data_italiana, registrazione blueprint
  config.py            # Configurazione centralizzata da variabili d'ambiente e gestione instance/.secret_key
  models.py            # Modelli ORM SQLAlchemy 2, PRAGMA foreign_keys=ON e creazione tabelle
  sicurezza.py         # Protezione CSRF, rate limiting auth, validazione email, open redirect e slug
  accesso.py           # Cache utente per richiesta (flask.g), regole di visibilità e decoratori HTML/API
  media.py             # Validazione firma binaria copertine, upload media, estrazione audio/durata via ffmpeg, pulizia file orfani
  errori.py            # Gestione uniforme errori HTTP (400, 403, 404, 413, 429, 500) in HTML o JSON (API/AJAX)
  cli.py               # Comandi CLI per admin, temi base, utenti ed episodi di prova
  catalogo.py          # Blueprint homepage, dettaglio episodio, invio media protetto e API JSON
  account.py           # Blueprint registrazione, login, logout, profilo e richiesta verifica
  amministrazione.py   # Blueprint dashboard admin, gestione verifiche, temi e CRUD episodi
instance/              # Database SQLite locale (difesacast.db) e chiave di sessione (.secret_key)
run.py                 # Entry point per l'avvio locale
```

### Frontend (`app/templates/`, `app/static/`)

```text
app/
  templates/           # Template Jinja2 (base, index, episodio, login, registrati, profilo, errore, area admin e parziali)
  static/
    app.js             # Interazioni client-side (flash, salvataggi, caroselli, filtri/paginazione, player, upload AJAX, bfcache)
    style.css          # Foglio di stile completo e responsive
    logo_difesacast.svg
    preview_tech_hero.png
  media/uploads/       # File audio, video e copertine caricati dall'admin (esclusi da Git)
```

### Configurazione, dipendenze e file di prova

```text
file_di_prova/         # Video MP4 con audio, MP3 solo audio e copertina PNG per test rapidi e seed-episodi
.gitignore             # Esclusioni per repository Git
requirements.txt       # Dipendenze Python
README.md              # Documentazione del progetto
```

## Avvio locale

### Requisiti

- Python 3.11+

### 1. Creare e attivare l'ambiente virtuale

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Installare le dipendenze

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Configurare le variabili d'ambiente (opzionali)

L'applicazione funziona in locale senza configurazioni aggiuntive; in produzione è possibile impostare le seguenti variabili d'ambiente:

| Variabile | Default | Descrizione |
|---|---|---|
| `SECRET_KEY` | Generata e salvata in `instance/.secret_key` | Chiave di firma per sessioni, flash e CSRF |
| `DATABASE_URL` | `sqlite:///instance/difesacast.db` | Stringa di connessione SQLAlchemy |
| `SESSION_COOKIE_SECURE` | `False` (`0`) | Impostare a `1` in produzione dietro HTTPS |
| `FLASK_DEBUG` | `1` | Impostare a `0` per disattivare il debug server |

### 4. Popolare il database dimostrativo (Comandi CLI)

Per inizializzare rapidamente temi, account di prova e catalogo dimostrativo (20 episodi tra video, audio, copertine e contenuti riservati):

```powershell
.\.venv\Scripts\python.exe -m flask --app run seed-temi
.\.venv\Scripts\python.exe -m flask --app run seed-utenti
.\.venv\Scripts\python.exe -m flask --app run seed-episodi
```

Elenco completo dei comandi CLI disponibili:

- `flask --app run crea-admin`: crea interattivamente un account amministratore personalizzato.
- `flask --app run promuovi-admin <email>`: promuove ad amministratore un utente già registrato.
- `flask --app run seed-temi`: inserisce i 5 temi editoriali di base (se mancanti).
- `flask --app run seed-utenti`: crea 3 account di prova pronti per il test (salta quelli già presenti).
- `flask --app run seed-episodi`: popola il catalogo con 20 episodi di prova usando i file in `file_di_prova/` (salta automaticamente i titoli già presenti).

### 5. Avviare l'applicazione

```powershell
.\.venv\Scripts\python.exe run.py
```

Il server locale si apre su `http://127.0.0.1:5000`. Al primo avvio le tabelle mancanti vengono create automaticamente in `instance/difesacast.db`.

### Credenziali generate da `seed-utenti`

| Tipo | Email | Password | Username |
|---|---|---|---|
| **Admin** (`admin` / `verificato`) | `admin@difesacast.local` | `Password123!` | `admin_demo` |
| **Riservato** (`utente` / `verificato`) | `verificato@difesacast.local` | `Password123!` | `verificato_demo` |
| **Normale** (`utente` / `civile`) | `utente@difesacast.local` | `Password123!` | `utente_demo` |

### Note sul database e sulle cartelle di upload

- I file caricati (video, audio estratti e copertine) vengono salvati fuori da `app/static/` dentro `app/media/uploads/` e serviti solo previa verifica dei permessi dell'utente.
- Quando un episodio viene modificato o eliminato, `elimina_media_se_non_usato` rimuove dal disco i file non più referenziati da alcun record nel database.
- I file dimostrativi in `file_di_prova/` (`video_prova.mp4`, `audio_prova.mp3`, `copertina_prova.png`) possono essere usati sia dal comando `seed-episodi` sia manualmente nel form di caricamento admin.

## Dichiarazione uso di AI

Si dichiara che per la realizzazione del presente progetto software ci si è avvalsi dell'ausilio dei seguenti strumenti di Intelligenza Artificiale Generativa:

- **Antigravity (Google DeepMind)**: utilizzato come supporto per la stesura e rifinitura di moduli applicativi, revisione del codice, generazione iniziale della documentazione (`README.md`) (supervisionata), comandi CLI, script di seeding dimostrativo e verifica del codice.
- **OpenAI Codex**: utilizzato come supporto per attività di sviluppo, refactoring, analisi tecnica e revisione di codice.

L'architettura del software, la logica di business, la modellazione del dominio e le scelte progettuali rimangono interamente frutto dell'elaborazione originale dell'autore.

L'autore dichiara di aver effettuato personalmente la verifica funzionale e di sicurezza del codice generato, assumendosi la piena e personale responsabilità del progetto presentato.
