# Piko Picture Pipeline — Contesto tecnico

Piattaforma privata self-hosted per generazione immagini SDXL (Pony Diffusion
V6 XL, WAI Illustrious SDXL) via ComfyUI, con coda persistente, galleria
paginata, rating a 5 stelle, upscale AI, autenticazione multiutente (web +
client nativi) e — in costruzione — una pipeline AI assistita (prompt
generator, image evaluator, corrector, masker).

## Squadra e ownership (dal 2026-12-09)

- **Nappi** (io): `backend/`, `frontend/`, migrazioni DB, contratto API,
  servizi AI, test backend/web.
- **Giovanni**: app Apple (iPhone, iPad, Mac nativo) in un repository separato, non in questo. Consuma
  `API_CONTRACT.md` — non modifico il suo codice senza coordinamento.
- **Luca**: infrastruttura (homelab, GPU node, `pcctl`).

## Infrastruttura

| Componente | Dove | Note |
|---|---|---|
| App FastAPI | macchina APP, `127.0.0.1:8200` | systemd user service `pony-studio.service` |
| ComfyUI | nodo GPU remoto, RTX 4090 24GB, 32GB RAM | porta `127.0.0.1:18188` via tunnel |
| Tunnel | `comfyui-tunnel.service` sulla macchina APP | SSH, auto-reconnect |
| Accesso remoto | Tailscale Serve → `127.0.0.1:8200` | HTTPS gestito da Tailscale; niente Funnel, niente porte aperte |
| DB | `data/studio.sqlite3` | SQLite, nessun server esterno |
| Immagini | `outputs/` | servite da `backend.routers.images.serve_image`, autenticato |

Pony Studio deve usare **solo** `http://127.0.0.1:18188` per ComfyUI.

## Stack

- Backend: FastAPI, Uvicorn, SQLite, httpx, websockets, Pydantic, Pillow, Argon2id (`argon2-cffi`)
- Frontend: React 19 + TypeScript + Vite, Lucide React, CSS custom (dark mode, accenti viola `#a78bfa`/`#8056df`)
- Build frontend in `frontend/dist/`, servito direttamente da FastAPI

## Struttura backend (dopo lo split architetturale)

```
backend/
├── main.py, config.py, state.py, database.py, models.py, auth.py
├── services/{comfyui,gallery}.py
├── routers/{generations,images}.py
└── generation.py   (shim di compatibilità)
```
Vedi `ARCHITECTURE.md` per i dettagli e le insidie (stato condiviso tra
moduli, perché serve attribute access e non `from x import y`).

## Stato dell'autenticazione (importante)

Il flag `app_settings.auth_enabled` è **attivo in produzione** dal
2026-12-09. Due metodi paralleli:

- **Browser**: cookie di sessione + CSRF double-submit.
- **Client nativi (iOS)**: `POST /api/auth/tokens` → bearer token di lunga
  durata, mai CSRF (esente per costruzione — vedi `API_CONTRACT.md` e
  `SECURITY.md`).

Isolamento dati per `user_id` su generazioni/galleria/immagini, anche per
l'amministratore (non entra automaticamente nelle gallerie altrui).

## Contratto API per il client nativo

`API_CONTRACT.md` è la fonte di verità per Giovanni: autenticazione,
stati dei job, forma delle risposte, eventi WebSocket, paginazione,
codici di errore. `openapi.json` è lo schema FastAPI esportato (rigenera
con il comando in fondo a `API_CONTRACT.md` quando cambiano le route).
Ogni modifica incompatibile va annunciata esplicitamente, non solo
scritta nel changelog.

## Pipeline AI (in costruzione, non ancora implementata)

Moduli previsti: Prompt Generator, Image Evaluator, Image Corrector,
Image Masker, coordinati da uno Studio Orchestrator (modalità Manual →
Assisted → Auto Studio). Nessun modello locale scaricato finché le scelte
non sono state presentate e approvate — vedi `ROADMAP.md`.

## Comandi utili

```bash
systemctl --user status|restart pony-studio
journalctl --user -u pony-studio -n 100 --no-pager
.venv/bin/pytest backend/test_auth.py -v
cd frontend && npm run build
```
