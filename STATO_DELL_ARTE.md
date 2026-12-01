# Stato dell'arte — Anonymizer + estensione Firefox

Ultimo aggiornamento: 2026-11-30. Documento per ripartire senza rileggere la cronologia.

## 1. Obiettivo

Anonimizzare con **regole deterministiche** i dati personali e le **categorie particolari GDPR** (art. 9 e 10) prima che arrivino ai servizi di chat AI. Architettura: business logic lato server, frontend/estensione come client.

## 2. Architettura

```text
Firefox (estensione)                         Macchina locale (127.0.0.1:3000)
 main_hook.js  (fetch/XHR/WebSocket)  ─┐     Node/Express  server/index.mjs
 isolated.js   (campo prompt + toast)  ├────>  POST /api/text/anonymize | /health | /reset
 background.js (unico client HTTP)    ─┘            │ JSON-lines stdin/stdout
                                                     v
 UI web React (file) ──> POST /api/process     Worker Python persistente (text_service.py)
                         (CLI Python per file)   HybridDetector + recognizers + PlaceholderMapper
```

- **Python** (`src/anonymizer/`): tutta la logica di detection/sostituzione. Una sola fonte di verità per CLI, UI web ed estensione.
- **Node** (`server/index.mjs`): API file (`/api/process`, upload multipart, lancia la CLI) e API testo (`/api/text/*`, worker Python persistente).
- **Estensione** (`extension/`): Manifest V3, Firefox >= 128.

## 3. Cosa è stato fatto

### Backend Python
- Recognizer PII/finanziari (già presenti): CF, PIVA, EMAIL/PEC, TELEFONO, IBAN, CARTA (Luhn), CONTO, ABI/CAB, IMPORTO, CAP/CITTA/PROVINCIA/PAESE, DATA_NASCITA, PERSONA, INDIRIZZO, ecc. (`recognizers.py`).
- **Nuovo** `special_categories.py`: SALUTE, RELIGIONE, OPINIONE_POLITICA, SINDACATO, ORIGINE_ETNICA, ORIENTAMENTO_SESSUALE, GENETICO_BIOMETRICO, GIUDIZIARIO. Lessici + pattern contestuali ("soffre di X", "iscritto alla CGIL"). Flag `DetectionConfig.enable_special_categories`. Placeholder: `[DATO_SALUTE]`, `[DATO_SINDACALE]`, ecc.
- **Nuovo** `text_service.py`: servizio testo con mapper per sessione (pseudonimi stabili `[PERSONA_1]`), offset in UTF-16 per JavaScript, sessioni in RAM con TTL 6 h e LRU 64, worker a righe JSON.
- Migliorie detection: CF con sola forma valida (checksum non valido, score 0.6); PERSONA riconosciuta accanto a un token con forma di CF o dopo saluti/etichette (ciao, sono, gentile, paziente…); saluti non inclusi nel nome.

### Server Node
- Ascolta solo su `127.0.0.1` (variabile `HOST`; prima era su tutte le interfacce).
- API testo accessibili solo all'estensione: header `X-Anonymizer-Client` + `Origin: moz-extension://`; token opzionale `ANONYMIZER_TEXT_TOKEN`.
- Testo originale mai nei log. Body JSON fino a 2 MB.

### Estensione Firefox
- **Livello richiesta** (`main_hook.js` + `lib/payload.js`, mondo MAIN): wrap di fetch/XHR/WebSocket; scorre tutte le stringhe del body (JSON, JSON annidato, urlencoded tipo `f.req` di NotebookLM, testo). Body invariato se nulla da sostituire. Salta chiavi tipo id/model/token e URL di telemetria.
- **Livello schermo** (`isolated.js`): sostituzione nel campo prompt dopo 0,7 s di pausa e prima dell'invio (Invio / pulsante). Gestisce `textarea` e `contenteditable` (ProseMirror) con un MutationObserver sul documento + paste/drop/cut.
- **Fail-closed**: se il backend non risponde l'invio è bloccato (disattivabile dal popup).
- **Popup**: stato backend, modalità (pseudonimizza/anonimizza), URL backend (solo loopback), token, interruttori globale/per sito, contatore sostituzioni, pulsante per concedere il permesso al sito.
- Siti (lista unica in `manifest.json`: host_permissions + 2 content script): ChatGPT (chatgpt.com, chat.openai.com), Claude, Microsoft Copilot (copilot.com, copilot.microsoft.com, copilot.cloud.microsoft, m365.cloud.microsoft, bing.com/chat), Google Gemini, NotebookLM, AI Studio, Perplexity, Mistral Le Chat, Grok, DeepSeek, Poe, You.com, Meta AI, Qwen, Kimi, HuggingChat, DuckDuckGo AI (duck.ai), ask-chat.ai. Tutti **non verificati su siti reali**.

