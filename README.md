# anonymizer

CLI Python per anonimizzare file `DOCX`, `TXT`, `CSV`, `XLSX` e `PPTX` in italiano, con conversione opzionale in PDF per i soli `DOCX`.

Il tool legge il file di input, analizza il testo accessibile, sostituisce i dati sensibili con tag canonici o pseudonimi coerenti, salva un nuovo file dello stesso tipo e produce opzionalmente un report JSON senza PII in chiaro.

## Quick Start

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e .[dev]
```

In alternativa, puoi installare le dipendenze Python dal file `requirements.txt`:

```bash
pip install -r requirements.txt
```

Esecuzione dalla root della repo:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\mio_file.docx --output output\mio_file_anon.docx --report output\mio_file_report.json --mode pseudonymize
```

Se il pacchetto e' installato in editable mode, puoi usare anche:

```powershell
anonymizer input\mio_file.docx --output output\mio_file_anon.docx --report output\mio_file_report.json --mode pseudonymize
```

Con conversione PDF:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\mio_file.docx --output output\mio_file_anon.docx --report output\mio_file_report.json --mode pseudonymize --to-pdf --pdf-output-dir output
```

Nota: l'opzione `--to-pdf` e la directory `--pdf-output-dir` sono disponibili solo per file di input `DOCX`.

Esempio file testuale:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\dati.txt --output output\dati_anon.txt --report output\dati_report.json --mode pseudonymize
```

Esempio file CSV:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\dati.csv --output output\dati_anon.csv --report output\dati_report.json --mode pseudonymize
```

Esempio file Excel:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\dati.xlsx --output output\dati_anon.xlsx --report output\dati_report.json --mode pseudonymize
```

Esempio file PowerPoint:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\presentazione.pptx --output output\presentazione_anon.pptx --report output\presentazione_report.json --mode pseudonymize
```

## Guida Rapida Per Utenti Non Tecnici

Se vuoi usare il tool senza entrare troppo nei dettagli tecnici, il flusso minimo e' questo:

1. Metti il file originale dentro la cartella `input`.
2. Apri PowerShell nella cartella del progetto.
3. Esegui il comando adatto al tipo di file.
4. Troverai il file anonimizzato nella cartella `output`.
5. Se vuoi controllare cosa e' stato rilevato, apri anche il file `report.json` generato nella stessa cartella.

Esempi pronti:

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\documento.docx --output output\documento_anon.docx --report output\documento_report.json --mode pseudonymize
```

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\elenco.csv --output output\elenco_anon.csv --report output\elenco_report.json --mode pseudonymize
```

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\cartella.xlsx --output output\cartella_anon.xlsx --report output\cartella_report.json --mode pseudonymize
```

```powershell
$env:PYTHONPATH='src'; python -m anonymizer input\slide.pptx --output output\slide_anon.pptx --report output\slide_report.json --mode pseudonymize
```

In pratica, devi cambiare solo:

- il nome del file dentro `input\...`
- il nome del file di output dentro `output\...`
- l'estensione, che deve restare la stessa del file originale

Differenza rapida tra le due modalita':

- `--mode anonymize`: sostituisce i dati con tag generici come `[EMAIL]` o `[PERSONA]`
- `--mode pseudonymize`: sostituisce i dati con tag progressivi come `[EMAIL_1]` o `[PERSONA_3]`

Quando usare `pseudonymize`:

- se vuoi capire quando lo stesso nome o la stessa email ricompare piu' volte nel documento

Quando usare `anonymize`:

- se vuoi una versione piu' neutra possibile, senza distinguere un'occorrenza dall'altra

Attenzioni pratiche:

- lavora sempre su una copia del file originale
- per i `docx`, puoi anche chiedere il PDF finale con `--to-pdf`, ma serve Microsoft Word installato su Windows
- per `xlsx` e `pptx`, alcuni contenuti complessi come grafici, SmartArt, macro o oggetti incorporati non vengono anonimizzati in questa versione
- il report JSON non contiene i dati originali in chiaro: salva solo hash e informazioni di servizio

