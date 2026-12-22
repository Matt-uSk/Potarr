"""Sign in with a passkey (WebAuthn): Touch ID, Face ID, Windows Hello, security keys, password managers.

Not to be confused with users.passkey, the BitTorrent tracker key.
A passkey is bound to the server's public address, so everything is checked against it,
never against the Host header. User verification (biometrics or PIN) is mandatory: a
passkey therefore replaces both the password and the 6-digit code.
"""
import json
import secrets
import threading
import time
from urllib.parse import urlsplit

import webauthn
from flask import Blueprint, current_app, jsonify, request, session
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                      ResidentKeyRequirement, UserVerificationRequirement)

from . import db, ratelimit, security

bp = Blueprint("passkeys", __name__)
MAX_KEYS = 10
CHALLENGE_TTL = 300


class Challenges:
    """Challenges given out and not used yet. Kept on the server (a session cookie can be
    copied and sent again) and removed on first use."""

    def __init__(self):
        self.lock, self.open = threading.Lock(), {}

    def new(self):
        now, value = time.time(), secrets.token_bytes(32)
        with self.lock:
            if len(self.open) >= 5000:
                self.open = {k: v for k, v in self.open.items() if v > now}
                while len(self.open) >= 5000:
                    self.open.pop(next(iter(self.open)))
            self.open[bytes_to_base64url(value)] = now + CHALLENGE_TTL
        return value

    def use(self, value):
        with self.lock:
            return self.open.pop(value or "", 0) > time.time()


def site():
    """(domain, origin) of the public address, or None if passkeys can't work there."""
    u = urlsplit(db.setting(db.get(), "public_url") or "")
    host = (u.hostname or "").lower()
    if not host or host.replace(".", "").isdigit() or ":" in host:
        return None  # une adresse IP n'est pas acceptée par WebAuthn
    if u.scheme != "https" and host != "localhost":
        return None
    try:
        port = u.port
    except ValueError:
        return None
    default = {"https": 443, "http": 80}[u.scheme]
    return host, f"{u.scheme}://{host}" + (f":{port}" if port and port != default else "")


def listing(uid):
    here = site()
    return [{"id": r["id"], "name": r["name"], "created_at": r["created_at"], "last_used_at": r["last_used_at"],
             "usable": bool(here and r["rp_id"] == here[0])}
            for r in db.get().execute("SELECT * FROM webauthn_keys WHERE user_id=? ORDER BY created_at", (uid,))]


def _begin(kind, build):
    challenge = current_app.challenges.new()
    session[kind] = bytes_to_base64url(challenge)
    return jsonify(ok=True, options=json.loads(options_to_json(build(challenge))))


def _challenge(kind):
    """The challenge this browser was given, usable once."""
    value = session.pop(kind, None)
    return base64url_to_bytes(value) if current_app.challenges.use(value) else None


UNAVAILABLE = "Les passkeys demandent que l'adresse publique du serveur soit un nom de domaine en HTTPS"
EXPIRED = "Demande expirée : réessaie"


# ---------------------------------------------------------------- ajout
@bp.post("/api/account/passkeys/start")
@security.login_required
def add_start():
    here, user = site(), request.user
    if not here:
        return jsonify(error=UNAVAILABLE), 400
    refused = security.reauth(request.get_json(silent=True) or {}, True)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    conn = db.get()
    conn.execute("UPDATE users SET webauthn_id=? WHERE id=? AND webauthn_id IS NULL",
                 (bytes_to_base64url(secrets.token_bytes(32)), user["id"]))
    handle = conn.execute("SELECT webauthn_id FROM users WHERE id=?", (user["id"],)).fetchone()[0]
    have = conn.execute("SELECT credential_id FROM webauthn_keys WHERE user_id=? AND rp_id=?", (user["id"], here[0])).fetchall()
    return _begin("pk_add", lambda challenge: webauthn.generate_registration_options(
        rp_id=here[0], rp_name=db.setting(conn, "server_name") or "potarr", user_name=user["username"],
        user_id=base64url_to_bytes(handle), challenge=challenge,
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(r[0])) for r in have],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED)))


