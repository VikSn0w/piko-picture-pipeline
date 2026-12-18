# Piko Picture Pipeline — API Contract

Versione: **1.2.1** (1.0.0 è stata la prima versione pubblicata per il client nativo)
Base URL: `https://<host>.<tailnet>.ts.net:10017` (porta canonica, solo tailnet: Tailscale Serve `:10017 → 127.0.0.1:8200`; la 443 non è pubblicata; `<host>.<tailnet>` è il nome Tailscale della macchina che ospita l'app)
Schema OpenAPI completo e sempre rigenerabile: [`openapi.json`](./openapi.json)
(rigenera con `.venv/bin/python -c "..."`, vedi fondo pagina — non modificarlo a mano).

Questo documento è la fonte di verità per Giovanni (client iOS/iPadOS). Ogni
modifica incompatibile viene annunciata PRIMA di essere distribuita, con una
voce dedicata in `CHANGELOG.md` e un messaggio diretto.

## Versionamento e compatibilità

- Il contratto segue SemVer: breaking change → major, nuovi campi/endpoint
  opzionali → minor, fix → patch.
- **Regola di compatibilità**: non vengono mai rimossi campi esistenti nelle
  risposte né cambiato il loro tipo senza bump di major e comunicazione
  esplicita. Nuovi campi possono apparire in qualunque momento: il client
  deve ignorare campi che non riconosce.
- Il frontend web e il client iOS consumano lo stesso backend e lo stesso
  contratto — nessuna API "solo per iOS" salvo l'autenticazione (vedi sotto).

## Autenticazione

Esistono **due metodi paralleli**, scelti in base al tipo di client:

| | Browser (frontend web) | Client nativo (iOS, ecc.) |
|---|---|---|
| Credenziali | `POST /api/auth/login` | `POST /api/auth/tokens` |
| Trasporto | cookie `HttpOnly` + `Secure` | header `Authorization: Bearer <token>` |
| CSRF | richiesto su ogni scrittura (`x-csrf-token`) | **mai richiesto** |
| Scadenza | 30 giorni, rinnovabile col login | 1 anno, revocabile singolarmente |
| WebSocket | cookie di sessione automatico | header `Authorization` oppure `?token=` in query |

**Il client iOS non deve mai gestire cookie o CSRF.** Usa solo Bearer token.
Un bearer token non viene mai attaccato automaticamente da nessun client
(a differenza di un cookie), quindi è immune al CSRF per costruzione — è
per questo che la protezione CSRF è un dettaglio del solo flusso cookie e
non si applica mai quando la richiesta porta un header `Authorization`.

### Login nativo — ottenere un token

```http
POST /api/auth/tokens
Content-Type: application/json

{
  "username": "admin",
  "password": "••••••••",
  "device_name": "iPhone di Vittorio"
}
```

Risposta `200`:

```json
{
  "id": "5e7a2c1a-...",
  "token": "k3f9A1b2...64-char-urlsafe...",
  "user": { "id": "0194186f-...", "username": "admin", "role": "admin" },
  "expires_at": 1797000000.0
}
```

Il campo `token` viene mostrato **una sola volta**: salvalo subito nel
Keychain. Non esiste un endpoint per recuperarlo di nuovo — solo per
revocarlo e crearne un altro.

Rate limit: 5 tentativi falliti per 5 minuti per combinazione IP+username
(stesso limite del login web) → `429 Too Many Requests`.

### Ogni richiesta successiva

```http
GET /api/generations
Authorization: Bearer k3f9A1b2...
```

### Gestione token (sign out per dispositivo)

```http
GET /api/auth/tokens
Authorization: Bearer <token>
```
```json
[
  { "id": "5e7a2c1a-...", "device_name": "iPhone di Vittorio",
    "created_at": 1765000000.0, "last_used_at": 1765300000.0,
    "expires_at": 1797000000.0, "revoked": 0 }
]
```
Non contiene mai il token in chiaro.

```http
DELETE /api/auth/tokens/{token_id}
Authorization: Bearer <token>
```
Revoca immediata: ogni richiesta successiva con quel token risponde `401`.
Un amministratore che disabilita un account revoca automaticamente **tutte**
le sessioni cookie e **tutti** i token API di quell'utente.

### Chi sono io

```http
GET /api/auth/me
```
```json
{ "id": "...", "username": "admin", "role": "admin", "auth_enabled": true }
```
Funziona sia con cookie che con Bearer token. Se `auth_enabled` è `false`,
il server è in modalità back-compat mono-utente: ogni richiesta (anche
senza token) viene trattata come l'account amministratore bootstrap.

## Stati di un job (`generations.state`)

```
waiting → dispatching → queued → running → completed
                     ↘        ↘         ↘
                      uncertain  failed   (failed)
                              cancelled
```

| Stato | Significato |
|---|---|
| `waiting` | In coda lato Pony Studio, non ancora inviato a ComfyUI |
| `dispatching` | Invio a ComfyUI in corso (finestra breve) |
| `queued` | ComfyUI l'ha accettato, non ancora in esecuzione |
| `running` | In esecuzione sulla GPU |
| `completed` | Finito, `images` popolato |
| `failed` | Errore noto (vedi `error`) |
| `uncertain` | Esito ambiguo (es. riavvio durante l'invio) — **mai ritentato automaticamente**, serve verifica manuale |
| `cancelled` | Riservato per annullamento futuro (non ancora implementato) |

La coda è **globale e singola**: un job alla volta sulla GPU condivisa,
indipendentemente da chi l'ha creato. Non esiste priorità per utente.

## Generazione

### Creare un job

```http
POST /api/generate
Authorization: Bearer <token>
Content-Type: application/json

{
  "model": "pony",
  "prompt": "a medieval castle at sunset",
  "negative": "blurry, low quality, watermark",
  "width": 1024, "height": 1024,
  "steps": 25, "cfg": 6, "sampler": "euler", "scheduler": "normal",
  "seed": null,
  "batch": 1
}
```
`model`: `"pony"` o `"wai"`. `width`/`height`: 512–2048, multipli di 8.
`seed`: `null` = casuale. Risposta `200`:
```json
{ "id": "878d9b1a-...", "seed": 1234567890 }
```

### Batch di prompt

```http
POST /api/generate/batch
{ "jobs": [ { ...stessi campi di sopra... }, { ... } ] }
```
Max 100 job per batch. Risposta: `{ "count": 2, "jobs": [{"id":...,"seed":...}, ...] }`

### Feed live (job attivi + finestra recente)

```http
GET /api/generations
```
Ritorna un array di job: quelli ancora attivi **sempre**, più una finestra
delle ultime 20 generazioni terminate (per il feedback immediato "appena
generato"). **Non è paginato e non copre tutta la cronologia** — per quella
vedi `/api/generations/history`. È la stessa struttura inviata via
WebSocket (vedi sotto), utile per un refresh puntuale senza aprire un socket.

### Cronologia paginata (galleria)

```http
GET /api/generations/history?limit=50&offset=0
```
Solo job **terminati** (`completed`/`failed`/`uncertain`/`cancelled`), mai
quelli attivi. `limit` max 200.
```json
{
  "items": [ { "id": "...", "state": "completed", "images": ["/images/..png"], ... } ],
  "total": 142,
  "limit": 50,
  "offset": 0
}
```
Pagina successiva: `offset += limit` finché `offset + items.length < total`.

### Forma di un job (`Job`)

```json
{
  "id": "878d9b1a-...",
  "created": 1765300000.0,
  "settings": { "model": "pony", "prompt": "...", "...": "..." },
  "state": "completed",
  "images": ["/images/878d9b1a-..._0.png"],
  "error": null,
  "remote_id": "...",
  "kind": "generation",
  "source_image": null,
  "parent_job_id": null,
  "scale": null,
  "batch_id": null,
  "started_at": 1765300001.2,
  "finished_at": 1765300008.9,
  "gallery_meta": {
    "/images/878d9b1a-..._0.png": { "rating": 0, "note": "", "hidden": false, "deleted": false }
  },
  "progress": null,
  "elapsed_seconds": 7.7,
  "duration_seconds": 7.7
}
```
`progress` è popolato solo per `state` in `queued`/`running`:
```json
{ "value": 14, "max": 25, "percent": 56, "phase": "sampling",
  "iterations_per_second": 3.2, "eta_seconds": 3.4 }
```
`phase`: `loading` → `sampling` → `decoding` → `saving`. Solo `sampling`
porta `value`/`max`/`iterations_per_second`/`eta_seconds` significativi.

`kind` è un **enum aperto**: oggi `generation`, `upscale`, `img2img`,
`inpaint`. Un client deve trattare un valore sconosciuto come job generico
(stessi stati, `progress`, `images`). `state` invece resta chiuso: un nuovo
stato verrebbe annunciato come modifica incompatibile. `source_image` è il
file da cui deriva un upscale o una revisione; `parent_job_id` il job da
cui deriva una revisione (`null` altrimenti).

### Stima di un batch (solo mentre un `batch_id` è attivo)

Esposta solo via WebSocket (`batch_progress`), non via REST:
```json
{ "id": "batch-uuid", "total": 10, "completed": 7, "failed": 1,
  "finished": 8, "remaining_seconds": 42.5 }
```
`remaining_seconds` è `null` se non ci sono ancora dati storici sufficienti
per quella combinazione di parametri, o se la GPU è offline.

## WebSocket (`/api/ws`)

```
wss://<host>.<tailnet>.ts.net:10017/api/ws
```
Autenticazione: cookie di sessione (browser) o
`Authorization: Bearer <token>` / `?token=<token>` in query (nativo — usa
quello che il tuo client WebSocket supporta su `URLSessionWebSocketTask`
sa impostare header custom sull'handshake, quindi preferisci l'header).
Connessione non autenticata → chiusa subito con **close code 4401**.

Il server invia un messaggio ogni volta che qualcosa cambia (throttling
implicito: nessun invio se il payload è identico al precedente), tipo
`snapshot`:

```json
{
  "type": "snapshot",
  "jobs": [ /* stesso contenuto di GET /api/generations */ ],
  "gpu": { "online": true, "name": "NVIDIA GeForce RTX 4090",
           "temperature": 61, "power": 210.4, "utilization": 87,
           "memory_used": 14200, "memory_total": 24576 },
  "batch_progress": null
}
```
Nessun messaggio dal client è richiesto; il client può ignorare l'invio.
Riconnettersi con backoff in caso di chiusura (il frontend web usa 2s fisso).

## Galleria e valutazioni

Le **stelle (0–5) assegnate dall'utente** e la valutazione automatica
dell'Image Evaluator (vedi "Assisted") sono **campi separati**: nessuna
delle due sovrascrive l'altra.

```http
POST /api/generations/{job_id}/gallery
{ "image": "/images/878d9b1a-..._0.png", "rating": 4 }
```
Campi opzionali indipendenti: `rating` (0–5), `note` (stringa), `hidden`
(bool), `delete` (bool, elimina il file fisico — irreversibile, protetto
se l'immagine è `source_image` di un upscale o di una revisione ancora
attivi → `409`).
Risposta: `{ "ok": true, "deleted": false }`.

## Upscale

```http
POST /api/generations/{job_id}/upscale
{ "image": "/images/878d9b1a-..._0.png", "scale": 2 }
```
`scale`: `2` o `4`. Crea un nuovo job (`kind: "upscale"`) in coda nella
stessa coda globale; l'originale resta intatto e referenziato da
`source_image`. Limite: l'immagine intermedia nativa 4x non può superare
32 MP (altrimenti `422`). Risposta: `{ "id": "nuovo-job-id" }`.

## Revisioni (Image Corrector manuale)

```http
POST /api/generations/{job_id}/revise
{ "image": "/images/878d9b1a-..._0.png", "mode": "inpaint",
  "prompt": "a giant full moon", "denoise": 0.75,
  "mask": "<PNG base64>", "mask_feather": 8 }
```

Crea un job `kind: "img2img"` o `"inpaint"` nella coda globale, con gli
stessi stati, progressi ed ETA di una generazione. L'originale non viene
mai modificato: il risultato è un'immagine nuova. Nell'inpainting i pixel
fuori dalla maschera (e dalla sua banda di sfumatura) restano identici
all'originale.

| Campo | Note |
|---|---|
| `image` | obbligatorio; immagine di un job completato del chiamante (altrimenti `404`) |
| `mode` | `img2img` (immagine intera) o `inpaint` (area mascherata) |
| `prompt`, `negative`, `steps` | opzionali; se assenti si ereditano dal job sorgente |
| `denoise` | `img2img` 0.2–0.9 (default 0.5), `inpaint` 0.2–1.0 (default 0.75) |
| `seed` | opzionale; casuale se assente |
| `mask` | solo `inpaint`, obbligatorio: PNG base64 in scala di grigi, **stesse dimensioni** della sorgente, bianco = da ridipingere; non vuoto |
| `mask_grow` | 0–64 px, default 8: allargamento dell'area rigenerata |
| `mask_feather` | 0–31 px, default 8: sfumatura del bordo di fusione |

Risposta: `{ "id": "nuovo-job-id", "seed": 123 }`. Errori: `422` per
maschera non valida, dimensioni sbagliate o sorgente oltre 2048×2048
(revisionare l'originale, non un upscale); `409` oltre 5 livelli di
revisione a catena; `429` con già 4 revisioni attive per l'utente.

```http
GET /api/generations/{job_id}/revisions
```
L'albero a cui appartiene il job, dall'originale a tutte le revisioni,
dalla più vecchia: `{ "root": "job-id", "items": [Job, ...] }`. Per il
Before/After il client usa `source_image` del job revisione come "prima".
`404` se il job non è del chiamante. Le maschere non sono servite via API.

## Immagini

```http
GET /images/{filename}
Authorization: Bearer <token>
```
Richiede autenticazione; il server verifica che l'immagine appartenga a
una generazione dell'utente richiedente (**anche gli admin** vedono solo
le proprie — niente accesso automatico alle gallerie altrui). Path
traversal e percorsi non canonici → `400`. Immagine di un altro utente o
inesistente → `404` (mai `403`, per non confermare l'esistenza).

### Miniature per la galleria

```http
GET /api/generations/{job_id}/thumbnail?image=%2Fimages%2F878d9b1a-..._0.png
Authorization: Bearer <token>
```

`job_id` è l'UUID del job completato, `image` è il valore esatto ricevuto in `Job.images` (codificato come parametro query). Risposta `200 image/webp`: lato lungo al massimo 480 px, proporzioni preservate, nessun ingrandimento. Stessa autenticazione degli originali (Bearer o cookie); solo il proprietario, anche per gli admin. Non richiede CSRF. `401` su richiesta non autenticata; `404` se la route non è disponibile, l'autenticazione multiutente è disattivata, il job o il file non sono disponibili al chiamante, oppure l'immagine è eliminata. `422` per parametro non valido o sorgente non supportata.

Cache LRU interna al processo, massimo 128 voci / 32 MiB di dati codificati per processo, separata per account e versione del file. Autorizzazione e presenza della sorgente ricontrollate anche a cache calda. Le risposte usano `Cache-Control: private, no-store`; eventuale cache in memoria del client va isolata per sessione e svuotata al logout, rimuovendo la singola voce in caso di eliminazione.

Nessuna capability dedicata. La route è attiva su `:10017`. Rispetta `401` come errore di sessione; non fare fallback automatico agli originali durante il prefetch. **Lightbox ed export** continuano a usare `Job.images` senza modifiche.

## Telemetria GPU (sola lettura)

```
GET /api/status    -> { "online": bool, "backend": "comfyui"|"unreachable", "system": {...}, "devices": [...] }
GET /api/models    -> { "models": ["ponyDiffusionV6XL.safetensors", "waiIllustriousSDXL_v170.safetensors"] }
GET /api/queue     -> stato grezzo della coda ComfyUI (per debug)
GET /api/gpu       -> { "online": bool, "name", "temperature", "power", "power_limit", "utilization", "memory_used", "memory_total" }
```
Tutte richiedono autenticazione, nessuna richiede CSRF (sono `GET`).

## Codici di errore — convenzione

| Codice | Significato | Corpo |
|---|---|---|
| `400` | Input malformato (es. path immagine non valido) | `{"detail": "..."}` |
| `401` | Non autenticato, o token/sessione invalido/scaduto/revocato | `{"detail": "..."}` |
| `403` | Autenticato ma non autorizzato (non admin, account disabilitato, CSRF fallita) | `{"detail": "..."}` |
| `404` | Risorsa inesistente **o** non tua (mai distinto da 403 per non confermare l'esistenza di dati altrui) | `{"detail": "..."}` |
| `409` | Conflitto (es. immagine ancora richiesta da un upscale attivo, username già esistente) | `{"detail": "..."}` |
| `422` | Validazione Pydantic falsa (campi fuori range, body malformato) | `{"detail": [...]}` (formato standard FastAPI) |
| `429` | Rate limit sui tentativi di login/token | `{"detail": "..."}` |
| `503` | Backend ComfyUI irraggiubile (telemetria) | `{"detail": "..."}` |

Il client deve trattare `401` come "rifai il login" (per token: richiedine
uno nuovo via `/api/auth/tokens`, il vecchio non si "rinnova" automaticamente).

## Amministrazione (richiede `role: "admin"`)

```
GET    /api/admin/users                        -> elenco utenti
POST   /api/admin/users          {username, role}  -> crea utente, ritorna temporary_password (una volta)
PATCH  /api/admin/users/{id}/disabled  {disabled}  -> abilita/disabilita (revoca sessioni+token)
POST   /api/admin/users/{id}/reset-password        -> ritorna nuova temporary_password (una volta)
GET    /api/admin/audit-log?limit=200               -> log azioni admin
POST   /api/admin/auth/flag      {enabled}          -> attiva/disattiva il login wall globale
```
Tutte le scritture richiedono CSRF se chiamate da browser; esenti se
chiamate con Bearer token (un client nativo amministrato da un admin userà
comunque il proprio token admin).

## Assisted — anteprima (attiva in produzione dal 2026-12-09)

### Capability discovery

`GET /api/assisted/capabilities` non richiede CSRF e non contatta il worker.
Usa le credenziali ordinarie del client: se l'autenticazione multiutente è
attiva, una richiesta senza sessione o Bearer valido riceve `401`.
Risposta `200` con `Cache-Control: no-store`:

```json
{
  "schema_version": 1,
  "prompt_generator": {"enabled": false, "api_version": 1, "maturity": "preview"}
}
```

`enabled` indica che la funzione è attivata nella configurazione e che il
login multiutente è attivo. **Non** indica che il worker sia raggiungibile
né che la GPU sia libera. Un client deve ignorare campi sconosciuti e
trattare `404` (backend precedente), versione non supportata o capability
assente come funzione non disponibile. `401` segue il normale flusso di
autenticazione. Corrector, Masker e Auto Studio non sono esposti.

### Proposta di prompt

`POST /api/assisted/prompts` è disabilitato di default (`404`). Richiede
login multiutente attivo e autenticazione; il browser usa l'header CSRF,
il client Bearer no. La richiesta non accoda una generazione: l'utente
rivede la proposta e decide separatamente se inviare `POST /api/generate`.

```json
{"description":"Un castello al tramonto, acquerello","model":"pony"}
```

`description`: da 1 a 2000 caratteri dopo il trim; `model`: `pony` (default)
o `wai`. Esempio di risposta `200`, con `Cache-Control: no-store`:

```json
{
  "positive_prompt": "score_9, score_8_up, score_7_up, score_6_up, score_5_up, score_4_up, no humans, castle, hill, sunset, wide shot, warm lighting, watercolor (medium), rating_safe",
  "negative_prompt": "",
  "suggested_params": {"steps": 25, "cfg": 6.0, "sampler": "euler_ancestral", "scheduler": "normal",
                       "width": 1216, "height": 832},
  "variants": ["… stesso prompt con solo la luce cambiata …", "… stesso prompt con solo l'inquadratura cambiata …"],
  "notes": "Ho privilegiato i toni caldi."
}
```

Il prompt è composto per il checkpoint scelto, secondo la sua scheda
ufficiale: Pony riceve il prefisso `score_9 … score_4_up`, `source_*` e
`rating_safe`, senza negative di qualità; WAI riceve i tag danbooru seguiti
da `masterpiece, best quality, amazing quality` e il suo negative ufficiale.
`sampler` può valere `euler`, `euler_ancestral`, `dpmpp_2m` o `dpmpp_sde`;
`width`/`height` sono un preset SDXL (1024×1024, 832×1216, 1216×832). La
prima variante cambia solo la luce, la seconda solo l'inquadratura.

`409` GPU occupata, `422` richiesta non valida, `502` risposta worker non
valida, `503` worker non disponibile, `504` timeout. Non ritentare in
automatico un timeout: il worker potrebbe essere ancora in esecuzione.

### Valutazione automatica delle immagini (Image Evaluator)

Capability `image_evaluator` (stessa forma di `prompt_generator`). Il
punteggio automatico è **separato** dalle stelle dell'utente
(`gallery_meta.rating`): non le legge e non le modifica mai.

```http
POST /api/assisted/evaluations
{"job_id": "878d9b1a-...", "image": "/images/878d9b1a-..._0.png"}
```

Solo immagini di generazioni completate **dell'utente chiamante** (altrimenti
`404`). Il backend invia al modello una JPEG ridotta (lato lungo 1024 px) e
il prompt originale della generazione. Sincrono, tipicamente 5–20 s.
Risposta `200` (persistita):

```json
{
  "id": "c0ffee00-...", "job_id": "878d9b1a-...", "image": "/images/878d9b1a-..._0.png",
  "model": "Qwen3-VL-4B-Instruct", "created": 1765300100.5,
  "scores": {"prompt_adherence": 9, "composition": 8, "lighting": 9, "color": 8,
             "detail": 6, "artifacts": 4, "coherence": 7},
  "overall": 7, "confidence": 0.8,
  "summary": "Dramatic light; the keeper's hands are malformed.",
  "issues": [{"category": "artifacts", "severity": "high", "description": "Left hand has six fingers."}]
}
```

Punteggi interi 1–10; per `artifacts` 10 significa nessun artefatto.
`confidence` (0–1) è dichiarata dal modello, non calibrata. `issues`: al
massimo 8, `severity` in `low|medium|high`, `category` tra le chiavi di
`scores`.

```http
GET /api/assisted/evaluations?job_id=878d9b1a-...
```

Tutte le valutazioni di quella generazione (più immagini e ripetizioni),
dalla più recente; `404` se la generazione non è dell'utente. Stessi codici
di errore di `POST /api/assisted/prompts`.

### Image Masker (anteprima non distribuita)

Discovery: `image_masker` in `GET /api/assisted/capabilities` (`api_version: 1`). Abilitazione lato server con `PONY_ENABLE_IMAGE_MASKER=1` e autenticazione attiva; non indica lo stato della GPU.

`POST /api/assisted/masks` con `{ "job_id": "<UUID>", "image": "/images/<filename>.png", "concept": "transparent umbrella" }`. Il concetto è una frase breve in inglese (massimo 120 caratteri). Accetta solo immagini completate del chiamante, fino a 2048 px per lato. Valgono autenticazione Bearer o cookie con CSRF e i medesimi errori worker dell'Evaluator.

Risposta `200`: `{ "mask_png": "<base64>", "score": 0.8, "model": "SAM 3", "width": 1024, "height": 1024 }`. La proposta è il miglior candidato disponibile, in PNG bianco/nero alle dimensioni originali (bianco = ridipingere). Se non c’è un candidato, `mask_png` e `score` sono entrambi `null`. Il punteggio è del modello, non una garanzia di qualità. L'endpoint non salva la maschera né accoda revisioni; dopo conferma il client può passare il PNG in `mask` a `POST /api/generations/{job_id}/revise`.

## Partire da un'immagine di riferimento (1.3.0, additiva)

Immagini caricate dall'utente, private (solo il proprietario le legge, usa o cancella), usate come sorgente di un job img2img.

```
POST /api/references            { "image": "<base64 PNG|JPEG|WebP>" }   -> { "id", "width", "height" }
GET  /api/references             -> [{ "id", "width", "height", "created", "in_use" }]  (solo i tuoi, dal più recente; `in_use` = un job attivo la usa, non cancellabile)
GET  /api/references/{id}/image  -> PNG (Cache-Control: private, no-store)
DELETE /api/references/{id}      -> { "ok": true }   (409 se un job in coda/in corso la usa)
POST /api/generate/from-reference
     { "reference_id", "prompt", "model": "pony|wai", "negative"?, "denoise"?: 0.2-0.9 (default 0.6),
       "steps"?, "cfg"?, "seed"?, "sampler"?, "scheduler"? }           -> { "id", "seed" }
```

- Il server decodifica, applica l'orientamento EXIF, **elimina i metadati**, riduce l'immagine entro 1536×1536 px (lati multipli di 8) e la salva come PNG. `width`/`height` sono quelli salvati; il risultato **ha sempre quella dimensione** (nessun `width`/`height`/`batch` nella richiesta).
- Limiti: 20 riferimenti per utente (`429`), 10 MB circa per upload (`422` oltre), massimo 4 job img2img/inpaint attivi per utente (`429`, condiviso con le revisioni).
- Il job risultante ha `kind: "img2img"`, `parent_job_id: null` e **`source_image: "ref:<id>"`**. Per il Before/After, il «prima» è `GET /api/references/{id}/image` (non `/images/…`). Un client che non lo riconosce deve semplicemente non mostrare il confronto.
- Bearer e cookie funzionano come per le altre route; con cookie serve il CSRF.

### Correggere il prompt dopo una valutazione (anteprima Assisted, 1.4.0)

```
POST /api/assisted/prompt-refinements   { "job_id", "image" }
```
Usa l'ultima valutazione di quell'immagine (`409` se non esiste, `422` se non ha problemi) e chiede al worker **modifiche a livello di tag** al prompt originale del job: al massimo 2 rimozioni, 6 aggiunte positive e 6 negative. Il backend le applica in modo deterministico: non rimuove tag di qualità/score/rating/source/conteggio persone, non aggiunge tag espliciti e rispetta il limite di 4000 caratteri.

Risposta `200`: `{ "evaluation_id", "positive_prompt", "negative_prompt", "removed": [], "added_positive": [], "added_negative": [], "notes" }`. **Non accoda nulla**: il client mostra la differenza e, solo su conferma dell'utente, usa i due prompt in una nuova generazione. Richiede `prompt_generator` e `image_evaluator` attivi; la capability è `prompt_refiner` in `GET /api/assisted/capabilities` (campo aggiunto: i client devono ignorare chiavi sconosciute).

## Rigenerare `openapi.json`

```bash
cd ~/apps/pony-studio
.venv/bin/python -c "import json; from pathlib import Path; from backend.main import app; Path('openapi.json').write_text(json.dumps(app.openapi(), indent=2))"
```
L'import non esegue il lifespan né apre SQLite; avviare l'app è un'operazione distinta.

## Changelog del contratto

- **1.0.0** (2026-12-09): prima pubblicazione. Autenticazione nativa a
  token (`/api/auth/tokens`), paginazione galleria
  (`/api/generations/history`), tutte le route esistenti documentate.
- **1.1.0** (2026-12-09, additiva): revisioni (`POST /revise`,
  `GET /revisions`), nuovi `kind` `img2img`/`inpaint`, campo
  `parent_job_id`; `kind` dichiarato enum aperto. Anteprime Assisted
  (Prompt Generator, Image Evaluator).
- **1.2.0** (2026-12-10, additiva, anteprima Assisted): la proposta di
  prompt è composta per checkpoint; `suggested_params` aggiunge `width` e
  `height`, `sampler` può valere anche `euler_ancestral`.
- **1.2.1** (2026-12-10, documentazione): Base URL ed esempio `wss`
  corretti con la porta canonica `:10017`; prima indicavano la 443, che non
  è pubblicata. Nessuna modifica all'API.
- **1.3.0** (2026-12-10, additiva): immagini di riferimento
  (`/api/references`, `POST /api/generate/from-reference`); nuovo valore
  `source_image: "ref:<id>"` nei job img2img da riferimento; il limite di
  generazione sale a 8,39 MP totali per job (`422` con i numeri nel messaggio).
- **1.4.0** (2026-12-10, additiva, anteprima Assisted): correzione del prompt
  da una valutazione (`POST /api/assisted/prompt-refinements`), capability
  `prompt_refiner`.
- **1.5.0** (2026-12-11, additiva): `GET /api/references` elenca le immagini di
  riferimento dell'utente (`in_use` indica se un job attivo le usa).
- **1.6.0** (2026-12-11, additiva): due nuovi checkpoint fotorealistici,
  `realvis` (RealVisXL V5.0) e `juggernaut` (Juggernaut XL v9). **`model` è
  un enum aperto**: oltre a `pony` e `wai`, `Generation.model`,
  `settings.model` dei job e `PromptBrief.model` possono valere `realvis` o
  `juggernaut`. Un client iOS con decoder rigido sul valore deve tollerare
  valori sconosciuti (mostrarli grezzi). Per `realvis` e `juggernaut` il
  Prompt Generator scrive le persone a parole («a woman»), senza tag
  Danbooru/score, con sampler/scheduler delle rispettive model card
  (`dpmpp_sde`+`karras`, `dpmpp_2m`+`karras`: `sampler`/`scheduler` già nel
  contratto).
- **1.7.0** (2026-12-11, additiva): `POST /api/assisted/prompts` accetta
  `"safe": true|false` (default `true`, invariato per i client esistenti).
  Con `false` il Prompt Generator non aggiunge i default sicuri
  (`rating_safe` per Pony, il filtro nel negative degli altri checkpoint) e non
  scarta i tag di classificazione (`nsfw`, `explicit`, `rating_*`) scritti dal modello a
  partire dal brief; score, source e tag di qualità restano gestiti dal
  profilo. Nessun client iOS deve cambiare.
- **1.8.0** (2026-12-11, additiva): nuovo valore `model = "zimage"`
  (Z-Image Turbo, Tongyi-MAI; ComfyUI repack di Comfy-Org). Valgono le
  regole di 1.6.0: `model` è un enum aperto, un decoder rigido deve tollerare
  i valori sconosciuti. Particolarità: `suggested_params` dà `steps` 8,
  `cfg` 1.0, `euler`/`simple`; a cfg 1 il `negative` non ha effetto. La
  generazione, `/revise` e `/generate/from-reference` funzionano come per
  gli altri checkpoint.
- **1.8.1** (2026-12-11, correzione): `PromptProposal.suggested_params.scheduler`
  può valere anche `simple` (usato da `zimage`); prima del fix la risposta
  di quel modello veniva rifiutata con 502. Un decoder Swift con enum rigido
  sullo scheduler deve aggiungere il caso.
- **1.9.0** (2026-12-11, additiva): `GET /api/assisted/status` (sessione
  richiesta, `Cache-Control: no-store`) risponde `{phase, operation,
  elapsed_seconds}` con `phase` in `idle|waiting|freeing|loading|running|
  working` e `operation` in `propose|evaluate|refine|segment|null`. Serve a
  spiegare una richiesta lenta all'AI worker (liberazione della VRAM,
  caricamento del modello, inferenza); non contiene dati dell'utente. Per i
  job di generazione, `progress.phase` può ora valere anche `encoding`
  (codifica del prompt, carica il text encoder alla prima volta) e `loading`
  resta attivo fino al primo step del sampler (prima era `sampling` senza
  percentuale). `phase` è già una stringa libera: nessun client deve cambiare.
- **1.10.0** (2026-12-11, additiva): `Generation.sampler` e
  `ReferenceGeneration.sampler` accettano anche `res_multistep` (nome del
  sampler ComfyUI). `PromptProposal.suggested_params.sampler` non cambia.
  Un client con enum rigido sul sampler dei job deve tollerare il valore
  (arriva in `settings.sampler`).
- **1.11.0** (2026-12-11, additiva): due checkpoint, `model = "lustify"`
  (Lustify ZENITH v9, SDXL) e `"cyberpony"` (CyberRealistic Pony v18).
  `Generation` e `ReferenceGeneration` accettano `clip_skip` (`1|2|null`,
  null = default del modello: 2 per `cyberpony`, 1 per gli altri) e `loras`
  (fino a 4 `{name, weight}`, `weight` da -2 a 2; i nomi vengono da
  `GET /api/loras` → `{"loras": [...]}`; un nome sconosciuto dà 422).
  Solo `Generation` accetta `hires` (`{scale 1.25-2, denoise 0.2-0.7}` o
  null): secondo passaggio sul latente ingrandito. Il budget di pixel
  (8,39 MP) conta la dimensione finale, hires incluso. Le revisioni ereditano
  `loras` e `clip_skip` del job di origine. `PromptProposal.suggested_params.
  sampler` può valere anche `dpmpp_2m_sde`. I job in `settings` possono
  contenere i nuovi campi; i job vecchi no. `progress.phase` può valere
  `upscaling`. Un client con enum rigidi su `model` o `sampler` deve
  tollerare i nuovi valori.
- **1.12.0** (2026-12-11, additiva): nuovo `model = "lustify10"` (Lustify v10,
  finetune di Krea 2 Turbo). `suggested_params` del Prompt Generator per questo
  modello: 8 step, CFG 1, `euler`/`simple`, 1024x1536 (portrait), 1536x1024
  (landscape), 1024x1024 (square); il `negative` non ha effetto. Valgono le
  regole di 1.6.0 sui valori sconosciuti di `model`.
- **1.13.0** (2026-12-11, additiva): `POST /api/gallery/bulk` (sessione + CSRF)
  con `{action: "hide"|"show"|"delete", items: [{job_id, image}]}` (1-100
  elementi) applica la stessa operazione di `POST /generations/{id}/gallery`
  a molte immagini. Ogni elemento è gestito da solo: la risposta è
  `{action, done: [{job_id, image}], failed: [{job_id, image, error}]}`
  (es. «Image not found», «Image required by an active upscale or revision
  job»). Un'immagine di un altro utente risulta «Image not found».
- **1.14.0** (2026-12-11, additiva): tag automatici e ricerca nella Gallery.
  Ogni job in `GET /api/generations/history` e nel feed live ha `tags: string[]`
  (`namespace:valore`, derivati dal server da impostazioni e prompt):
  `model:<id>`, `type:text|base-image|revision|upscale` (base-image = img2img senza job padre, cioè «Use as base»),
  `format:portrait|landscape|square`, `feature:hires|lora`,
  `subject:person|selfie|portrait|scenery|city|animal|night`,
  `style:photo|illustration|painting`, `content:nsfw`. I tag descrivono quello
  che è stato *chiesto* (parole chiave del prompt, senza «no X»/«without X»),
  non il contenuto dell'immagine; i client devono tollerare namespace e valori
  sconosciuti. `history` accetta in più `q` (parole, tutte presenti in prompt,
  tag o note), `tags` (virgola, tutti richiesti) ed `exclude` (virgola, nessuno
  ammesso): 422 se un tag non è ben formato o sono più di 12; `total` segue i
  filtri. Nuovo `GET /api/gallery/collections` → `{collections: [{tag, jobs,
  images}]}` (le collezioni automatiche, solo dell'utente corrente).
- **1.15.0** (2026-12-12, additiva): filtri e ordine di `GET /api/generations/history` lato server.
  Nuovi parametri opzionali: `visibility` (`visible|hidden|all`, default `all`: i client esistenti
  non cambiano), `rating` (0-5; 0 = senza voto) e `sort` (`newest` default, `oldest`, `rating`,
  `duration` = più veloci prima, senza tempi in coda). Valgono sulle immagini non eliminate: un job
  resta se almeno una sua immagine soddisfa `visibility` e `rating`; `sort=rating` usa l'immagine
  col voto più alto. `total` segue i filtri. Valori non validi → 422. Il client deve comunque
  nascondere le singole immagini di un job che non corrispondono.
- **1.16.0** (2026-12-12, additiva): nuovo `model = "klein"` (FLUX.2 [klein] 9B, black-forest-labs,
  licenza non commerciale). Parametri suggeriti: 4 step, CFG 1, euler/simple, 1024×1024 /
  1024×1536 / 1536×1024; il negative non ha effetto. Funziona con img2img, inpaint, hires e batch come
  gli altri. I client che trattano `model` come enum aperto non devono cambiare nulla; quelli con un
  elenco chiuso mostrano il nuovo valore solo dopo un aggiornamento. Tag `model:klein`.
- **1.17.0** (2026-12-12, **incompatibile solo per chi invia quei valori**): rimossi i checkpoint `realvis` e
  `juggernaut`. `POST /api/generate`, `/api/generate/batch` e le richieste del Prompt Generator con
  `model = "realvis"` o `"juggernaut"` ora danno **422** (come ogni valore sconosciuto). Nulla cambia per gli altri
  modelli. I job già fatti con quei modelli restano nella cronologia (`settings.model` continua a valere
  `realvis`/`juggernaut`, tag `model:realvis`/`model:juggernaut`): i client devono mostrarli come valore grezzo
  o con un nome statico e **non** offrirli più nei selettori. «Reuse settings» di un vecchio job con un modello
  rimosso va rimappato a un modello attuale con i suoi parametri raccomandati (il web usa `lustify10`).
- **1.17.1** (2026-12-12, solo documentazione, nessun cambio di comportamento):
  - `batch_id` (stringa o `null`) è presente su ogni job di `history` e del feed live: i job accodati insieme
    con `POST /api/generate/batch` lo condividono. Il web raggruppa in Gallery i job con lo stesso `batch_id`
    **e lo stesso prompt**, ordinati per `created`; un job con più immagini (`batch` > 1 nelle impostazioni)
    è raggruppato da solo.
  - Seed in un batch: un job con `settings.batch = N` produce N immagini che **condividono un solo seed**
    (non riproducibili una per una). Il web per default invia N job separati con `batch: 1`, un seed ciascuno
    (casuali, o `seed`, `seed+1`, …), via `POST /api/generate/batch`; la modalità «Same seed» invia invece un
    solo job con `batch: N`. `POST /api/generate` restituisce sempre un solo `{id, seed}`: non cambia.
  - `GET /api/loras` elenca **tutte** le LoRA di ComfyUI, senza dire per quale modello valgono. Convenzione
    dei nomi di file: `zit_*` per Z-Image, `klein9b_*` per Klein; il client può filtrare per prefisso finché il
    server non espone un campo apposito. Una LoRA di un'altra famiglia non dà errore: non ha effetto o peggiora.
- **1.18.0** (2026-12-12, additiva): upscale di immagini dell'utente, senza generazione.
  `POST /api/upscale` (sessione o token + CSRF) con `{"image": <base64 PNG/JPEG/WebP>, "scale": 2|4, "name": "<nome file, opz., max 80>"}`
  → `{"id", "width", "height"}` (dimensioni del risultato). Crea un job `kind = "upscale"` come quello di
  `POST /api/generations/{id}/upscale`: compare nel feed live, in `history` (tag `type:upscale`) e in Gallery,
  con `source_image = "up:<id>"`, `scale`, `settings.model = "upscale"` (un valore in più: i client con elenco
  chiuso lo mostrano grezzo), `settings.prompt = "Uploaded image: <nome>"`, `steps`/`cfg`/`seed` = 0 e
  `settings.width/height` = dimensione finale. Il file caricato viene ripulito dai metadati (EXIF
  applicato), salvato a dimensione originale in una cartella privata e **cancellato quando il job finisce**.
  Limiti: 422 se non è PNG/JPEG/WebP o non è decodificabile, se un lato è < 16 px o se supera 2,1 MP
  (il modello lavora sempre a 4× e il risultato nativo non può superare 32 MP: stesso tetto dell'upscale dalla
  Gallery); 429 con 8 upload in attesa. Il tag `content:nsfw` non viene mai assegnato (il contenuto non è noto):
  nascondi a mano le immagini esplicite.
- **1.19.0** (2026-12-12, additiva): *detail pass* per le revisioni inpaint.
  `POST /api/generations/{id}/revise` accetta `"detail": true` (solo con `mode = "inpaint"`, altrimenti 422).
  Invece di ridipingere la maschera alla dimensione che ha nell'immagine, il server ritaglia un riquadro attorno a
  ogni area (fino a 4, quelle vicine si uniscono), lo ridipinge ingrandito (lato lungo ~1024 px), lo riporta alla
  dimensione originale e lo incolla attraverso la maschera sfumata. Serve a dare dettaglio a visi e mani piccoli.
  Se `denoise` manca vale **0,45** (invece di 0,75): raffina quello che c'è senza cambiare la persona.
  Il job è un normale `kind = "inpaint"`; in `settings` compare `detail_boxes: [[x, y, w, h], …]` (assente negli
  altri job). I client che non conoscono il campo mostrano un inpaint comune. Nessun altro cambio.
- **1.20.0** (2026-12-12, additiva): *Upscale + detail*.
  `POST /api/generations/{id}/upscale` e `POST /api/upscale` accettano `"refine": true`, con `refine_strength`
  (0,15–0,6, default 0,25) e, solo dalla Gallery, `refine_model` (`pony`, `wai`, `lustify`, `cyberpony`; default il
  modello del job sorgente se è uno di questi, altrimenti `lustify`). Dopo RealESRGAN il server ridipinge il
  risultato a tasselli (≤1024 px, 128 px di sovrapposizione) con un img2img a bassa forza: pelle, capelli e tessuti
  più naturali, stessa composizione. Limiti: risultato fino a 16,8 MP (4096×4096), altrimenti 422; un modello
  non ammesso (compresi i distillati Lustify v10, Z-Image, Klein, che a forza bassa lasciano macchie) dà 422.
  Il job è un normale `kind = "upscale"`; in `settings` compare `refine` (`model`, `steps`, `denoise`, `tiles`, …),
  assente negli altri. Più lento: circa 1 minuto per un risultato da 6 MP. Nessun altro cambio.
- **1.21.0** (2026-12-12, additiva): *Character* (coerenza di una persona con FLUX.2 klein).
  `Generation` (`POST /api/generate`, `/api/generate/batch`) accetta `"character": "<reference id>"`: l'id di un'immagine
  salvata con `POST /api/references` (le stesse di «Start from an image», 20 per utente). Solo con `model = "klein"`
  (altrimenti 422); il riferimento deve essere dell'utente (404 altrimenti). Il server lo passa a Klein come immagine
  di riferimento di edit (`ReferenceLatent`, ~1 MP), quindi il prompt va scritto come modifica: «The same woman,
  now in a sunny kitchen…». Capelli, forma del viso e corporatura si conservano; non ogni dettaglio (nei test i capelli
  sono usciti un po' più chiari). Funziona con LoRA e in coda di più prompt. Il riferimento non si cancella finché un
  job attivo lo usa (`in_use` in `GET /api/references`, 409 su DELETE). `settings.character` è presente solo nei job che
  lo usano; nuovo tag automatico `feature:character`. Nessun altro cambio.
- **1.22.0** (2026-12-12, additiva): *Edit* di una foto con un'istruzione (FLUX.2 klein in modalità edit).
  `POST /api/edit` (sessione o token + CSRF) con `{"reference_id": "<id>", "prompt": "Put her in a red jacket",
  "variations": 1–4, "seed": opz., "loras": [...] opz.}` → lista `[{"id", "seed"}, …]`, un job per variazione
  (seed consecutivi, stesso `batch_id` se più di uno). `reference_id` è la foto salvata con `POST /api/references`
  (404 se non è dell'utente). Il risultato ha le dimensioni e le proporzioni della foto (arrotondate a 16 px, minimo
  512 px sul lato corto; 422 sopra 4:1) e conserva inquadratura e persona: cambia solo ciò che l'istruzione chiede.
  Il job è una normale generazione: `settings.model = "klein"`, `settings.character = <reference_id>` (la foto
  originale, per il confronto prima/dopo con `GET /api/references/{id}/image`), `settings.edit = true`, 4 step, CFG 1.
  Nuovo tag `type:edit`. La foto non si cancella mentre un edit attivo la usa. Per questi job «Reuse settings» non ha
  senso (il web lo nasconde). Nessun altro cambio.
- **1.23.0** (2026-12-12, additiva): *Face photo* per gli edit. `POST /api/edit` accetta `"face_reference_id": "<id>"`
  (opzionale): un secondo riferimento salvato con `POST /api/references`, un primo piano del viso da conservare. Il server lo
  passa a Klein come secondo riferimento (dopo la foto) e l'identità regge molto meglio; conviene anche descrivere il volto
  nell'istruzione («a young man of about 28, thick dark eyebrows, thin moustache… keep his face the same»). Deve essere
  dell'utente (404 altrimenti) e non si cancella finché un edit attivo lo usa (`in_use`, 409). Nei job compare
  `settings.face` (solo negli edit che lo usano). Nessun altro cambio.
- **1.24.0** (2026-12-13, additiva nei campi, **cambia la semantica del delete**): cestino, backup e salute.
  *Delete → cestino.* `POST /api/generations/{id}/gallery` con `delete: true` e `POST /api/gallery/bulk` con `action = "delete"`
  non cancellano più subito il file: lo spostano nel cestino per 7 giorni (`PONY_TRASH_DAYS`). Per i client non cambia nulla
  (l'immagine sparisce da `/images/…` e dalla cronologia, `deleted` resta `true`), ma il file esiste ancora sul server fino a
  scadenza: chi ha bisogno di una cancellazione immediata usa «Delete forever» (sotto). Nuove route (sessione + CSRF sui POST):
  `GET /api/gallery/trash` → `{retention_days, items: [{job_id, image, deleted_at, days_left, prompt, model, width, height}]}`;
  `GET /api/gallery/trash/image?job_id=&image=` (solo il proprietario, `Cache-Control: private, no-store`);
  `POST /api/gallery/trash/restore` e `POST /api/gallery/trash/delete` con `{job_id, image}` (404 se non nel cestino
  dell'utente, 409 se il nome è già occupato al ripristino). Un task giornaliero svuota ciò che è scaduto.
  *Backup.* Una copia verificata del database ogni 24 h in `data/db-backups` (API di backup di SQLite, `integrity_check`,
  7 giornaliere + 4 settimanali), senza unit systemd aggiuntivi.
  *Salute.* `GET /api/health` (pubblica, minimale): `{ok, gpu_online, last_backup_age_hours, backup_stale}`.
- **1.25.0** (2026-12-13, additiva): *Recipes*. Impostazioni di generazione con un nome, per utente (max 50).
  `GET /api/recipes` → `[{id, name, created, settings}]`; `POST /api/recipes` `{name, settings}` salva, oppure aggiorna se esiste già
  una ricetta con lo stesso nome (senza distinzione di maiuscole) → `{id, name, settings, updated}`; `DELETE /api/recipes/{id}`.
  `settings` passa per il modello `Generation` (stesse regole di `POST /api/generate`, 422 con il motivo) e non conserva mai
  `seed`, `batch`, `character`, `edit`, `face`; il `prompt` è facoltativo. Il confronto tra modelli del web non ha endpoint: usa
  `POST /api/generate/batch` con un job per checkpoint, stesso prompt e stesso seed (i job di un batch sono già raggruppati).
- **1.26.0** (2026-12-13, additiva): *Auto-fix*, passaggio facoltativo sul volto. `POST /api/generate`, ogni job di `/api/generate/batch`
  e `POST /api/edit` accettano `autofix: bool` (default `false`: costa tempo di GPU, quindi si accende solo su richiesta).
  Quando il job è completato e la GPU è libera, il server cerca il volto con l'Image Masker (SAM 3) e crea **una** revisione
  `inpaint` con `detail` (immagine separata nella Gallery, `settings.auto = true`, `parent_job_id` = l'originale: l'originale non
  si tocca). Limiti: una sola passata per immagine e mai un ciclo (la revisione non porta il flag), al massimo 4 immagini per
  job, solo job delle ultime 24 h, nessun volto = nessuna immagine, GPU occupata = riprova ogni 20 s e rinuncia dopo 15 min.
  Per gli edit (Klein) il passaggio usa un modello SDXL multi-step e non porta con sé `character`/`face`.
  `GET /api/assisted/capabilities` ha il campo nuovo `auto_fix: {enabled, api_version, maturity}` (assente = non disponibile):
  mostrare l'interruttore solo se `enabled`. Interruttore lato server: `PONY_DISABLE_AUTOFIX=1`. Gli stati dei run sono nella
  tabella `autofix_runs` (nessun endpoint). Un client che non invia `autofix` non nota nulla.
- **1.27.0** (2026-12-14, additiva): *Image → video* (Wan 2.2 TI2V 5B). `POST /api/generations/{job_id}/animate`
  `{image, prompt?, seconds?: 2-5 (5), quality?: "standard"|"high" ("standard"), seed?}` → `{id, seed, width, height, frames}`
  (sessione + CSRF; 404 se disattivato o non del chiamante, 422 se `image` è già un video, 429 con più di 2 video attivi per utente).
  `image` deve essere un'immagine ferma della Gallery; l'originale non si tocca. Il job ha `kind: "video"`, `parent_job_id` =
  l'immagine di partenza, `settings.{seconds, fps: 24, frames, quality, width, height}` (lati multipli di 32, a circa 0,6 o 0,9
  megapixel) e il tag `type:video`. Quando è `completed`, `images` contiene **un file `.mp4`** (`/images/{id}_0.mp4`, H.264
  yuv420p senza audio, con supporto `Range`), non un PNG: il client sceglie il player dall'estensione. Per l'anteprima usare
  `GET /api/generations/{id}/thumbnail?image=…` (restituisce il primo fotogramma). Valutazione, revisioni, upscale e `animate`
  su un video rispondono 422; stelle, nota, nascondi, cestino ed eliminazione definitiva funzionano come per le immagini.
  Tempi misurati su RTX 4090: 3 s a 576×1024 in 75 s, 5 s a 704×1280 in 126 s: la GPU resta occupata per tutta la durata.
  `GET /api/assisted/capabilities` ha il campo nuovo `video: {enabled, api_version, maturity}` (assente = non disponibile):
  mostrare «Animate» solo se `enabled`. Interruttore lato server: `PONY_ENABLE_VIDEO=1` (servono i file Wan 2.2 sul nodo GPU).
- **1.28.0** (2026-12-14, **non additiva**): il checkpoint `"cyberpony"` (CyberRealistic Pony v18) è stato ritirato e il file
  cancellato dal nodo GPU. `POST /api/generate`, `/api/generate/batch`, `/api/edit` e `refine_model` rispondono 422 se `model` è
  `"cyberpony"`, come per `realvis` e `juggernaut`. I job già completati con quel modello restano nello storico e nella Gallery
  (`settings.model` può ancora valere `"cyberpony"`: mostrarlo come modello rimosso, non come errore). I modelli rimasti sono
  `pony`, `wai`, `zimage`, `lustify`, `lustify10`, `klein`. `refine_model` ammette `pony`, `wai`, `lustify`. Il default di
  clip skip per modello non esiste più (nessun checkpoint lo richiede): `clip_skip: null` vale 1.
- **1.29.0** (2026-12-14, additiva): *Animate* passa a **Wan 2.2 14B** (stesso endpoint e stessi campi della 1.27.0, nessuna modifica di forma).
  Cambiano solo i valori: `settings.fps` = **16** (non più 24: i player devono leggere il valore reale dal file, non assumere 24) e
  i fotogrammi sono `seconds × 16 + 1`; la dimensione è circa 0,6 (`standard`, 640×960 in verticale) o 0,9 megapixel (`high`,
  768×1152). Tempi misurati su RTX 4090: 5 s in circa 2 minuti in entrambe le qualità (con i modelli già in memoria si scende).
  I video già creati con il modello precedente restano com'erano (24 fps, `settings.model: "wan22"` in entrambi i casi).
- **1.30.0** (2026-12-14, additiva): *Personas* (personaggi di fantasia, solo adulti). Tabella `personas` per utente (max 30).
  `GET /api/personas` → `[{id, name, age, identity, body, avoid, reference_id, seeds, status, updated}]`;
  `POST /api/personas` e `PUT /api/personas/{id}` con `{name (≤60), age (18-120, 422 sotto 18), identity (≤3000), body (≤3000),
  avoid (≤1000, solo promemoria, non è un filtro), reference_id? (immagine di riferimento dell'utente), seeds? (≤20, 0..2147483647)}`
  (409 se il nome esiste già, 429 oltre 30); `DELETE /api/personas/{id}`. Sessione + CSRF sui POST/PUT/DELETE; tutto privato per utente (404 altrui).
  `POST /api/generate` e ogni job di `/api/generate/batch` accettano `persona: <uuid>`: i segnaposto `{identity}` e `{body}` del `prompt`
  vengono sostituiti col testo della scheda al momento dell'accodamento. Regole: `persona` senza segnaposto nel prompt, o segnaposto senza
  `persona`, danno 422; se il testo espanso supera 4000 caratteri, 422; persona di un altro utente 404. Il job salva il prompt **già espanso**
  (modificare la scheda dopo non cambia i render passati) più `settings.persona` e `settings.scene` (il prompt scritto, con i segnaposto).
  Non vale per `generate/from-reference`, `edit`, `animate` (che parte dal prompt già espanso dell'immagine). Le ricette non conservano `persona`.
  Il Movement di un video era già in `settings.prompt` del job (`kind: "video"`, `parent_job_id` = immagine): il web lo mostra ora nel viewer.
- **1.31.0** (2026-12-16, additiva): *Animate: qualità e fluidità*. `POST /api/generations/{id}/animate` accetta in più:
  `quality: "max"` (come `high` per dimensione, ma senza le LoRA a 4 passi: 20 passi, CFG 3,5; movimento più ampio, **non** pelle più nitida;
  circa 6 volte più lento: 4 s a 768×1152 in 647 s contro 101 s), `smooth: bool` (default `false`: interpolazione RIFE a 32 fps, 2×−1
  fotogrammi; 422 se il file del modello manca sul nodo GPU) e `variations: 1-3` (default 1: job separati con seed consecutivi).
  La risposta ha gli stessi campi di prima più `jobs: [{id, seed}]` (il primo coincide con `id`/`seed` di primo livello). Al massimo 3 video
  attivi per utente (prima 2), `variations` conta nel limite (429 oltre). `settings` dei video: `fps` è quello **del file** (16, o 32 con
  `smooth`), `frames` i fotogrammi del file, nuovi `generated_frames`, `smooth`, `crf`, `lora`, `split`, `shift`. Il file è ora ricodificato
  H.264 con CRF 12 (a parità di clip, circa 5 Mbit/s contro 1,5 Mbit/s: i file pesano 3-4 volte di più). Un client che non invia i campi
  nuovi ottiene gli stessi video di prima, ma con file più pesanti e meno compressi.
- **1.32.0** (2026-12-18, additiva con un punto da gestire nei client): *Personas: personaggi non umani e `{outfit}`*. `POST/PUT /api/personas`
  accettano in più `kind: "person" | "character"` (default `"person"`: le richieste di prima valgono come prima) e `outfit` (≤3000, il
  vestiario fisso: armatura, mantello, fiocco). Per `kind: "person"` l'età resta **obbligatoria e ≥18** (422 altrimenti). Per `"character"`
  (animale, mascotte, creatura: non umano) l'età non c'è: un'età inviata viene ignorata. Il server non può verificare che un testo libero
  descriva davvero un non umano: lo garantiscono il modulo e l'assistente, chi ha forma umana è una `person` adulta. `GET /api/personas` e le
  risposte ora hanno `kind`, `outfit` e **`age` può essere `null`** (solo per i `character`): **i client che decodificano `age` come intero
  obbligatorio devono renderlo opzionale.** `status` è `"fictional, adult, virtual"` per le persone e `"fictional, non-human, virtual"` per i
  personaggi. Nuovo segnaposto `{outfit}` accanto a `{identity}` e `{body}` (stesse regole: 422 se il prompt lo usa senza `persona`, o se
  c'è `persona` e nessun segnaposto). Migrazione del database: la tabella `personas` è ricostruita (age nullable, `kind`, `outfit`), righe e id
  invariati; il rollback è il backup del database. Web: nuova tab «Personas» (elenco, editor, reference, render recenti).
- **1.33.0** (2026-12-18, additiva): *Bozza di una persona dall'assistente*. `POST /api/assisted/persona-drafts` (sessione + CSRF; attiva con la
  stessa capability `prompt_generator` di `POST /api/assisted/prompts`, altrimenti 404) con `{idea: 1-600 caratteri (italiano o inglese),
  kind: "person" | "character"}` → `{name, age, identity, body, outfit, avoid}`. Non salva nulla: è un punto di partenza da correggere e poi
  inviare a `POST /api/personas`. `age` è un intero ≥18 per `person` e `null` per `character` (502 se il modello risponde diversamente).
  Un'idea che parla di minori (parole come child, teen, bambina, minorenne…) dà 422 senza interpellare il modello: è un filtro a elenco, non
  esaustivo, affiancato dal prompt del worker e dai vincoli della persona. Come ogni chiamata dell'assistente aspetta la coda delle immagini
  vuota (409 «GPU busy») e può richiedere fino a circa un minuto (la GPU libera la memoria e carica il modello). `GET /api/assisted/status`
  può ora dire `operation: "persona"`. Web: «Start from an idea» e quattro candidati (job normali con il modello scelto, tramite
  `POST /api/generate/batch`) nella tab Personas; il candidato scelto diventa la reference (`POST /api/references`) e il suo seed entra in `seeds`.
