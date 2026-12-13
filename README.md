<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo/p3-lockup-color-on-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/brand/logo/p3-lockup-color-on-light.svg">
    <img alt="Piko Picture Pipeline" src="docs/brand/logo/p3-lockup-color-on-dark.svg" width="420">
  </picture>
</p>

<p align="center"><b>Freedom to generate.</b></p>

# Piko Picture Pipeline (P³)

Studio privato di immagini AI che gira sulla tua GPU: generazione con coda persistente, galleria con cestino, ritocco di zone
(maschere con SAM 3), modifica di una foto, upscale 2×/4× con dettaglio, ricette, confronto tra modelli, assistenti opzionali
(prompt, valutazione, correzione automatica dei volti) e più utenti con dati separati. Tutto resta sul tuo computer. App web e
app iPhone/iPad (repo separato `piko-picture-pipeline-ios`).

**Installazione, modelli e dove metterli:** [`docs/INSTALL.md`](docs/INSTALL.md). Design system: [`docs/brand/DESIGN-SYSTEM.md`](docs/brand/DESIGN-SYSTEM.md).
Contratto API: [`API_CONTRACT.md`](API_CONTRACT.md).

Licenza: [MIT](LICENSE). I modelli hanno licenze proprie, alcune non commerciali (FLUX.2 klein): [`NOTICE.md`](NOTICE.md).

## Requisiti

- Python 3.14 + venv in `.venv/`
- Node/npm
- ComfyUI raggiungibile su `127.0.0.1:18188` (via tunnel SSH) con i modelli al loro posto: vedi [`docs/INSTALL.md`](docs/INSTALL.md)

## Setup locale

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt   # fastapi, uvicorn, httpx, websockets, pydantic, pillow, argon2-cffi
```

```bash
cd frontend
npm install
npm run build   # produce frontend/dist/, servito da FastAPI
```

## Esecuzione

In produzione gira come servizio systemd utente:

```bash
systemctl --user start|stop|restart pony-studio
journalctl --user -u pony-studio -n 100 --no-pager
```

In locale, senza systemd:

```bash
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8200
```

## Test

```bash
.venv/bin/pytest backend/test_auth.py -v
```

`backend/test_generation.py` NON è un test automatico: è uno script manuale
che genera davvero due immagini contro ComfyUI (richiede il nodo GPU online).

## Primo accesso con autenticazione attiva

L'account amministratore (`PONY_ADMIN_USERNAME`, predefinito `admin`) viene creato automaticamente al primo
avvio con una password temporanea stampata **una sola volta** nei log:

```bash
journalctl --user -u pony-studio -n 50 --no-pager | grep -A2 "Temporary password"
```

Cambiala subito con `POST /api/auth/change-password`. Vedi `SECURITY.md` per
il modello di sicurezza completo e come attivare il login wall.

## Deployment

L'app è raggiungibile privatamente via Tailscale Serve, solo dalla tailnet:
`https://<host>.<tailnet>.ts.net:10017/` (`:10017 → 127.0.0.1:8200`).
La porta 443 non è pubblicata.

Non esporre mai FastAPI o ComfyUI pubblicamente, non usare Tailscale Funnel,
non aprire porte sul router.
