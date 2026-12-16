/*
 * Interazioni client-side: avvisi flash, salvataggi, caroselli, filtri catalogo,
 * upload admin con barra di avanzamento e player audio/video.
 */

const utenteAutenticato = document.querySelector('meta[name="user-authenticated"]')?.content === 'true';

function tokenCsrf() {
  return document.querySelector('meta[name="csrf-token"]')?.content || '';
}

// Fase di cattura (true) necessaria perché l'evento 'error' sulle immagini non fa bubbling.
document.addEventListener('error', evento => {
  const immagine = evento.target;
  if (!(immagine instanceof HTMLImageElement) || !immagine.closest('.audio-cover')) return;
  mostraMarchioAudio(immagine);
}, true);

document.addEventListener('submit', evento => {
  const modulo = evento.target.closest('form[data-conferma-azione]');
  if (!modulo) return;
  if (!window.confirm(modulo.dataset.confermaAzione)) {
    evento.preventDefault();
  }
});

function mostraMarchioAudio(immagine) {
  if (immagine.dataset.fallbackLogo) return;
  immagine.dataset.fallbackLogo = 'true';
  immagine.src = '/static/logo_difesacast.svg';
  immagine.alt = 'Difesa.cast';
  immagine.classList.add('audio-logo-fallback');
}

document.addEventListener('DOMContentLoaded', () => {
  inizializzaAvvisiFlash();
  inizializzaSalvataggi();
  inizializzaCaroselli();
  inizializzaFiltriCatalogo();
  inizializzaPlayer();
  inizializzaCaricamentoPodcast();
});

/* --- Avvisi flash --- */

function inizializzaAvvisiFlash() {
  document.addEventListener('click', evento => {
    const bottone = evento.target.closest('.flash-close');
    if (bottone) bottone.closest('.flash-message')?.remove();
  });

  document.querySelectorAll('.flash-message.flash-success').forEach(avviso => {
    window.setTimeout(() => avviso.remove(), 5000);
  });
}

function mostraAvviso(areaMessaggi, testo, tipo = 'error') {
  if (!areaMessaggi) return;

  const messaggio = document.createElement('div');
  messaggio.className = `flash-message flash-${tipo}`;

  const span = document.createElement('span');
  span.textContent = testo;

  const chiudi = document.createElement('button');
  chiudi.className = 'flash-close';
  chiudi.type = 'button';
  chiudi.setAttribute('aria-label', 'Chiudi avviso');
  chiudi.textContent = '×';

  messaggio.append(span, chiudi);
  areaMessaggi.replaceChildren(messaggio);
}

/* --- Salvataggio episodi nella raccolta personale --- */

function inizializzaSalvataggi() {
  document.addEventListener('click', evento => {
    const pulsante = evento.target.closest('[data-save-id]');
    if (!pulsante) return;

    evento.preventDefault();
    alternaEpisodioSalvato(pulsante);
  });
}

async function alternaEpisodioSalvato(pulsante) {
  if (pulsante.disabled) return;
  pulsante.disabled = true;

  try {
    const risposta = await fetch(`/api/episodi/${pulsante.dataset.saveId}/salva`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        'X-CSRFToken': tokenCsrf(),
      },
    });

    if (risposta.status === 401) {
      window.location.assign('/login');
      return;
    }

    const risultato = await risposta.json().catch(() => ({}));
    if (!risposta.ok) {
      throw new Error(risultato.errore || 'Non è stato possibile aggiornare i salvati.');
    }

    aggiornaPulsantiSalvataggio(risultato.episodio_id, risultato.salvato, risultato.totale_salvati);
  } catch (errore) {
    mostraAvviso(document.querySelector('.flash-stack'), errore.message);
    console.error(errore);
  } finally {
    pulsante.disabled = false;
  }
}