## Highlights

- detection ibrida con recognizer regex forti, recognizer custom in stile Presidio e filtri anti-falsi-positivi di dominio
- supporto iniziale per dati anagrafici e finanziari: `CF`, `PIVA`, `EMAIL`, `PEC`, `TELEFONO`, `IBAN`, `CONTO`, `ABI`, `CAB`, `CARTA`, `SCADENZA_CARTA`, `CVV`, `IMPORTO`, `TRANSAZIONE`, `PAGAMENTO_REF`, `CLIENT_ID`, `BENEFICIARIO`, `CAP`, `CITTA`, `PROVINCIA`, `PAESE`, `DATA_NASCITA`, `PERSONA`, `INDIRIZZO`
- modalita' `anonymize` e `pseudonymize`
- supporto a `docx`, `txt`, `csv`, `xlsx` e `pptx`
- preservazione best effort del formatting per paragrafi Word e testo PowerPoint basato su run
- report JSON senza PII in chiaro, con hash SHA-256 dei valori rilevati
- conversione opzionale in PDF via Microsoft Word su Windows con `docx2pdf`

## Formati Supportati

| Formato | Supporto attuale |
|---|---|
| `docx` | body, tabelle, header, footer, con sostituzione best effort sui run |
| `txt` | intero contenuto del file |
| `csv` | celle testuali, preservando il dialetto CSV quando possibile |
| `xlsx` | celle testuali e commenti delle celle |
| `pptx` | textbox, placeholder testuali e celle tabellari |

## Struttura

```text
.
|-- pyproject.toml
|-- README.md
|-- src/
|   `-- anonymizer/
|       |-- __init__.py
|       |-- __main__.py
|       |-- cli.py
|       |-- config.py
|       |-- csv_processor.py
|       |-- detection.py
|       |-- docx_processor.py
|       |-- io.py
|       |-- models.py
|       |-- pdf_converter.py
|       |-- pptx_processor.py
|       |-- processors.py
|       |-- recognizers.py
|       |-- replacement.py
|       |-- reporting.py
|       |-- text_processor.py
|       `-- xlsx_processor.py
`-- tests/
    |-- test_cli.py
    |-- test_csv_processor.py
    |-- test_docx_processor.py
    |-- test_pptx_processor.py
    |-- test_recognizers.py
    |-- test_replacement.py
    |-- test_text_processor.py
    `-- test_xlsx_processor.py
```

## Installazione

```bash
pip install -e .[dev]
```

Alternativa con file requisiti Python:

```bash
pip install -r requirements.txt
```

Se vuoi anche il riconoscimento nomi con `spaCy`, installa poi:

```bash
pip install spacy>=3.7
python -m spacy download it_core_news_sm
```

## Interfaccia Web Standard

Il progetto ora puo' essere esposto anche come applicazione web standard con:

- frontend `React` + JavaScript ES modules
- backend `Node.js` + `Express`
- business logic di anonimizzazione riusata dal codice Python esistente

L'architettura evita runtime o framework proprietari: il backend web riceve il file, lo valida, invoca il motore Python locale e poi rende disponibile il download del risultato.

### Requisiti

- `Node.js` 18 o superiore
- `Python` 3.11 o superiore
- dipendenze Python del progetto installate

### Avvio

Installa le dipendenze Node:

```bash
npm install
```

Avvia l'app web dalla root del progetto:

```bash
npm start
```

Per sviluppo backend con reload automatico:

```bash
npm run dev
```

L'applicazione web sara' disponibile su `http://localhost:3000`.

### Configurazione utile

- `PORT`: porta HTTP del server Express
- `PYTHON_BIN`: eseguibile Python da usare per invocare il motore di anonimizzazione

Esempio:

```powershell
$env:PYTHON_BIN='python'
$env:PORT='3000'
npm start
```

### Flusso Web

1. L'utente seleziona un file locale dal browser.
2. Il frontend invia il file al backend con upload multipart.
3. Il backend accetta solo `docx`, `xlsx`, `pptx`, `txt`, `csv` fino a `20 MB`.
4. Il backend richiama `python -m anonymizer ...` usando la business logic esistente.
5. A fine elaborazione il frontend mostra il riepilogo e il link per scaricare il file anonimizzato.

