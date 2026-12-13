"""
Authentication & authorization for Pony Studio.

Design (kept intentionally simple, single-process, SQLite-backed):

- users(id, username, password_hash, role, disabled, created_at, must_change_password)
- sessions(token_hash, user_id, created_at, expires_at, revoked, user_agent, ip)
- api_tokens(id, token_hash, user_id, device_name, created_at, last_used_at, expires_at, revoked)
- app_settings(key, value)  -- holds the "auth_enabled" feature flag

Sessions are opaque random tokens; only their SHA-256 hash is stored, so a
stolen DB dump cannot be replayed as a cookie. The flag `auth_enabled` lets
the wall be prepared and tested without affecting the currently open
deployment until explicitly switched on (see /api/admin/auth/enable).

When auth is DISABLED (default), every request is treated as the bootstrap
admin (PONY_ADMIN_USERNAME, default "admin") for backward compatibility with the pre-auth single-user
behaviour. When ENABLED, every data-touching route requires a valid session
and all data is scoped to request.state.user["id"].

Two parallel auth methods are supported once enabled:
- Browser: HttpOnly session cookie + double-submit CSRF cookie/header.
- Native clients (iOS, etc, see API_CONTRACT.md): `Authorization: Bearer
  <api_token>` header. A bearer token is never auto-attached by anything
  (unlike a cookie), so it is immune to CSRF by construction -- native
  clients never need to fake a browser or carry a CSRF token (see
  require_csrf below).
"""

import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, VerificationError, InvalidHashError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend import config

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "studio.sqlite3"

SESSION_COOKIE = "pony_session"
CSRF_COOKIE = "pony_csrf"
CSRF_HEADER = "x-csrf-token"
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days
API_TOKEN_TTL_SECONDS = 365 * 24 * 3600  # 1 year, revocable any time before that
ADMIN_USERNAME = config.ADMIN_USERNAME

ph = PasswordHasher()

router = APIRouter(prefix="/api/auth")
admin_router = APIRouter(prefix="/api/admin")