function aggiornaPulsantiSalvataggio(episodioId, salvato, totaleSalvati) {
  document.querySelectorAll(`[data-save-id="${episodioId}"]`).forEach(pulsante => {
    if (!salvato && pulsante.dataset.removeOnUnsave === 'true') {
      pulsante.closest('[data-saved-item]')?.remove();
      return;
    }

    pulsante.classList.toggle('is-saved', salvato);
    pulsante.setAttribute('aria-pressed', String(salvato));
    pulsante.textContent = salvato
      ? '✓ Salvato'
      : (pulsante.classList.contains('detail-save') ? '+ Salva episodio' : '+ Salva');
  });

  if (typeof totaleSalvati === 'number') {
    const contatore = document.getElementById('saved-count');
    const lista = document.getElementById('saved-list');
    const vuoto = document.getElementById('saved-empty');

    if (contatore) contatore.textContent = String(totaleSalvati);
    if (lista) lista.classList.toggle('hidden', totaleSalvati === 0);
    if (vuoto) vuoto.classList.toggle('hidden', totaleSalvati > 0);
  }
}

/* --- Caroselli orizzontali --- */

function inizializzaCaroselli() {
  document.addEventListener('click', evento => {
    const pulsante = evento.target.closest('[data-scroll]');
    if (!pulsante) return;

    const carosello = document.getElementById(pulsante.dataset.scroll);
    if (!carosello) return;

    const direzione = Number(pulsante.dataset.direction);
    const passo = Math.min(560, carosello.clientWidth * 0.85);
    carosello.scrollBy({ left: direzione * passo, behavior: 'smooth' });
  });
}

/* --- Filtri catalogo, paginazione e costruzione card --- */

let paginaCatalogo = 1;

function inizializzaFiltriCatalogo() {
  if (!document.getElementById('explore-grid')) return;

  const campoRicerca = document.getElementById('search-input');
  const filtroForzaArmata = document.getElementById('force-filter');
  const contenitoreTemi = document.getElementById('topic-chips');
  const pulsanteAltri = document.getElementById('load-more-button');
  let timerRicerca;

  campoRicerca?.addEventListener('input', () => {
    window.clearTimeout(timerRicerca);
    timerRicerca = window.setTimeout(() => caricaEpisodi(), 300);
  });

  filtroForzaArmata?.addEventListener('change', () => caricaEpisodi());

  contenitoreTemi?.addEventListener('click', evento => {
    const chipTema = evento.target.closest('[data-topic]');
    if (!chipTema) return;

    contenitoreTemi.querySelectorAll('[data-topic]').forEach(chip => {
      const attivo = chip === chipTema;
      chip.classList.toggle('active', attivo);
      chip.setAttribute('aria-pressed', String(attivo));
    });
    caricaEpisodi();
  });

  pulsanteAltri?.addEventListener('click', () => caricaEpisodi({ aggiungi: true }));
}

async function caricaEpisodi({ aggiungi = false } = {}) {
  const griglia = document.getElementById('explore-grid');
  if (!griglia) return;

  const sezioneCatalogo = document.getElementById('catalogo');
  const areaAltri = document.getElementById('load-more-wrap');
  const pulsanteAltri = document.getElementById('load-more-button');

  const paginaRichiesta = aggiungi ? paginaCatalogo + 1 : 1;
  const perPagina = Number(sezioneCatalogo?.dataset.perPagina) || 8;

  const parametri = new URLSearchParams({
    pagina: String(paginaRichiesta),
    per_pagina: String(perPagina),
  });
  const temaAttivo = document.querySelector('#topic-chips .chip.active')?.dataset.topic;
  const forzaArmata = document.getElementById('force-filter')?.value;
  const testoRicerca = document.getElementById('search-input')?.value.trim();

  if (temaAttivo) parametri.set('tema', temaAttivo);
  if (forzaArmata) parametri.set('forza_armata', forzaArmata);
  if (testoRicerca) parametri.set('q', testoRicerca);

  griglia.classList.add('loading');
  if (pulsanteAltri) pulsanteAltri.disabled = true;

  try {
    const risposta = await fetch(`/api/episodi?${parametri}`, {
      headers: { Accept: 'application/json' },
    });
    if (!risposta.ok) throw new Error('Non è stato possibile caricare gli episodi.');

    const { episodi, totale, ha_altri: haAltri } = await risposta.json();
    const htmlSchede = episodi.map(creaSchedaEpisodio).join('');

    if (aggiungi) {
      griglia.insertAdjacentHTML('beforeend', htmlSchede);
    } else {
      griglia.innerHTML = htmlSchede;
    }

    paginaCatalogo = paginaRichiesta;
    const mostrati = griglia.querySelectorAll('.episode-card').length;
    aggiornaConteggioRisultati(mostrati, totale);
    areaAltri?.classList.toggle('hidden', !haAltri);
  } catch (errore) {
    mostraAvviso(document.querySelector('.flash-stack'), errore.message);
    console.error(errore);
  } finally {
    griglia.classList.remove('loading');
    if (pulsanteAltri) pulsanteAltri.disabled = false;
  }
}