## Architettura

```text
 Browser (Firefox)                                   Macchina locale
+------------------------------------+      +--------------------------------------------+
| Estensione "Prompt Anonymizer"     |      | Backend Node/Express (server/index.mjs)    |
|  - main_hook.js  (fetch/XHR/WS)    | HTTP |  POST /api/text/anonymize   (testo)        |
|  - isolated.js   (composer + UI)   |----->|  POST /api/process          (file)             |
|  - background.js (unico client)    |127.0.|        |                                       |
+------------------------------------+ 0.1  |        v  JSON-lines su stdin/stdout       |
                                            |  Worker Python persistente (text_service)  |
 UI web React (public/, client/)  --------->|  HybridDetector + recognizers + mapper     |
                                            +--------------------------------------------+
```

- **Business logic** (solo Python, deterministica): `recognizers.py` (PII/finanziari) e `special_categories.py`
  (categorie particolari GDPR art. 9 e art. 10). Nessun ML obbligatorio: stesso input -> stesso output.
- **Backend web**: Node espone le API; per i file lancia la CLI Python, per il testo usa un worker Python
  persistente (carica i modelli una volta e mantiene i pseudonimi coerenti per sessione).
- **Frontend**: UI React per i file e, per le chat AI, l'estensione Firefox.

### Categorie particolari GDPR (`special_categories.py`)

