# Architettura

## Struttura del backend (dal 2026-12-09, seconda iterazione)

```text
backend/
├── main.py                  FastAPI app, lifespan, /api/status|models|queue|gpu
├── config.py                ROOT, COMFY, DB, OUTPUT, MODELS (unica fonte di verità)
├── state.py                 gpu_state, progress_data, missing_since (mutabile, condiviso)
├── database.py               connect() + init_schema() (tutte le migrazioni generations/*)
├── models.py                 Generation, PromptBatch, UpscaleRequest, GalleryUpdate
├── auth.py                   users/sessions/CSRF/audit, invariato dalla prima iterazione
├── services/
│   ├── comfyui.py             workflow graphs, dispatch/collect/worker_tick, queue_worker,
│   │                          telemetry_worker, progress_worker (WS verso ComfyUI)
│   └── gallery.py             update_job, serialize, snapshot, enqueue, get_source,
│                              create_upscale_job, apply_gallery_update, batch_progress
├── routers/
│   ├── generations.py         /api/generate[/batch], /api/generations, /api/.../upscale,
│   │                          /api/.../gallery, WS /api/ws
│   └── images.py              GET /images/{filename} (autenticato, ACL per proprietario)
├── generation.py              shim di compatibilità: re-esporta router/images_router/
│                              queue_worker/telemetry_worker/progress_worker per main.py
└── test_auth.py               9 test: auth, CSRF, rate limit, isolamento 2 utenti, IDOR
```

**Perché uno shim e non un cambio diretto in `main.py`**: `backend/generation.py`
ora si limita a re-esportare i nomi che `main.py` già importava
(`router`, `images_router`, `queue_worker`, `telemetry_worker`,
`progress_worker`) — zero modifiche a `main.py`, superficie di rischio
minima per lo split.

**Attenzione allo stato condiviso tra moduli**: `config.DB`/`config.OUTPUT`
e `state.gpu_state` sono letti via *attribute access* (`config.DB`,
`state.gpu_state`), mai con `from backend.config import DB` — un `import`
diretto del nome copierebbe il valore al momento dell'import e non
vedrebbe più le riassegnazioni successive (es. `config.DB = altro_path`
nei test, o `state.gpu_state = nuovo_stato` in `telemetry_worker`). Rotto
questo principio in un refactor futuro, i test che puntano a un DB
temporaneo smettono di funzionare silenziosamente (continuano a scrivere
sul DB di produzione). `progress_data`/`missing_since` invece sono sempre
mutati in-place (`.setdefault`/`.pop`/`.clear`), mai riassegnati, quindi
per quelli l'import diretto del nome è sicuro.

## Struttura del backend (dal 2026-12-09, prima iterazione, superata)

~~`backend/generation.py` (monolitico, da valutare uno split quando si
affronta...)~~ — fatto, vedi sopra.

## Flusso di una generazione

```
Browser --POST /api/generate--> FastAPI --INSERT state=waiting--> SQLite
                                     |
                                     v
                services.comfyui.queue_worker() (loop 1s, in-process)
                                     |
                       worker_tick(): collect() risultati pendenti,
                       poi dispatch() del prossimo job 'waiting'
                                     |
                                     v
                     httpx.AsyncClient --POST /prompt--> ComfyUI (via tunnel SSH :18188)
                                     |
                       poll /history/{id} finché completed/error
                                     |
                       salva PNG in outputs/, UPDATE state=completed
```

La coda è **globale** (una GPU condivisa, un job alla volta): non esiste
coda "per utente" a livello di elaborazione, solo a livello di vista
(ogni utente vede e genera solo i propri job via `generations.user_id`).

## WebSocket

`/api/ws` (richiede sessione se `auth_enabled=true`) invia snapshot
differenziali (solo quando il JSON cambia) di: jobs dell'utente, stato GPU,
progresso batch. Il progresso di sampling arriva da una seconda connessione
WebSocket interna del backend verso ComfyUI (`progress_worker`,
`ws://127.0.0.1:18188/ws`), condivisa da tutti i client — non apre una
connessione ComfyUI per browser.

