"""Optional multi-user mode (LEGALRAG_AUTH=1): PBKDF2 password hashing, HMAC-signed session cookies,
login throttling, and an ASGI middleware that attaches the current user to each request."""
import base64
import contextvars
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

AUTH_ON = os.getenv("LEGALRAG_AUTH", "0") == "1"
COOKIE = "ll_session"
TTL = 60 * 60 * 12
current_user: contextvars.ContextVar = contextvars.ContextVar("current_user", default=None)
_attempts = {}


def _secret(data_dir: Path) -> bytes:
    env = os.getenv("LEGALRAG_SECRET")
    if env:
        return env.encode()
    p = data_dir / "secret.key"
    if not p.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        p.write_text(secrets.token_hex(32))
    return p.read_text().encode()


def hash_password(pw: str, salt: Optional[bytes] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()


def verify_password(pw: str, stored: str) -> bool:
    try:
        salt_b64, _ = stored.split("$")
        return hmac.compare_digest(hash_password(pw, base64.b64decode(salt_b64)), stored)
    except Exception:
        return False


def make_token(user_id: int, key: bytes, ttl: int = TTL) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"u": user_id, "e": int(time.time()) + ttl}).encode()).decode()
    sig = hmac.new(key, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def parse_token(token: str, key: bytes) -> Optional[int]:
    try:
        body, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(hmac.new(key, body.encode(), hashlib.sha256).hexdigest(), sig):
            return None
        data = json.loads(base64.urlsafe_b64decode(body.encode()))
        return int(data["u"]) if data["e"] > time.time() else None
    except Exception:
        return None


def throttled(name: str, limit: int = 6, window: int = 60) -> bool:
    now = time.time()
    hist = [t for t in _attempts.get(name, []) if now - t < window]
    _attempts[name] = hist
    return len(hist) >= limit


def note_failure(name: str):
    _attempts.setdefault(name, []).append(time.time())


def valid_username(u: str) -> bool:
    return 3 <= len(u) <= 32 and all(c.isalnum() or c in "._-" for c in u)


class AuthMiddleware:
    """Pure-ASGI so contextvars set here are visible inside threadpool handlers."""
    OPEN = ("/api/auth/", "/api/status", "/static/", "/favicon")

    def __init__(self, app, db, data_dir: Path):
        self.app, self.db, self.key = app, db, _secret(data_dir)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        user = None
        cookies = dict(c.split("=", 1) for c in (dict(scope["headers"]).get(b"cookie", b"").decode().split("; ")) if "=" in c)
        if AUTH_ON:
            uid = parse_token(cookies.get(COOKIE, "").strip('"'), self.key)
            row = self.db.get_user_by_id(uid) if uid else None
            user = {"id": row["id"], "username": row["username"], "admin": bool(row["is_admin"])} if row else None
            path = scope["path"]
            if user is None and path.startswith("/api/") and not path.startswith(self.OPEN):
                body = json.dumps({"error": "Please sign in.", "auth": True}).encode()
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json")]})
                return await send({"type": "http.response.body", "body": body})
        else:
            user = {"id": "local", "username": "local", "admin": True}
        tok = current_user.set(user)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user.reset(tok)