function aggiornaConteggioRisultati(mostrati, totale) {
  const etichetta = document.getElementById('results-count');
  const messaggioVuoto = document.getElementById('empty-results');

  if (etichetta) {
    if (totale === 1) {
      etichetta.textContent = '1 episodio';
    } else if (mostrati < totale) {
      etichetta.textContent = `Mostrati ${mostrati} di ${totale} episodi`;
    } else {
      etichetta.textContent = `${totale} episodi`;
    }
  }

  messaggioVuoto?.classList.toggle('hidden', totale > 0);
}

function creaSchedaEpisodio(episodio) {
  const idEpisodio = Number(episodio.id);
  const dataPubblicazione = episodio.data_pubblicazione
    ? episodio.data_pubblicazione.split('-').reverse().join('.')
    : '';

  const tagTemi = (episodio.temi || [])
    .slice(0, 2)
    .map(tema => `<span>${proteggiTestoHtml(tema.nome)}</span>`)
    .join('');

  const copertina = creaCopertina(episodio);
  const pulsanteSalva = creaPulsanteSalva(episodio);
  const tipoMedia = episodio.riservato
    ? 'CONTENUTO RISERVATO'
    : (episodio.tracce_video?.length ? 'VIDEO + AUDIO' : 'AUDIO');
  const badgeRiservato = episodio.riservato ? 'badge-riservato' : '';

  return `
    <article class="episode-card" data-episode-id="${idEpisodio}">
      <a class="cover-link" href="/episodio/${idEpisodio}">
        <div class="cover-art ${episodio.copertina_url ? '' : 'cover-placeholder'}">
          ${copertina}
          <span class="media-badge ${badgeRiservato}">${tipoMedia}</span>
          <span class="play-overlay" aria-hidden="true">▶</span>
        </div>
      </a>
      <div class="card-body">
        <div class="card-meta">
          <span>${proteggiTestoHtml(episodio.forza_armata || 'Approfondimento')}</span>
          <span>${dataPubblicazione}</span>
          ${episodio.durata_minuti ? `<span>${Number(episodio.durata_minuti)} min</span>` : ''}
        </div>
        <h3><a href="/episodio/${idEpisodio}">${proteggiTestoHtml(episodio.titolo)}</a></h3>
        <div class="card-bottom">
          <div class="card-tags">${tagTemi}</div>
          <span class="views">◉ ${Number(episodio.visualizzazioni).toLocaleString('it-IT')}</span>
        </div>
        ${pulsanteSalva}
      </div>
    </article>`;
}

function creaCopertina(episodio) {
  if (episodio.copertina_url) {
    const url = proteggiTestoHtml(episodio.copertina_url);
    const titolo = proteggiTestoHtml(episodio.titolo);
    return `<img src="${url}" alt="Copertina: ${titolo}">`;
  }

  return `
    <div class="cover-texture"></div>
    <span class="cover-title">${proteggiTestoHtml(episodio.titolo)}</span>
    <img class="cover-stamp-logo" src="/static/logo_difesacast.svg" alt="">`;
}

function creaPulsanteSalva(episodio) {
  if (!utenteAutenticato) return '<a class="save-button" href="/login">Accedi per salvare</a>';

  const idEpisodio = Number(episodio.id);
  const salvato = Boolean(episodio.salvato);
  const classeSalvato = salvato ? 'is-saved' : '';
  const testo = salvato ? '✓ Salvato' : '+ Salva';
  return `<button class="save-button ${classeSalvato}" data-save-id="${idEpisodio}" aria-pressed="${salvato}" type="button">${testo}</button>`;
}

