import os
import secrets
import threading
import time
from datetime import timedelta

import requests

from flask import Flask, jsonify, request
from flask.sessions import SecureCookieSessionInterface
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db
from .notify import Notifier
from .passkeys import Challenges
from .ports import Ports
from .sso import Connects
from .ratelimit import Limiter
from .tmdb import Enricher
from .tracker import Swarms

VERSION = "0.11.0"


SECURITY_HEADERS = {
    # Aucun script hors des fichiers de l'app : un titre, un nom de release ou une
    # traduction piégés ne peuvent rien exécuter.
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; frame-src https://www.youtube-nocookie.com; object-src 'none'; base-uri 'none'; form-action 'self'; "
                               "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

SMALL_BODY = 256 * 1024
BIG_BODY_PATHS = ("/api/agent/catalog", "/api/agent/torrents/")  # réservées aux agents authentifiés


class SessionInterface(SecureCookieSessionInterface):
    def get_cookie_secure(self, app):
        # HTTPS (direct ou via le proxy) → cookie réservé à HTTPS ; http:// en local reste possible
        return bool(app.config["SESSION_COOKIE_SECURE"] or request.is_secure)


def _load_secret() -> str:
    """SECRET_KEY from the environment if set, otherwise generated once and kept
    in the config folder (so updating the files can never lose it)."""
    secret = os.environ.get("SECRET_KEY", "").strip()
    if secret and secret != "change-me":
        if len(secret) < 16:
            raise RuntimeError("SECRET_KEY trop courte (16 caractères minimum). Retire-la pour qu'une clé soit générée.")
        return secret
    data_dir = os.environ.get("DATA_DIR", "/config")
    os.makedirs(data_dir, exist_ok=True)
    path = os.path.join(data_dir, ".secret")
    if os.path.exists(path):
        with open(path) as fh:
            secret = fh.read().strip()
    if len(secret) < 16:
        secret = secrets.token_hex(32)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(secret)
    return secret


def create_app() -> Flask:
    secret = _load_secret()
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    app = Flask(__name__, static_folder=static_dir, static_url_path="/static")
    app.secret_key = secret
    app.version = VERSION
    app.config.update(
        SESSION_COOKIE_NAME="potarr_server", SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        MAX_CONTENT_LENGTH=64 * 1024 * 1024,
    )

    # Derrière un reverse proxy, l'IP réelle des pairs vient de X-Forwarded-For.
    # À n'activer QUE derrière un proxy : sinon n'importe qui peut usurper son IP.
    hops = int(os.environ.get("TRUSTED_PROXIES", "0") or 0)
    if hops > 0:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    app.trusted_hops = hops
    app.session_interface = SessionInterface()
    app.guesses = Limiter()
    app.challenges = Challenges()
    app.connects = Connects()
    app.codes = Limiter()  # codes à 6 chiffres : par compte, quelle que soit l'adresse IP

    @app.before_request
    def limit_body():
        if not request.path.startswith(BIG_BODY_PATHS):
            request.max_content_length = SMALL_BODY
            if (request.content_length or 0) > SMALL_BODY:
                return jsonify(error="Requête trop volumineuse"), 413

    @app.after_request
    def security_headers(resp):
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        return resp

    db.init()
    app.teardown_appcontext(db.close)
    app.swarms = Swarms()
    app.enricher = Enricher(app)
    app.wan_auto = {"ip": None, "at": 0, "error": None}

    def wan_ip():
        conn = db.connect()
        try:
            manual = (db.setting(conn, "wan_ip") or "").strip()
        finally:
            conn.close()
        return manual or app.wan_auto["ip"]

    app.wan_ip = wan_ip
    app.ports = Ports(wan_ip)
    app.notify_tries = Limiter()
    app.notifier = Notifier(app)

    def detect_wan():
        # IP publique de ce réseau, pour présenter ton propre qBit à tes potes
        while True:
            try:
                r = requests.get("https://api.ipify.org", timeout=10)
                if r.ok and r.text.strip():
                    app.wan_auto.update(ip=r.text.strip(), at=int(time.time()), error=None)
            except requests.RequestException as exc:
                app.wan_auto.update(error=exc.__class__.__name__)
            time.sleep(6 * 3600)

    if os.environ.get("WAN_AUTODETECT", "1") == "1":
        threading.Thread(target=detect_wan, daemon=True).start()

    from .agent_api import bp as agent_bp
    from .history import bp as history_bp
    from .notify import bp as notify_bp
    from .passkeys import bp as passkeys_bp
    from .sso import bp as sso_bp
    from .torznab import bp as torznab_bp
    from .tracker import bp as tracker_bp
    from .web_api import bp as web_bp

    for bp in (web_bp, agent_bp, torznab_bp, tracker_bp, passkeys_bp, history_bp, sso_bp, notify_bp):
        app.register_blueprint(bp)

    with app.app_context():
        conn = db.connect()
        try:
            app.enricher.queue_missing(conn)
        finally:
            conn.close()
    return app
