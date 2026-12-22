"""Secrets, tokens and auth decorators."""
import base64
import hashlib
import hmac
import json
import secrets
from functools import wraps

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, jsonify, request, session
from werkzeug.security import check_password_hash

from . import db, ratelimit, totp


def fernet() -> Fernet:
    digest = hashlib.sha256(current_app.secret_key.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return fernet().encrypt(value.encode()).decode() if value else ""


def decrypt(value: str) -> str:
    if not value:
        return ""
    try:
        return fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return ""


def new_token(nbytes=24) -> str:
    return secrets.token_urlsafe(nbytes)


def new_hexkey(nbytes=16) -> str:
    return secrets.token_hex(nbytes)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_invite_code() -> str:
    # lisible et facile à dicter : 4 blocs de 4, sans caractères ambigus
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    raw = "".join(secrets.choice(alphabet) for _ in range(16))
    return "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def configured() -> bool:
    return db.setting(db.get(), "configured") == "1"


def _fingerprint(row) -> str:
    return hash_token(row["password_hash"] + (row["totp_secret"] or "") + (row["session_salt"] or ""))[:16]


def start_session(row):
    session.clear()
    session["uid"] = row["id"]
    session["fp"] = _fingerprint(row)  # changer de mot de passe ou de 2FA ferme les autres sessions
    session.permanent = True


def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    row = db.get().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row or row["banned"] or not same(session.get("fp"), _fingerprint(row)):
        session.clear()
        return None
    return row


def second_factor(row, code):
    """None if this account has no 2FA or the code is right, otherwise (message, status).
    Every route that accepts a password must call this."""
    if not row["totp_secret"]:
        return None
    if not str(code or "").strip():
        return "Code de double authentification requis", 401
    wait = current_app.codes.take(row["id"])
    if wait:
        return ratelimit.message(wait), 429
    conn = db.get()
    step = totp.match(decrypt(row["totp_secret"]), code, row["totp_last"])
    if step:  # conditions dans le WHERE : un même code ne sert qu'une fois, même en parallèle
        ok = conn.execute("UPDATE users SET totp_last=? WHERE id=? AND totp_last<?", (step, row["id"], step)).rowcount
    else:
        old = row["totp_recovery"] or "[]"
        left = totp.spend_recovery(code, json.loads(old))
        ok = left is not None and conn.execute(
            "UPDATE users SET totp_recovery=? WHERE id=? AND totp_recovery=?", (json.dumps(left), row["id"], old)).rowcount
    if not ok:
        return "Code incorrect", 401
    current_app.codes.give_back(row["id"])
    return None


def reauth(data, with_code):
    """Password (and code) again before touching sign-in methods: an open session is not enough."""
    ip = request.remote_addr
    wait = current_app.guesses.take(ip)
    if wait:
        return ratelimit.message(wait), 429
    if not check_password_hash(request.user["password_hash"], str(data.get("password") or "")):
        return "Mot de passe actuel incorrect", 403
    current_app.guesses.give_back(ip)
    return second_factor(request.user, data.get("code")) if with_code else None


def refresh_session(uid):
    """After a change that closes every session: keep this one."""
    start_session(db.get().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not configured():
            return jsonify(error="Configuration initiale requise", setup=True), 401
        user = current_user()
        if not user:
            return jsonify(error="Non authentifié"), 401
        request.user = user
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapper(*args, **kwargs):
        if not request.user["is_admin"]:
            return jsonify(error="Réservé à l'administrateur"), 403
        return fn(*args, **kwargs)
    return wrapper


def agent_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify(error="Jeton d'agent manquant"), 401
        token_hash = hash_token(auth[7:].strip())
        row = db.get().execute("SELECT * FROM users WHERE agent_token_hash=?", (token_hash,)).fetchone()
        if not row:
            return jsonify(error="Jeton d'agent invalide"), 401
        if row["banned"]:
            return jsonify(error="Compte suspendu"), 403
        request.user = row
        return fn(*args, **kwargs)
    return wrapper


def same(a: str, b: str) -> bool:
    return hmac.compare_digest((a or "").encode(), (b or "").encode())