@bp.post("/api/account/passkeys/finish")
@security.login_required
def add_finish():
    data = request.get_json(silent=True) or {}
    here, challenge, uid = site(), _challenge("pk_add"), request.user["id"]
    if not here or not challenge:
        return jsonify(error=EXPIRED), 400
    try:
        done = webauthn.verify_registration_response(
            credential=data.get("credential") or {}, expected_challenge=challenge, expected_rp_id=here[0],
            expected_origin=here[1], require_user_verification=True)
    except Exception as exc:  # noqa: BLE001 — réponse d'un inconnu : toute anomalie est un refus
        current_app.logger.info("passkey refusée à l'ajout : %s", exc)
        return jsonify(error="Passkey refusée"), 400
    name = " ".join(str(data.get("name") or "").split())[:40] or "Passkey"
    cur = db.get().execute(
        "INSERT OR IGNORE INTO webauthn_keys(user_id, rp_id, credential_id, public_key, sign_count, name, created_at) "
        "SELECT ?,?,?,?,?,?,? WHERE (SELECT COUNT(*) FROM webauthn_keys WHERE user_id=?) < ?",
        (uid, here[0], bytes_to_base64url(done.credential_id), bytes_to_base64url(done.credential_public_key),
         done.sign_count, name, int(time.time()), uid, MAX_KEYS))
    if not cur.rowcount:
        return jsonify(error="Passkey déjà enregistrée, ou limite de 10 atteinte"), 400
    return jsonify(ok=True)


@bp.delete("/api/account/passkeys/<int:key_id>")
@security.login_required
def remove(key_id):
    uid = request.user["id"]
    if not db.get().execute("DELETE FROM webauthn_keys WHERE id=? AND user_id=?", (key_id, uid)).rowcount:
        return jsonify(error="Passkey inconnue"), 404
    # Appareil perdu ou volé : les sessions déjà ouvertes avec lui sont fermées aussi.
    db.get().execute("UPDATE users SET session_salt=? WHERE id=?", (secrets.token_hex(8), uid))
    security.refresh_session(uid)
    return jsonify(ok=True)


# ---------------------------------------------------------------- connexion
@bp.post("/api/login/passkey/start")
def login_start():
    here = site()
    if not security.configured() or not here:
        return jsonify(error=UNAVAILABLE), 400
    return _begin("pk_login", lambda challenge: webauthn.generate_authentication_options(
        rp_id=here[0], challenge=challenge, user_verification=UserVerificationRequirement.REQUIRED))


@bp.post("/api/login/passkey/finish")
def login_finish():
    here, challenge = site(), _challenge("pk_login")
    if not security.configured() or not here or not challenge:
        return jsonify(error=EXPIRED), 400
    wait = current_app.guesses.take(request.remote_addr)
    if wait:
        return jsonify(error=ratelimit.message(wait)), 429
    cred = (request.get_json(silent=True) or {}).get("credential")
    conn, refused = db.get(), (jsonify(error="Passkey refusée ou retirée de ce compte"), 401)
    try:
        row = conn.execute(
            "SELECT k.*, u.webauthn_id FROM webauthn_keys k JOIN users u ON u.id=k.user_id "
            "WHERE k.credential_id=? AND k.rp_id=?", (str(cred["id"]).rstrip("="), here[0])).fetchone()
        if not row:
            return refused
        handle = cred["response"].get("userHandle")
        if handle and not security.same(str(handle).rstrip("="), row["webauthn_id"]):
            return refused
        done = webauthn.verify_authentication_response(
            credential=cred, expected_challenge=challenge, expected_rp_id=here[0], expected_origin=here[1],
            credential_public_key=base64url_to_bytes(row["public_key"]),
            credential_current_sign_count=row["sign_count"], require_user_verification=True)
    except Exception as exc:  # noqa: BLE001 — idem
        current_app.logger.info("passkey refusée à la connexion : %s", exc)
        return refused
    current_app.guesses.give_back(request.remote_addr)
    conn.execute("UPDATE webauthn_keys SET sign_count=?, last_used_at=? WHERE id=?",
                 (done.new_sign_count, int(time.time()), row["id"]))
    user = conn.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
    if not user or user["banned"]:
        return jsonify(error="Compte suspendu"), 403
    security.start_session(user)
    return jsonify(ok=True)
