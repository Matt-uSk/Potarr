"""« Se connecter avec le serveur » : la session du site ouvre l'agent de la même personne.

1. L'agent demande une connexion (jeton d'agent) et garde un secret dans la session du navigateur.
2. Le navigateur vient ici, connecté au site : on crée un code à usage unique pour CE compte.
3. Le code ne part que vers l'adresse donnée par l'agent, qui l'échange avec son secret.
Un lien envoyé à quelqu'un d'autre ne sert donc à rien : il manque la session, le secret ou le jeton.
"""
import hashlib
import re
import secrets
import threading
import time

from flask import Blueprint, current_app, jsonify, request

from . import db, security

bp = Blueprint("sso", __name__)
TTL, CODE_TTL, PER_USER = 600, 60, 10


class Connects:
    """Demandes en cours, en mémoire : un seul processus, perdues sans gravité au redémarrage."""

    def __init__(self):
        self.lock, self.open = threading.Lock(), {}

    def new(self, uid, challenge, back):
        now, rid = time.time(), secrets.token_urlsafe(18)
        with self.lock:
            self.open = {k: v for k, v in self.open.items() if v["until"] > now}
            mine = [k for k, v in self.open.items() if v["uid"] == uid]
            for k in mine[:max(0, len(mine) - PER_USER + 1)]:
                del self.open[k]
            self.open[rid] = {"uid": uid, "challenge": challenge, "back": back, "until": now + TTL, "code": None}
        return rid

    def approve(self, rid, uid):
        """(adresse de retour, code), None si la demande n'existe plus, False si elle est à un autre compte."""
        with self.lock:
            r = self.open.get(rid)
            if not r or r["until"] <= time.time() or r["code"]:
                return None
            if r["uid"] != uid:
                return False
            code = secrets.token_urlsafe(32)
            r["code"], r["until"] = hashlib.sha256(code.encode()).hexdigest(), time.time() + CODE_TTL
            return r["back"], code

    def finish(self, rid, uid, code, verifier):
        with self.lock:
            r = self.open.get(rid)
            if not r or r["uid"] != uid or not r["code"]:
                return False
            del self.open[rid]  # une seule tentative, bonne ou mauvaise
        return (r["until"] > time.time() and security.same(r["code"], hashlib.sha256(code.encode()).hexdigest())
                and security.same(r["challenge"], hashlib.sha256(verifier.encode()).hexdigest()))


@bp.post("/api/agent/sso/start")
@security.agent_required
def start():
    d = request.get_json(silent=True) or {}
    challenge, back = str(d.get("challenge") or ""), str(d.get("back") or "").rstrip("/")
    if not re.fullmatch(r"[0-9a-f]{64}", challenge) or not re.fullmatch(r"https?://[^\s/#?\\@]+", back) or len(back) > 200:
        return jsonify(error="Demande de connexion invalide"), 400
    public = (db.setting(db.get(), "public_url") or request.host_url).rstrip("/")
    return jsonify(ok=True, url=f"{public}/#connect/{current_app.connects.new(request.user['id'], challenge, back)}")


@bp.post("/api/connect/<rid>")
@security.login_required
def approve(rid):
    res = current_app.connects.approve(rid, request.user["id"])
    if res is None:
        return jsonify(error="Cette demande a expiré : recommence depuis ton agent"), 410
    if res is False:
        return jsonify(error="Cet agent appartient à un autre compte : déconnecte-toi du site et reviens avec le bon"), 403
    return jsonify(ok=True, url=f"{res[0]}/#sso/{rid}/{res[1]}")


@bp.post("/api/agent/sso/finish")
@security.agent_required
def finish():
    d = request.get_json(silent=True) or {}
    ok = current_app.connects.finish(str(d.get("id") or ""), request.user["id"], str(d.get("code") or ""), str(d.get("verifier") or ""))
    return jsonify(ok=True) if ok else (jsonify(error="Cette demande a expiré : recommence depuis ton agent"), 410)