## Database (SQLite, `data/studio.sqlite3`)

- `generations`: un job (generazione o upscale). `user_id` aggiunto con
  l'auth (migrazione additiva, nullable per righe pre-esistenti, poi
  assegnate al bootstrap admin).
- `image_gallery`: rating 0–5, note, hidden/deleted per immagine.
- `image_feedback`: vecchio sistema like/dislike, ancora presente per
  compatibilità (da deprecare — vedi ROADMAP).
- `users`, `sessions`, `app_settings`, `audit_log`: introdotte con l'auth.

Tutte le funzioni che toccano il DB usano `connect()` come
`with connect() as db: ...`. **Importante**: `connect()` è un
`@contextmanager` che chiude sempre la connessione nel `finally` — il
protocollo nativo di `sqlite3.Connection` gestisce solo commit/rollback, non
chiude mai il file descriptor (causa di un leak fd risolto il 2026-12-09,
vedi CHANGELOG). Non richiamare `connect()` annidato dentro un `with
connect()` già aperto: usa le varianti `_xxx(db, ...)` che accettano la
connessione del chiamante (vedi `_revoke_session`/`_revoke_all_sessions` in
`auth.py` come pattern).

## Autenticazione

- `backend/auth.py`: tabelle, Argon2id, sessioni opache (solo l'hash SHA-256
  del token è salvato), CSRF double-submit cookie, rate limiting login
  in-memory, audit log.
- Flag `app_settings.auth_enabled` (default false): quando false,
  `current_user()` risolve sempre al bootstrap admin, per compatibilità con
  l'uso singolo-utente preesistente. Quando true, richiede sessione valida
  ovunque.
- Isolamento dati: ogni query che legge/scrive `generations`,
  `image_gallery`, `image_feedback` è filtrata per `user_id`. Le immagini
  sono servite da `GET /images/{filename}` (non più da `StaticFiles`
  pubblico) con controllo di proprietà — l'amministratore NON bypassa
  questo controllo sulle gallerie altrui.
- WebSocket: autenticato leggendo il cookie di sessione prima di
  `ws.accept()` (`ws_current_user`); chiude con code 4401 se non autorizzato.

## Frontend

`frontend/src/App.tsx` (monolitico, da valutare uno split in
componenti/hooks quando si affronta l'AuthGate — vedi ROADMAP). Nessuna
modifica frontend ancora fatta per il login: l'app funziona identica a
prima finché `auth_enabled=false`.

## Decisioni architetturali significative

- **2026-12-09**: fix leak file descriptor in `connect()` (contextmanager
  sqlite3 non chiudeva la connessione).
- **2026-12-09**: introdotto sistema account (users/sessions/CSRF/audit),
  dietro feature flag disattivato di default per non rompere l'uso attuale
  senza login. Isolamento dati basato su `user_id`, non su righe duplicate
  per utente (una sola tabella `generations` condivisa, filtrata).
- **2026-12-09**: rimossa la mount `StaticFiles` pubblica su `/images`,
  sostituita con una route autenticata con controllo di proprietà per
  immagine.
- **2026-12-09 (terza iterazione)**: split di `generation.py` (1176 righe)
  in `config.py`/`state.py`/`database.py`/`models.py` +
  `services/{comfyui,gallery}.py` + `routers/{generations,images}.py`,
  con `generation.py` ridotto a uno shim di compatibilità. Nessuna
  modifica a `main.py`. Verificato con: 9 test automatici invariati,
  import reale dell'app, fumo-test completo (login, generazioni, immagini,
  admin panel, GPU telemetry) su una copia della produzione su porta
  separata, verifica visiva in browser, poi deploy con fd stabili sotto
  60s di traffico reale.