| Entita' | Placeholder | Base giuridica |
|---|---|---|
| `SALUTE` | `[DATO_SALUTE]` | art. 9 (salute, invalidita', gravidanza, diagnosi, "soffre di ...") |
| `RELIGIONE` | `[DATO_RELIGIONE]` | art. 9 (convinzioni religiose/filosofiche) |
| `OPINIONE_POLITICA` | `[DATO_POLITICO]` | art. 9 (partiti, "iscritto al ...") |
| `SINDACATO` | `[DATO_SINDACALE]` | art. 9 (CGIL, CISL, UIL, ...) |
| `ORIGINE_ETNICA` | `[DATO_ETNICO]` | art. 9 (origine razziale/etnica) |
| `ORIENTAMENTO_SESSUALE` | `[DATO_SESSUALE]` | art. 9 (vita/orientamento sessuale) |
| `GENETICO_BIOMETRICO` | `[DATO_GENETICO]` | art. 9 (DNA, impronte, riconoscimento facciale) |
| `GIUDIZIARIO` | `[DATO_GIUDIZIARIO]` | art. 10 (condanne, reati, casellario) |

Sono lessici e pattern contestuali curati a mano: coprono i casi tipici ma non sono esaustivi. Si disattivano con
`DetectionConfig.enable_special_categories = False`.

## Estensione Firefox (`extension/`)

Intercetta i prompt verso le principali chat AI da browser (ChatGPT, Claude, Copilot, Gemini, NotebookLM, AI Studio,
Perplexity, Mistral, Grok, DeepSeek, Poe, You.com, Meta AI, Qwen, Kimi, HuggingChat, DuckDuckGo AI, ask-chat.ai; elenco
in `extension/manifest.json`) e sostituisce i dati rilevati dal backend
**sia a video sia nella richiesta di rete**:

1. **A video**: dopo ~0,7 s di pausa nella digitazione (e comunque prima dell'invio con Invio / pulsante di invio)
   il testo del campo prompt viene sostituito con i placeholder.
2. **In request**: `main_hook.js` (mondo pagina) avvolge `fetch`, `XMLHttpRequest` e `WebSocket.send`; scorre tutte le
   stringhe del body (JSON, JSON annidato, `x-www-form-urlencoded` tipo `f.req` di Google, testo) e le fa passare dal
   backend. Se nulla viene sostituito il body non viene toccato.
3. **Fail-closed**: se il backend non risponde l'invio viene bloccato (disattivabile dal popup).

Installazione (sviluppo): avvia il backend (`npm start`), poi in Firefox apri `about:debugging#/runtime/this-firefox`
-> "Carica componente aggiuntivo temporaneo" -> seleziona `extension/manifest.json`. Richiede Firefox >= 128.
Per usarla in modo permanente va firmata (AMO, anche come "non listata").

Privacy e sicurezza:

- il backend ascolta solo su `127.0.0.1` (variabile `HOST` per cambiarlo) e le API `/api/text/*` accettano solo richieste
  dell'estensione (header `X-Anonymizer-Client` + `Origin: moz-extension://`); token opzionale con
  `ANONYMIZER_TEXT_TOKEN`;
- l'estensione rifiuta backend non loopback; il testo originale non viene mai loggato ne' salvato (solo in RAM nel
  worker, con scadenza di sessione di 6 ore);
- limiti noti: i formati di rete dei siti cambiano e non sono documentati, quindi il livello "in request" e' generico
  (basato sul contenuto, non su schemi per sito); `PERSONA` e' euristico e puo' dare falsi positivi/negativi; i file
  caricati non vengono ancora anonimizzati (vedi sotto: per ora solo avviso e blocco).

### Controllo dei file caricati (solo avviso + blocco)

I documenti scelti, trascinati o incollati nella pagina (`docx pptx xlsx doc ppt xls txt md csv tsv`) vengono letti
dall'estensione e inviati a `POST /api/text/scan-file` (body binario, header `X-Anonymizer-Filename`). Il backend
(`src/anonymizer/file_scanner.py`) estrae il testo (corpo, tabelle, intestazioni/pie', commenti, note, celle per riga,
caselle di testo; per i formati binari `doc/ppt/xls` estrazione best-effort delle stringhe) e applica lo stesso
`HybridDetector` dei prompt. Risposta: solo conteggi per tipo di entita', mai i valori.

Se trova dati confidenziali l'estensione **annulla il caricamento** (svuota l'input / blocca l'evento di drop o
incolla / rifiuta la richiesta `fetch`/`XHR` con `FormData` o `File`) e mostra un avviso rosso con i tipi trovati.
Sono bloccati anche i file non analizzabili (cifrati, corrotti, troppo grandi) quando "Blocca se il backend non
risponde" e' attivo. Interruttore dedicato nel popup. Nessuna riscrittura del file in questa fase.

Se un file viene bloccato durante un drag&drop l'estensione notifica alla pagina la fine del trascinamento
(`dragleave`, `dragend` e un `drop` senza file), cosi' l'overlay "trascina qui i file" del sito non resta aperto.

### Test dell'estensione

- Python: `python -m pytest tests -q -p no:cacheprovider` (con `PYTHONPATH=src`).
- Logica dei payload: `node --test extension/tests/payload.test.mjs`.
- End-to-end in Firefox reale (headless, via Marionette, nessuna dipendenza extra): avvia il backend con `npm start`, poi
  `node extension/tests/e2e-firefox.mjs` (`FIREFOX_BIN` e `BACKEND_URL` per personalizzare). Usa una pagina finta e una
  copia temporanea dell'estensione; non tocca i siti reali.

Stato corrente, limiti noti e prossimi passi: vedi [STATO_DELL_ARTE.md](STATO_DELL_ARTE.md).

## Test Del Solo Backend Python

Se vuoi provare solo le logiche backend senza avviare l'interfaccia web:

```powershell
$env:PYTHONPATH='src'
python -m anonymizer input\mio_file.docx --output output\mio_file_anon.docx --report output\mio_file_report.json --mode pseudonymize
```

Puoi usare lo stesso schema anche per `txt`, `csv`, `xlsx` e `pptx`, mantenendo la stessa estensione tra input e output.

Per eseguire i test automatici principali:

```powershell
$env:PYTHONPATH='src'
python -m pytest tests -q
```

Dipendenze incluse nel package:

- `python-docx` per `docx`
- `openpyxl` per `xlsx`
- `python-pptx` per `pptx`
- `presidio-analyzer` e `presidio-anonymizer` per detection e sostituzione
- `docx2pdf` per la conversione PDF dei `docx`

Per la conversione PDF su Windows serve Microsoft Word installato. Il progetto usa `docx2pdf`.

Dipendenze opzionali per il riconoscimento nomi con NLP:

```bash
pip install -e .[dev,nlp]
python -m spacy download it_core_news_sm
```

Quando `spaCy` e `it_core_news_sm` sono disponibili, il progetto abilita automaticamente un recognizer reale per `PERSONA`. In loro assenza continua a funzionare con il recognizer euristico gia' presente.

## Uso CLI

```bash
python -m anonymizer input.docx --output output.docx --report report.json --mode pseudonymize --to-pdf
```

| Argomento | Descrizione |
|---|---|
| `input` | File sorgente `.docx`, `.txt`, `.csv`, `.xlsx` o `.pptx` |
| `--output` | Percorso del file anonimizzato con la stessa estensione dell'input |
| `--report` | Percorso JSON opzionale |
| `--mode` | `anonymize` oppure `pseudonymize` |
| `--to-pdf` | Converte in PDF il DOCX gia' anonimizzato |
| `--pdf-output-dir` | Directory di output del PDF per il caso DOCX |
| `--preserve-format-best-effort` | Abilita/disabilita la sostituzione run-by-run |
| `--verbose` | Logging dettagliato |

Vincoli CLI:

- l'output deve avere la stessa estensione dell'input
- `--to-pdf` e `--pdf-output-dir` sono validi solo per input `docx`

## Entita' supportate

| Entita' | Strategia |
|---|---|
| `CF` | Regex + validazione checksum |
| `PIVA` | Regex + validazione checksum |
| `EMAIL` | Regex |
| `PEC` | Regex + classificazione dominio/contesto |
| `TELEFONO` | Regex + validazione formati italiani |
| `IBAN` | Regex Italia + regex generica internazionale configurabile, con validazione mod-97 |
| `CONTO` | Regex contestuale su conto corrente / account |
| `ABI` | Regex contestuale su label bancarie |
| `CAB` | Regex contestuale su label bancarie |
| `CARTA` | Regex + validazione Luhn |
| `SCADENZA_CARTA` | Data `MM/YY` o `MM/YYYY` solo con contesto carta plausibile |
| `CVV` | Solo con contesto forte tipo `cvv`, `cvc`, `security code` |
| `IMPORTO` | Importi in euro configurabili |
| `TRANSAZIONE` | CRO / TRN / transaction id / id operazione |
| `PAGAMENTO_REF` | Riferimenti pagamento / payment reference |
| `CLIENT_ID` | Codice cliente / rapporto con label contestuale |
| `BENEFICIARIO` | Beneficiario / intestatario / account holder con regole contestuali |
| `CAP` | Contesto postale |
| `CITTA` | Pattern postali italiani, ad esempio dopo CAP |
| `PROVINCIA` | Sigle di provincia tra parentesi, ad esempio `(LC)` |
| `PAESE` | Chiusura di blocchi geografici, ad esempio `Italy`/`Italia` |
| `DATA_NASCITA` | Date comuni con contesto di nascita |
| `PERSONA` | spaCy italiano se disponibile + fallback euristico + filtri anti-falsi-positivi |
| `INDIRIZZO` | Euristica su toponimi stradali italiani |

## Modalita' di anonimizzazione

### `anonymize`

```text
mario.rossi@email.it -> [EMAIL]
RSSMRA80A01H501U -> [CF]
```

### `pseudonymize`

```text
Mario Rossi -> [PERSONA_1]
Mario Rossi -> [PERSONA_1]
Luca Bianchi -> [PERSONA_2]
```

## Preservazione formato DOCX

La sostituzione perfetta run-by-run in Word non e' sempre possibile. Il progetto implementa un approccio `best effort`:

- le detection vengono eseguite sul testo completo del paragrafo
- le sostituzioni vengono poi applicate ai `runs` in ordine inverso per ridurre l'impatto sul formatting
- il formato del primo run coinvolto nella sostituzione viene normalmente preservato meglio degli altri

Limiti noti:

- textbox, shape, SmartArt, WordArt, commenti, campi complessi e alcuni contenuti embedded non sono gestiti in modo affidabile da `python-docx`
- il codice rileva la presenza probabile di textbox/shape nel XML e la segnala nel log/report come warning
- link, revisioni tracked changes e contenuti OLE possono perdere coerenza di formattazione se il testo anonimizzato modifica molto la lunghezza dei runs

## Preservazione formato PPTX

Anche su PowerPoint la sostituzione perfetta run-by-run non e' sempre garantita. Il processor applica una strategia best effort e contiene una correzione specifica per paragrafi con caratteri invisibili iniziali non rappresentati nei run, caso comune in alcuni placeholder o layout.

Limiti noti:

- note relatore, SmartArt, grafici, media embedded e metadati della presentazione non vengono anonimizzati in questa versione
- la resa tipografica puo' cambiare se la sostituzione coinvolge piu' run o contenuti con control character interni

## Preservazione formato XLSX

Per i file Excel vengono anonimizzate le sole celle testuali e i commenti di cella.

Limiti noti:

- formule, grafici, macro, pivot, oggetti embedded e metadati workbook non vengono alterati
- celle con valori non stringa non vengono reinterpretate come testo

## Conversione PDF

La conversione PDF e' opzionale e avviene solo dopo il salvataggio del DOCX anonimizzato.

Su Windows il tool usa `docx2pdf`, che a sua volta pilota Microsoft Word installato localmente.

Se `docx2pdf` non e' installato o Word non e' disponibile/correttamente registrato, il tool non fallisce sull'anonimizzazione del DOCX: registra l'errore nel report e lo espone chiaramente in CLI/logging.

## Report JSON

Il report include:

- file input/output
- timestamp di esecuzione
- modalita' usata
- conteggi per categoria
- lista match trovati con hash dei valori
- lista sostituzioni effettuate
- warning e elementi non processati
- stato conversione PDF

Per privacy-by-design, i valori originali non vengono scritti nel report. Viene salvato solo un hash SHA-256.

## Test

```bash
python -m pytest
```

Nel sandbox Windows usato durante lo sviluppo di questa repo, la variante stabile e':

```bash
python -m pytest -p no:cacheprovider
```

I test coprono:

- regex e validatori principali
- mapping dei placeholder
- sostituzione base in paragrafi DOCX
- sostituzione base in file TXT e celle CSV
- anonimizzazione base in workbook XLSX
- anonimizzazione base in slide PPTX
- conversione PDF tramite backend `docx2pdf` mockato

## Limiti

- i nomi persona e gli indirizzi sono la parte piu' debole senza un modello NLP italiano; il progetto usa euristiche conservative e documenta i warning
- per `PERSONA`, con `spaCy` installato viene usato `it_core_news_sm`; il recognizer applica comunque filtri di plausibilita' per limitare falsi positivi
- il riconoscimento `PERSONA` applica filtri negativi di dominio per evitare falsi positivi su espressioni tecniche o formative come `Zero Trust`, `Public Cloud`, `Training Academy`, `Healthy Work Environment` o `Inclusive Workplaces`
- la classificazione `PEC` e' euristica: si basa su domini comuni PEC e su parole contestuali come `pec`
- `CAP`, `CITTA`, `PROVINCIA`, `PAESE` e `DATA_NASCITA` vengono riconosciuti solo in presenza di contesto plausibile per ridurre i falsi positivi
- per `xlsx` vengono anonimizzate le celle testuali e i commenti delle celle; formule, grafici, macro, oggetti embedded e metadati del workbook non vengono alterati in questa versione
- per `pptx` vengono anonimizzati textbox, placeholder testuali e celle tabellari; note relatore, SmartArt, grafici, media embedded e metadati della presentazione non vengono alterati in questa versione
- in `pptx`, alcuni paragrafi possono contenere caratteri invisibili di layout; il processor gestisce i casi iniziali piu' comuni, ma restano possibili edge case su template complessi

## Licenza

MIT