// Escaping HTML contro XSS per i testi inseriti tramite template string / innerHTML.
function proteggiTestoHtml(testo) {
  const caratteriHtml = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  return String(testo ?? '').replace(/[&<>"']/g, carattere => caratteriHtml[carattere]);
}

/* --- Upload podcast admin con barra di avanzamento --- */

// Usa XMLHttpRequest (anziché fetch) per esporre upload.progress in tempo reale.
function inizializzaCaricamentoPodcast() {
  const modulo = document.getElementById('modulo-carica-episodio');
  if (!modulo) return;

  const areaAvanzamento = document.getElementById('avanzamento-caricamento');
  const barra = document.getElementById('barra-caricamento');
  const percentuale = document.getElementById('percentuale-caricamento');
  const stato = document.getElementById('stato-caricamento');
  const areaMessaggi = document.querySelector('.flash-stack');
  const pulsante = modulo.querySelector('button[type="submit"]');

  modulo.addEventListener('submit', evento => {
    evento.preventDefault();

    const fileSelezionato = Array.from(modulo.querySelectorAll('input[type="file"]'))
      .some(input => input.files && input.files.length > 0);

    areaAvanzamento.hidden = false;
    barra.value = 0;
    percentuale.textContent = '0%';
    stato.textContent = fileSelezionato ? 'Caricamento dei file…' : 'Salvataggio delle modifiche…';
    pulsante.disabled = true;

    const richiesta = new XMLHttpRequest();
    richiesta.open('POST', modulo.action || window.location.href);
    richiesta.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
    richiesta.setRequestHeader('X-CSRFToken', tokenCsrf());

    richiesta.upload.addEventListener('progress', eventoProgresso => {
      if (!eventoProgresso.lengthComputable) return;
      const valore = Math.round((eventoProgresso.loaded / eventoProgresso.total) * 100);
      barra.value = valore;
      percentuale.textContent = `${valore}%`;
    });

    richiesta.upload.addEventListener('load', () => {
      barra.value = 100;
      percentuale.textContent = '100%';
      stato.textContent = fileSelezionato
        ? 'File ricevuto. Elaborazione audio e metadati…'
        : 'Salvataggio delle modifiche…';
    });

    richiesta.addEventListener('load', () => {
      let risposta;
      try {
        risposta = JSON.parse(richiesta.responseText);
      } catch {
        risposta = { ok: false, errore: 'Risposta non valida dal server. Controlla che il file non superi 2 GB.' };
      }

      if (richiesta.status >= 200 && richiesta.status < 300 && risposta.ok) {
        stato.textContent = 'Salvataggio completato.';
        window.location.assign(risposta.redirect);
        return;
      }

      mostraAvviso(areaMessaggi, risposta.errore || 'Non è stato possibile salvare l\'episodio.');
      stato.textContent = 'Operazione non riuscita.';
      pulsante.disabled = false;
    });

    richiesta.addEventListener('error', () => {
      mostraAvviso(areaMessaggi, 'Connessione interrotta durante il caricamento. Riprova.');
      stato.textContent = 'Caricamento interrotto.';
      pulsante.disabled = false;
    });

    richiesta.addEventListener('abort', () => {
      mostraAvviso(areaMessaggi, 'Caricamento annullato.');
      stato.textContent = 'Caricamento annullato.';
      pulsante.disabled = false;
    });

    richiesta.send(new FormData(modulo));
  });
}

/* --- Aggiornamento visualizzazioni al ritorno dalla bfcache --- */

window.addEventListener('pageshow', evento => {
  if (evento.persisted) aggiornaVisualizzazioniCatalogo();
});

async function aggiornaVisualizzazioniCatalogo() {
  if (!document.querySelector('.episode-card')) return;

  const risposta = await fetch('/api/episodi', { headers: { Accept: 'application/json' } });
  if (!risposta.ok) return;

  const { episodi } = await risposta.json();
  const mappaVis = new Map(episodi.map(ep => [String(ep.id), ep.visualizzazioni]));

  document.querySelectorAll('.episode-card').forEach(scheda => {
    const vis = mappaVis.get(scheda.dataset.episodeId);
    const contatore = scheda.querySelector('.views');
    if (vis !== undefined && contatore) {
      contatore.textContent = `◉ ${Number(vis).toLocaleString('it-IT')}`;
    }
  });
}

/* --- Player audio/video e salvataggio progresso --- */

function inizializzaPlayer() {
  document.querySelectorAll('.audio-cover img').forEach(immagine => {
    if (immagine.complete && immagine.naturalWidth === 0) {
      mostraMarchioAudio(immagine);
    }
  });

  const media = document.getElementById('media-player');
  if (!media) return;

  collegaSalvataggioProgresso(media, { applicaRipresa: true });
  collegaSelettoreVelocita();
  collegaSelettoreRisoluzione(media);
  collegaPassaggioAdAudio(media);

  // Salva in uscita solo se l'utente ha effettivamente interagito col player.
  if (utenteAutenticato) {
    window.addEventListener('pagehide', () => {
      const attivo = document.getElementById('media-player');
      if (attivo?.dataset.interagito === 'true') {
        inviaProgresso(attivo, episodioDavveroCompletato(attivo));
      }
    });
  }
}

function ripristinaStatoMedia(media, posizione, velocita, inRiproduzione) {
  const applica = () => {
    media.currentTime = Math.min(posizione, media.duration || posizione);
    media.playbackRate = velocita;
    if (inRiproduzione) media.play().catch(() => {});
  };

  if (media.readyState >= 1) {
    applica();
  } else {
    media.addEventListener('loadedmetadata', applica, { once: true });
  }
}

function collegaSelettoreRisoluzione(media) {
  const selettore = document.getElementById('resolution-select');
  selettore?.addEventListener('change', () => {
    const posizione = media.currentTime;
    const inRiproduzione = !media.paused;
    const velocita = media.playbackRate;

    media.src = selettore.value;
    media.load();
    ripristinaStatoMedia(media, posizione, velocita, inRiproduzione);
  });
}

function collegaSelettoreVelocita() {
  const selettore = document.getElementById('speed-select');
  selettore?.addEventListener('change', () => {
    const media = document.getElementById('media-player');
    if (media) media.playbackRate = Number(selettore.value);
  });
}

function collegaPassaggioAdAudio(videoOriginale) {
  const pulsante = document.getElementById('audio-toggle');
  if (!pulsante || videoOriginale.tagName !== 'VIDEO') return;

  const guscioPlayer = document.getElementById('player-shell');
  const etichettaPulsante = pulsante.querySelector('span');
  let schedaAudio = null;
  let playerAudio = null;

  pulsante.addEventListener('click', () => {
    const inModalitaAudio = pulsante.dataset.mode === 'audio';

    if (!inModalitaAudio) {
      const posizione = videoOriginale.currentTime;
      const inRiproduzione = !videoOriginale.paused;
      const velocita = videoOriginale.playbackRate;
      videoOriginale.pause();

      if (!schedaAudio) {
        ({ schedaAudio, playerAudio } = creaStageAudio(videoOriginale, pulsante.dataset.audioUrl));
        collegaSalvataggioProgresso(playerAudio, { applicaRipresa: false });
      }
      if (videoOriginale.dataset.interagito === 'true') {
        playerAudio.dataset.interagito = 'true';
      }

      if (document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
      }

      videoOriginale.replaceWith(schedaAudio);
      guscioPlayer?.classList.add('solo-audio');
      pulsante.dataset.mode = 'audio';
      pulsante.setAttribute('aria-pressed', 'true');
      if (etichettaPulsante) etichettaPulsante.textContent = 'Torna al video';

      ripristinaStatoMedia(playerAudio, posizione, velocita, inRiproduzione);
    } else {
      const posizione = playerAudio.currentTime;
      const inRiproduzione = !playerAudio.paused;
      const velocita = playerAudio.playbackRate;
      playerAudio.pause();
      if (playerAudio.dataset.interagito === 'true') {
        videoOriginale.dataset.interagito = 'true';
      }

      schedaAudio.replaceWith(videoOriginale);
      guscioPlayer?.classList.remove('solo-audio');
      pulsante.dataset.mode = 'video';
      pulsante.setAttribute('aria-pressed', 'false');
      if (etichettaPulsante) etichettaPulsante.textContent = 'Passa a solo audio';

      ripristinaStatoMedia(videoOriginale, posizione, velocita, inRiproduzione);
    }
  });
}

function creaStageAudio(videoOriginale, urlAudio) {
  const playerAudio = document.createElement('audio');
  playerAudio.id = 'media-player';
  playerAudio.controls = true;
  playerAudio.preload = 'metadata';
  playerAudio.src = urlAudio;

  ['episodeId', 'episodeDuration'].forEach(proprieta => {
    playerAudio.dataset[proprieta] = videoOriginale.dataset[proprieta] || '';
  });

  const copertina = document.createElement('div');
  copertina.className = 'audio-cover';
  const immagine = document.createElement('img');
  if (videoOriginale.poster) {
    immagine.src = videoOriginale.poster;
    immagine.alt = `Copertina: ${videoOriginale.dataset.episodeTitle}`;
  } else {
    mostraMarchioAudio(immagine);
  }
  copertina.append(immagine);

  const informazioni = document.createElement('div');
  informazioni.className = 'audio-info';
  const titolo = document.createElement('h2');
  titolo.textContent = videoOriginale.dataset.episodeTitle || '';
  informazioni.append(titolo);

  const schedaAudio = document.createElement('div');
  schedaAudio.className = 'audio-stage';
  schedaAudio.append(copertina, informazioni, playerAudio);

  return { schedaAudio, playerAudio };
}

// Sottrae 60s prima della soglia 80% per compensare l'arrotondamento per eccesso (math.ceil) lato server.
function episodioDavveroCompletato(media) {
  const durataAttesa = Number(media.dataset.episodeDuration || 0);
  const durataMedia = media.duration;
  const minimoAtteso = Math.max(0, durataAttesa - 60) * 0.8;
  const durataCompatibile = !durataAttesa || !Number.isFinite(durataMedia)
    || durataMedia >= minimoAtteso;
  return media.ended && durataCompatibile;
}

function inviaProgresso(media, completato = false) {
  if (!utenteAutenticato || !Number.isFinite(media.currentTime)) return;

  fetch(`/api/episodi/${media.dataset.episodeId}/progresso`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': tokenCsrf(),
    },
    body: JSON.stringify({ posizione_secondi: media.currentTime, completato }),
    keepalive: true,
  }).catch(errore => console.error('Impossibile salvare il progresso', errore));
}