@contextmanager
def connect():
    # sqlite3's own context manager only commits/rolls back, it never
    # closes the connection -- see generation.py for the fd-leak this
    # caused. Always close explicitly.
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Schema bootstrap (idempotent, additive-only; never drops existing data)
# ---------------------------------------------------------------------------

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def init_db():
    with connect() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                disabled INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                must_change_password INTEGER NOT NULL DEFAULT 0
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                user_agent TEXT,
                ip TEXT
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS api_tokens (
                id TEXT PRIMARY KEY,
                token_hash TEXT UNIQUE NOT NULL,
                user_id TEXT NOT NULL,
                device_name TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL,
                last_used_at REAL,
                expires_at REAL NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                actor_user_id TEXT,
                action TEXT NOT NULL,
                detail TEXT
            )
        """)

        db.execute("""
            INSERT OR IGNORE INTO app_settings (key, value)
            VALUES ('auth_enabled', 'false')
        """)

        # generations.user_id: additive migration, nullable for old rows.
        columns = {
            row["name"]
            for row in db.execute("PRAGMA table_info(generations)")
        }
        if "user_id" not in columns:
            db.execute(
                "ALTER TABLE generations ADD COLUMN user_id TEXT"
            )


def bootstrap_admin() -> str | None:
    """Create the admin account on first run and assign orphan data to it.

    Returns the freshly generated password ONLY the first time the admin
    account is created (never again, never persisted in plaintext).
    """
    with connect() as db:
        existing = db.execute(
            "SELECT id FROM users WHERE username=?", (ADMIN_USERNAME,)
        ).fetchone()

        if existing:
            return None

        password = secrets.token_urlsafe(18)
        admin_id = str(uuid4())

        db.execute("""
            INSERT INTO users (id, username, password_hash, role, created_at, must_change_password)
            VALUES (?, ?, ?, 'admin', ?, 1)
        """, (admin_id, ADMIN_USERNAME, ph.hash(password), time.time()))

        # Preserve all pre-existing generations: assign to the admin, don't touch anything else.
        db.execute(
            "UPDATE generations SET user_id=? WHERE user_id IS NULL",
            (admin_id,)
        )

        log_audit(db, admin_id, "bootstrap_admin_created", "initial admin account created")

    return password


def log_audit(db, actor_user_id, action, detail=""):
    db.execute(
        "INSERT INTO audit_log (ts, actor_user_id, action, detail) VALUES (?, ?, ?, ?)",
        (time.time(), actor_user_id, action, detail)
    )


def auth_enabled() -> bool:
    with connect() as db:
        row = db.execute(
            "SELECT value FROM app_settings WHERE key='auth_enabled'"
        ).fetchone()
    return bool(row) and row["value"] == "true"


# ---------------------------------------------------------------------------
# Rate limiting (in-memory; single-process app, fine for a homelab)
# ---------------------------------------------------------------------------

_login_attempts: dict[str, list[float]] = {}
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 300


def _check_rate_limit(key: str):
    now = time.time()
    attempts = [t for t in _login_attempts.get(key, []) if now - t < WINDOW_SECONDS]
    _login_attempts[key] = attempts
    if len(attempts) >= MAX_ATTEMPTS:
        raise HTTPException(429, "Too many login attempts, try again later")


def _record_attempt(key: str):
    _login_attempts.setdefault(key, []).append(time.time())


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------

def create_session(user_id: str, request: Request) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    now = time.time()

    with connect() as db:
        db.execute("""
            INSERT INTO sessions (token_hash, user_id, created_at, expires_at, user_agent, ip)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            _hash_token(token), user_id, now, now + SESSION_TTL_SECONDS,
            request.headers.get("user-agent", "")[:300],
            request.client.host if request.client else None
        ))

    # CSRF secret is bound to the session server-side via the token hash,
    # so a copied csrf cookie alone (without the HttpOnly session cookie) is useless.
    return token, csrf


def revoke_session(token: str):
    with connect() as db:
        _revoke_session(db, token)


def _revoke_session(db, token: str):
    db.execute(
        "UPDATE sessions SET revoked=1 WHERE token_hash=?",
        (_hash_token(token),)
    )


def revoke_all_sessions(user_id: str):
    with connect() as db:
        _revoke_all_sessions(db, user_id)


def _revoke_all_sessions(db, user_id: str):
    db.execute(
        "UPDATE sessions SET revoked=1 WHERE user_id=?",
        (user_id,)
    )


def _revoke_all_api_tokens(db, user_id: str):
    db.execute(
        "UPDATE api_tokens SET revoked=1 WHERE user_id=?",
        (user_id,)
    )


def _get_session_user(token: str | None):
    if not token:
        return None

    with connect() as db:
        row = db.execute("""
            SELECT u.id, u.username, u.role, u.disabled
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash=? AND s.revoked=0 AND s.expires_at > ?
        """, (_hash_token(token), time.time())).fetchone()

    if not row or row["disabled"]:
        return None

    return {"id": row["id"], "username": row["username"], "role": row["role"]}


# ---------------------------------------------------------------------------
# API tokens (native clients: iOS, etc -- see API_CONTRACT.md)
# ---------------------------------------------------------------------------

