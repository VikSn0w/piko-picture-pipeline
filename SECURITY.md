# Sicurezza

## Modello di minaccia

Piko Picture Pipeline (ex Pony Studio) è esposto solo sulla tailnet privata di Vittorio (Tailscale
Serve, HTTPS gestito da Tailscale). Non è raggiungibile da internet
pubblico. La minaccia principale è: altri dispositivi/persone sulla
tailnet che non dovrebbero vedere prompt, immagini o cronologia di altri
utenti.

## Stato attuale (da leggere con attenzione)

Il flag `app_settings.auth_enabled` è **disattivato di default**. Finché
resta così:

- **Nessun login è richiesto.** Ogni richiesta è trattata come l'account
  admin bootstrap (`PONY_ADMIN_USERNAME`, predefinito `admin`) (modalità back-compat con il comportamento
  precedente, mono-utente).
- Questo NON è diverso dall'esposizione di prima del 2026-12-09: è lo
  stato "as-is" preservato apposta per non rompere l'uso quotidiano finché
  non esiste una UI di login (vedi ROADMAP).
- Attivarlo richiede un salto deliberato: login reale + chiamata admin.

## Come attivare il login wall

```bash
# 1. Login con l'account bootstrap (password nei log al primo avvio,
#    vedi README "Primo accesso")
curl -c cookies.txt -X POST https://<tailnet-host>/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"<temporary password dai log>"}'

# 2. Cambiare subito la password
curl -b cookies.txt -X POST https://<tailnet-host>/api/auth/change-password \
  -H "Content-Type: application/json" -H "x-csrf-token: <cookie pony_csrf>" \
  -d '{"current_password":"...","new_password":"..."}'

# 3. Attivare l'auth per tutti
curl -b cookies.txt -X POST https://<tailnet-host>/api/admin/auth/flag \
  -H "Content-Type: application/json" -H "x-csrf-token: <cookie pony_csrf>" \
  -d '{"enabled": true}'
```

**Attenzione**: una volta attivato, il frontend attuale non ha ancora una
schermata di login (vedi ROADMAP) — tutte le chiamate API senza sessione
valida risponderanno 401. Non attivare in produzione finché l'`AuthGate`
frontend non è pronto, a meno di usare solo le API direttamente.

## Garanzie implementate

- **Password**: Argon2id (`argon2-cffi`), rehash automatico se i parametri
  cambiano. Nessuna password in chiaro salvata, nessuna credenziale
  hardcoded nel codice.
- **Sessioni (browser)**: token opachi casuali (`secrets.token_urlsafe(32)`),
  solo l'hash SHA-256 è in DB — un dump del database non permette di
  impersonare nessuno. Cookie `HttpOnly`, `Secure`, `SameSite=Lax`,
  TTL 30 giorni, revocabili singolarmente o per utente (es. al cambio
  password, alla disabilitazione account).
- **Token API (client nativi — iOS, ecc.)**: stesso principio delle
  sessioni (token opaco, solo hash salvato), ma trasportati via header
  `Authorization: Bearer`, mai in un cookie. TTL 1 anno, revocabili
  singolarmente (`DELETE /api/auth/tokens/{id}`) senza invalidare le altre
  sessioni/dispositivi dello stesso utente. Vedi `API_CONTRACT.md`.
- **CSRF**: doppio cookie (uno `HttpOnly` di sessione, uno leggibile
  `pony_csrf`) + header obbligatorio su ogni POST/PATCH quando l'auth è
  attiva — **ma solo per il flusso a cookie**. Le richieste autenticate con
  `Authorization: Bearer` sono esenti per costruzione: un bearer token non
  viene mai allegato automaticamente da un browser/pagina terza (a
  differenza di un cookie), quindi non può essere sfruttato da un sito
  malevolo per impersonare l'utente — è esattamente il motivo per cui un
  client nativo non deve mai fingersi un browser o portarsi dietro un
  token CSRF.
- **Rate limiting**: 5 tentativi di login (o di richiesta token) falliti
  per 5 minuti, per combinazione IP+username.
- **Isolamento dati**: ogni riga di `generations`/`image_gallery`/
  `image_feedback` è legata a un `user_id`; tutte le query sono filtrate.
  Le immagini sono servite da una route che verifica la proprietà prima di
  restituire il file — **inclusi gli amministratori**: l'admin gestisce
  account, non entra automaticamente nelle gallerie private altrui.
- **IDOR/path traversal**: ID di job altrui su endpoint propri → 404 (non
  403, per non confermare l'esistenza); nomi file immagine validati con
  `Path(filename).name` e risoluzione dentro `outputs/` prima di servire.
- **Account disabilitati**: login rifiutato, sessioni esistenti revocate.
- **Security headers**: CSP, X-Frame-Options, X-Content-Type-Options,
  Referrer-Policy su ogni risposta.
- **Audit log**: creazione utenti, disabilitazione, reset password, cambi
  del flag auth, login — tabella `audit_log`, consultabile da
  `GET /api/admin/audit-log`.

## Verificato con test automatici

`backend/test_auth.py` (12 test, tutti verdi, eseguiti contro DB/output
temporanei — mai contro i dati reali):
login corretto/errato, rate limiting, CSRF obbligatorio quando l'auth è
attiva, account disabilitato non può loggarsi, isolamento completo tra due
utenti (incluso che l'admin non vede/non modifica i job di un altro
utente), path traversal bloccato sul serving immagini, paginazione
cronologia galleria, **login/uso/revoca di un token API nativo** (incluso
che un token è esente da CSRF e che la disabilitazione account revoca
anche i token, non solo le sessioni cookie).

## Non ancora implementato (vedi ROADMAP)

- UI di login frontend.
- Limiti di dimensione payload a livello applicativo (oggi delegati a
  Uvicorn/default).
- Quote di generazione per utente, fairness della coda.
- Scadenza sessioni configurabile da admin (oggi fissa a 30 giorni nel
  codice).

## Gestione account — procedure rapide

- **Creare un utente** (da admin loggato): `POST /api/admin/users` →
  risponde con una password temporanea mostrata una sola volta; relayarla
  all'utente fuori banda (non via email in chiaro se evitabile).
- **Disabilitare**: `PATCH /api/admin/users/{id}/disabled {"disabled": true}`
  — revoca anche tutte le sessioni attive di quell'utente.
- **Reset password forzato**: `POST /api/admin/users/{id}/reset-password`.
- **Non si può disabilitare il proprio account admin** (controllo lato
  server, evita self-lockout).