function collegaSalvataggioProgresso(media, { applicaRipresa = true } = {}) {
  if (!utenteAutenticato) return;

  let ultimoTempoSalvato = 0;
  let ripresaDaApplicare = applicaRipresa
    && Number(media.dataset.resumeSeconds || 0) > 1
    && media.dataset.resumeCompleted !== 'true';
  let ripresaInCorso = false;

  const applicaPosizioneIniziale = () => {
    if (!ripresaDaApplicare) return;
    const posizionePrecedente = Number(media.dataset.resumeSeconds);
    ripresaDaApplicare = false;
    ripresaInCorso = true;
    media.currentTime = Math.min(posizionePrecedente, media.duration || posizionePrecedente);
    ultimoTempoSalvato = media.currentTime;
  };
  if (media.readyState >= 1) {
    applicaPosizioneIniziale();
  } else {
    media.addEventListener('loadedmetadata', applicaPosizioneIniziale, { once: true });
  }

  media.addEventListener('play', () => {
    media.dataset.interagito = 'true';
  });
  media.addEventListener('seeked', () => {
    if (ripresaInCorso) {
      ripresaInCorso = false;
      return;
    }
    media.dataset.interagito = 'true';
  });

  media.addEventListener('timeupdate', () => {
    if (Math.abs(media.currentTime - ultimoTempoSalvato) >= 3) {
      ultimoTempoSalvato = media.currentTime;
      inviaProgresso(media, false);
    }
  });

  media.addEventListener('pause', () => {
    ultimoTempoSalvato = media.currentTime;
    inviaProgresso(media, episodioDavveroCompletato(media));
  });
  media.addEventListener('ended', () => {
    ultimoTempoSalvato = media.currentTime;
    inviaProgresso(media, episodioDavveroCompletato(media));
  });
}