def create_api_token(user_id: str, device_name: str) -> tuple[str, str]:
    """Returns (token_id, raw_token). The raw token is shown to the caller
    exactly once; only its SHA-256 hash is ever persisted."""
    token_id = str(uuid4())
    token = secrets.token_urlsafe(32)
    now = time.time()

    with connect() as db:
        db.execute("""
            INSERT INTO api_tokens (id, token_hash, user_id, device_name, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (token_id, _hash_token(token), user_id, device_name[:200], now, now + API_TOKEN_TTL_SECONDS))

    return token_id, token


def _get_api_token_user(token: str):
    with connect() as db:
        row = db.execute("""
            SELECT u.id, u.username, u.role, u.disabled, t.token_hash
            FROM api_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash=? AND t.revoked=0 AND t.expires_at > ?
        """, (_hash_token(token), time.time())).fetchone()

        if not row or row["disabled"]:
            return None

        db.execute(
            "UPDATE api_tokens SET last_used_at=? WHERE token_hash=?",
            (time.time(), row["token_hash"])
        )

    return {"id": row["id"], "username": row["username"], "role": row["role"]}


def _extract_bearer_token(headers) -> str | None:
    value = headers.get("authorization", "")
    if value.lower().startswith("bearer "):
        return value[7:].strip() or None
    return None


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

async def current_user(
    request: Request,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> dict:
    if not auth_enabled():
        # Backward-compatible single-user mode: everything belongs to admin.
        with connect() as db:
            row = db.execute(
                "SELECT id, username, role FROM users WHERE username=?",
                (ADMIN_USERNAME,)
            ).fetchone()
        if row:
            return {"id": row["id"], "username": row["username"], "role": row["role"]}
        raise HTTPException(500, "Admin account missing; run bootstrap")

    bearer = _extract_bearer_token(request.headers)
    if bearer:
        user = _get_api_token_user(bearer)
        if not user:
            raise HTTPException(401, "Invalid or expired API token")
        return user

    user = _get_session_user(session_token)
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


async def ws_current_user(websocket) -> dict | None:
    """Same resolution as current_user, but for a WebSocket handshake
    (no Depends/Cookie() support needed; reads the raw cookie jar).
    Native clients that can't set a custom Authorization header on the
    WS handshake may pass `?token=<api_token>` instead."""
    if not auth_enabled():
        with connect() as db:
            row = db.execute(
                "SELECT id, username, role FROM users WHERE username=?",
                (ADMIN_USERNAME,)
            ).fetchone()
        return {"id": row["id"], "username": row["username"], "role": row["role"]} if row else None

    bearer = _extract_bearer_token(websocket.headers) or websocket.query_params.get("token")
    if bearer:
        return _get_api_token_user(bearer)

    token = websocket.cookies.get(SESSION_COOKIE)
    return _get_session_user(token)


async def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Admin privileges required")
    return user


def require_csrf(request: Request, csrf_cookie: str | None = Cookie(default=None, alias=CSRF_COOKIE)):
    if not auth_enabled():
        return
    if _extract_bearer_token(request.headers):
        # Bearer tokens are never auto-attached by a browser (unlike a
        # cookie), so they can't be forged by a third-party page: immune
        # to CSRF by construction. Native clients never need to carry a
        # CSRF token -- see API_CONTRACT.md.
        return
    header_token = request.headers.get(CSRF_HEADER)
    if not csrf_cookie or not header_token or not secrets.compare_digest(csrf_cookie, header_token):
        raise HTTPException(403, "CSRF validation failed")


# ---------------------------------------------------------------------------
# Routes: login / logout / me
# ---------------------------------------------------------------------------

class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class PasswordChangeBody(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=200)


def _set_session_cookies(response: Response, token: str, csrf: str):
    response.set_cookie(
        SESSION_COOKIE, token,
        httponly=True, secure=True, samesite="lax",
        max_age=SESSION_TTL_SECONDS, path="/"
    )
    response.set_cookie(
        CSRF_COOKIE, csrf,
        httponly=False, secure=True, samesite="lax",
        max_age=SESSION_TTL_SECONDS, path="/"
    )


@router.post("/login")
async def login(body: LoginBody, request: Request, response: Response):
    rl_key = f"{request.client.host if request.client else '?'}:{body.username.lower()}"
    _check_rate_limit(rl_key)

    with connect() as db:
        row = db.execute(
            "SELECT * FROM users WHERE username=?", (body.username,)
        ).fetchone()

    if not row:
        _record_attempt(rl_key)
        raise HTTPException(401, "Invalid username or password")

    try:
        ph.verify(row["password_hash"], body.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        _record_attempt(rl_key)
        raise HTTPException(401, "Invalid username or password")

    if row["disabled"]:
        raise HTTPException(403, "Account disabled")

    if ph.check_needs_rehash(row["password_hash"]):
        with connect() as db:
            db.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (ph.hash(body.password), row["id"])
            )

    token, csrf = create_session(row["id"], request)
    _set_session_cookies(response, token, csrf)

    with connect() as db:
        log_audit(db, row["id"], "login", f"from {request.client.host if request.client else '?'}")

    return {
        "id": row["id"], "username": row["username"], "role": row["role"],
        "must_change_password": bool(row["must_change_password"])
    }


@router.post("/logout")
async def logout(
    response: Response,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    if session_token:
        revoke_session(session_token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
async def me(user: dict = Depends(current_user)):
    return {**user, "auth_enabled": auth_enabled()}


# ---------------------------------------------------------------------------
# API tokens: native-client login (iOS, etc). See API_CONTRACT.md.
# ---------------------------------------------------------------------------

class TokenLoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    device_name: str = Field(default="", max_length=200)


@router.post("/tokens")
async def create_token(body: TokenLoginBody, request: Request):
    """Credential-based login for native clients: returns a long-lived,
    individually revocable bearer token instead of a cookie. No CSRF is
    involved -- this endpoint is itself exempt (there is no session yet
    to protect) and every subsequent request authenticated with the
    returned token skips CSRF too (see require_csrf)."""
    rl_key = f"{request.client.host if request.client else '?'}:token:{body.username.lower()}"
    _check_rate_limit(rl_key)

    with connect() as db:
        row = db.execute(
            "SELECT * FROM users WHERE username=?", (body.username,)
        ).fetchone()

    if not row:
        _record_attempt(rl_key)
        raise HTTPException(401, "Invalid username or password")

    try:
        ph.verify(row["password_hash"], body.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        _record_attempt(rl_key)
        raise HTTPException(401, "Invalid username or password")

    if row["disabled"]:
        raise HTTPException(403, "Account disabled")

    token_id, token = create_api_token(row["id"], body.device_name)

    with connect() as db:
        log_audit(db, row["id"], "create_api_token", body.device_name or token_id)

    return {
        "id": token_id,
        "token": token,  # shown once; store it in the Keychain and never ask again
        "user": {"id": row["id"], "username": row["username"], "role": row["role"]},
        "expires_at": time.time() + API_TOKEN_TTL_SECONDS
    }


@router.get("/tokens")
async def list_tokens(user: dict = Depends(current_user)):
    """List the current user's own API tokens (never the raw token
    value -- only what's needed to tell devices apart and revoke one)."""
    with connect() as db:
        rows = db.execute("""
            SELECT id, device_name, created_at, last_used_at, expires_at, revoked
            FROM api_tokens WHERE user_id=? ORDER BY created_at DESC
        """, (user["id"],)).fetchall()
    return [dict(r) for r in rows]


@router.delete("/tokens/{token_id}", dependencies=[Depends(require_csrf)])
async def revoke_token(token_id: str, user: dict = Depends(current_user)):
    """Revoke one of the current user's own tokens (e.g. "sign out this
    device"). Works the same whether the caller is on the web (cookie +
    CSRF) or on a native client (bearer token, CSRF-exempt)."""
    with connect() as db:
        updated = db.execute(
            "UPDATE api_tokens SET revoked=1 WHERE id=? AND user_id=?",
            (token_id, user["id"])
        )
        if updated.rowcount == 0:
            raise HTTPException(404, "Token not found")
        log_audit(db, user["id"], "revoke_api_token", token_id)
    return {"ok": True}


@router.post("/change-password", dependencies=[Depends(require_csrf)])
async def change_password(body: PasswordChangeBody, user: dict = Depends(current_user)):
    with connect() as db:
        row = db.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()

        try:
            ph.verify(row["password_hash"], body.current_password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            raise HTTPException(401, "Current password is incorrect")

        db.execute(
            "UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?",
            (ph.hash(body.new_password), user["id"])
        )
        _revoke_all_sessions(db, user["id"])
        _revoke_all_api_tokens(db, user["id"])
        log_audit(db, user["id"], "change_password")

    return {"ok": True}


# ---------------------------------------------------------------------------
# Admin routes: user management, session revocation, audit log, feature flag
# ---------------------------------------------------------------------------

class CreateUserBody(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    role: str = Field(default="user", pattern=r"^(admin|user)$")


class SetDisabledBody(BaseModel):
    disabled: bool


@admin_router.get("/users", dependencies=[Depends(require_admin)])
async def list_users():
    with connect() as db:
        rows = db.execute(
            "SELECT id, username, role, disabled, created_at, must_change_password FROM users ORDER BY created_at"
        ).fetchall()
    return [dict(r) for r in rows]


@admin_router.post("/users", dependencies=[Depends(require_csrf)])
async def create_user(body: CreateUserBody, admin: dict = Depends(require_admin)):
    user_id = str(uuid4())
    temp_password = secrets.token_urlsafe(12)

    with connect() as db:
        existing = db.execute(
            "SELECT id FROM users WHERE username=?", (body.username,)
        ).fetchone()
        if existing:
            raise HTTPException(409, "Username already exists")

        db.execute("""
            INSERT INTO users (id, username, password_hash, role, created_at, must_change_password)
            VALUES (?, ?, ?, ?, ?, 1)
        """, (user_id, body.username, ph.hash(temp_password), body.role, time.time()))

        log_audit(db, admin["id"], "create_user", body.username)

    # Returned once; admin is responsible for relaying it to the user securely.
    return {"id": user_id, "username": body.username, "temporary_password": temp_password}


@admin_router.patch("/users/{user_id}/disabled", dependencies=[Depends(require_csrf)])
async def set_user_disabled(user_id: str, body: SetDisabledBody, admin: dict = Depends(require_admin)):
    if user_id == admin["id"] and body.disabled:
        raise HTTPException(400, "Cannot disable your own account")

    with connect() as db:
        updated = db.execute(
            "UPDATE users SET disabled=? WHERE id=?",
            (1 if body.disabled else 0, user_id)
        )
        if updated.rowcount == 0:
            raise HTTPException(404, "User not found")
        if body.disabled:
            _revoke_all_sessions(db, user_id)
            _revoke_all_api_tokens(db, user_id)
        log_audit(db, admin["id"], "set_disabled", f"{user_id}={body.disabled}")

    return {"ok": True}


@admin_router.post("/users/{user_id}/reset-password", dependencies=[Depends(require_csrf)])
async def admin_reset_password(user_id: str, admin: dict = Depends(require_admin)):
    temp_password = secrets.token_urlsafe(12)

    with connect() as db:
        updated = db.execute(
            "UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?",
            (ph.hash(temp_password), user_id)
        )
        if updated.rowcount == 0:
            raise HTTPException(404, "User not found")
        _revoke_all_sessions(db, user_id)
        _revoke_all_api_tokens(db, user_id)
        log_audit(db, admin["id"], "reset_password", user_id)

    return {"temporary_password": temp_password}


@admin_router.get("/audit-log", dependencies=[Depends(require_admin)])
async def get_audit_log(limit: int = 200):
    limit = max(1, min(limit, 1000))
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


class AuthFlagBody(BaseModel):
    enabled: bool


@admin_router.post("/auth/flag", dependencies=[Depends(require_csrf)])
async def set_auth_flag(body: AuthFlagBody, admin: dict = Depends(require_admin)):
    with connect() as db:
        db.execute(
            "UPDATE app_settings SET value=? WHERE key='auth_enabled'",
            ("true" if body.enabled else "false",)
        )
        log_audit(db, admin["id"], "set_auth_flag", str(body.enabled))
    return {"auth_enabled": body.enabled}