### Bug trovati e corretti lungo il percorso
- Race nello stato "occupato" del campo prompt (un campo vuoto elaborato all'avvio bloccava tutto: incolla e testo successivo ignorati).
- Incolla in editor ProseMirror senza evento `input` (ora osservatore DOM).
- Permesso sul sito non concesso in Firefox con caricamento temporaneo (ora avviso + pulsante nel popup).
- Overlay "Add anything / Drop any file here" di ChatGPT bloccato dopo il blocco di un file: l'estensione ferma l'evento `drop` per analizzare il file e, se lo blocca, la pagina non sapeva che il trascinamento era finito. Ora `endDragForPage` invia `dragleave`, `dragend` e un `drop` senza file; regressione coperta in `extension/tests/e2e-firefox.mjs` (sezione 1c).
- Conflitto SINDACATO/OPINIONE_POLITICA su "iscritto alla CGIL".

## 4. Test

| Cosa | Comando | Stato |
|---|---|---|
| Python (65 test) | `$env:PYTHONPATH='src'; python -m pytest tests -q -p no:cacheprovider` | verde |
| Payload estensione (6 test) | `node --test extension/tests/payload.test.mjs` | verde |
| E2E in Firefox reale (headless, via Marionette) | avviare `npm start`, poi `node extension/tests/e2e-firefox.mjs` | verde |

L'E2E usa una pagina finta su `127.0.0.1:3112` con manifest di sviluppo in una copia temporanea (Firefox ignora le porte nei match pattern). Scenari: textarea, contenteditable senza evento `input`, regressione "campo vuoto elaborato prima", **drop di un file riservato con overlay che non deve restare bloccato** (1c), richiesta di rete, input file (riservato/pulito), upload FormData. Attende il warm-up del worker Python (primo avvio > 4,5 s). Codici di uscita: 0 ok, 1 fallito, 2 backend non raggiungibile.

Un test con ProseMirror reale è stato fatto a mano (non salvato: richiede `npm install` di prosemirror in una cartella temporanea). Il test E2E non copre i siti reali.

## 5. Come provarla dal vero

1. `npm start` (dalla root; il primo prompt dopo l'avvio è lento: il worker Python carica spaCy).
2. Firefox: `about:debugging#/runtime/this-firefox` → *Carica componente aggiuntivo temporaneo* → `extension/manifest.json`. Dopo ogni modifica: **Ricarica**.
3. Aprire il sito (sono ~26 pattern in `manifest.json`), cliccare l'icona; se compare il riquadro rosso concedere l'accesso al sito e ricaricare la pagina.
4. Provare: `Sono Mario Rossi, CF RSSMRA80A01H501U, soffro di diabete.` → `Sono [PERSONA_1], CF [CF_1], soffro di [DATO_SALUTE_1].`
5. Verificare la richiesta in F12 → Rete.
6. File: trascinare un `.txt`/`.docx` con dati personali → alert rosso, caricamento annullato e overlay del sito chiuso; un file pulito passa.

## 6. Limiti noti

- **Non verificato su siti reali**: l'incolla su claude.ai dopo l'ultimo fix, e tutto su ChatGPT, Copilot, NotebookLM, ask-chat.ai. Il WebSocket di Copilot e il formato di NotebookLM sono coperti solo da test sui payload.
- **PERSONA è euristica**: un nome a metà frase senza saluto/etichetta/titolo/CF vicino ("ho parlato con Luca Dozio ieri") può non essere riconosciuto; possibili falsi positivi su stringhe maiuscole a 2 parole.
- **Categorie speciali**: lessici curati a mano, non esaustivi; nessuna comprensione semantica (es. negazioni, "non soffre di").
- **Livello richiesta generico**: basato sul contenuto, non su schemi per sito; può toccare stringhe non-prompt (mitigato da blocklist di chiavi/URL).
- Allegati e file caricati nelle chat **non** vengono anonimizzati: per `docx pptx xlsx doc ppt xls txt md csv tsv` c'e' solo **scansione + avviso + blocco del caricamento** (`file_scanner.py`, `/api/text/scan-file`, livello file in `isolated.js` e controllo FormData in `main_hook.js`). I formati binari `doc/ppt/xls` usano estrazione di stringhe best-effort; PDF e immagini non sono coperti. Verificato con E2E in Firefox (input file + FormData); non su siti reali.
- Le risposte del modello non vengono de-anonimizzate: l'utente vede i placeholder.
- Installazione solo temporanea: per l'uso permanente serve la firma su addons.mozilla.org (anche non listata).
- `web-ext lint` non eseguito (richiede download di un pacchetto).
- `.pytest_tmp`, `pytest-cache-files-*`, `test_artifacts/` nella root sono residui dei test precedenti.

## 7. Da dove ripartire (proposte, in ordine di valore)

1. **Prova sui siti reali** e raccolta dei casi che falliscono (cosa vedi nel toast, in F12 → Console e Rete).
2. **De-anonimizzazione delle risposte** (sostituire `[PERSONA_1]` con il valore originale a video, solo localmente): il mapper è già per sessione, manca l'endpoint inverso e l'hook sul rendering.
3. **Migliorare PERSONA**: modello spaCy italiano più grande o lista di nomi/cognomi italiani come ulteriore regola deterministica.
4. **Firma e distribuzione** dell'estensione (AMO non listata) + verifica con `web-ext lint`.
5. **Allegati**: oggi solo blocco; prossimo passo = anonimizzare il file (`/api/process`) e sostituire l'allegato prima dell'upload.
6. **Test**: integrare l'E2E (anche con ProseMirror) in una pipeline; aggiungere test per le regole speciali su casi negativi (falsi positivi).
7. Pulizia dei residui di test nella root e aggiornamento del `pyproject.toml` (descrizione ancora "DOCX only").

## 8. Mappa dei file

| Percorso | Ruolo |
|---|---|
| `src/anonymizer/recognizers.py` | recognizer PII/finanziari, `build_default_recognizers` |
| `src/anonymizer/special_categories.py` | regole GDPR art. 9/10 |
| `src/anonymizer/text_service.py` | servizio testo + worker stdin/stdout (op: anonymize, reset, ping, scan_file) |
| `src/anonymizer/file_scanner.py` | scansione solo-rilevamento dei file caricati (OOXML, doc/ppt/xls best-effort, testo) |
| `src/anonymizer/config.py` | `DetectionConfig`, etichette placeholder |
| `server/index.mjs` | API Express (file + testo), gestione worker |
| `extension/manifest.json` | MV3, siti, permessi |
| `extension/background.js` | client del backend, impostazioni, badge |
| `extension/content/main_hook.js` | hook fetch/XHR/WebSocket (mondo pagina) |
| `extension/content/isolated.js` | ponte + campo prompt + toast + layer file (scelta/drop/incolla, `endDragForPage`) |
| `extension/lib/payload.js` | trasformazione dei body (testabile in Node) |
| `extension/popup/` | interfaccia del popup |
| `extension/tests/` | test payload e E2E Firefox |
| `tests/test_special_categories_and_text_service.py` | test Python di categorie speciali e servizio testo |
| `tests/test_file_scanner.py` | test Python dello scanner file |
| `STATO_DELL_ARTE.md` | questo documento |
| `README.md` | sezioni "Architettura" ed "Estensione Firefox" |

## 9. Appunti dell'ultima sessione (2026-11-30)

- Segnalato dall'utente su ChatGPT (chat temporanea): il drop di un file riservato mostrava l'alert ma lasciava l'overlay "Add anything" e il prompt bloccati. Corretto con `endDragForPage` (vedi sezione 3, bug) e coperto dall'E2E; **non riprovato su ChatGPT reale**.
- Non è un repository git: nessun versionamento locale. Valutare `git init` prima di altre modifiche grosse.
- Il test E2E e il layer file sono stati estesi anche fuori dalla sessione con l'assistente: se qualcosa non torna, partire dalla lettura di `extension/content/isolated.js` e `main_hook.js`.
