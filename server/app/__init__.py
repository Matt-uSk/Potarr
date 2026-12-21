import os
import secrets
import threading
import time
from datetime import timedelta

import requests

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db
from .tmdb import Enricher
from .tracker import Swarms

VERSION = "0.2.1"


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
        SESSION_COOKIE_HTTPONLY=True,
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
    from .torznab import bp as torznab_bp
    from .tracker import bp as tracker_bp
    from .web_api import bp as web_bp

    for bp in (web_bp, agent_bp, torznab_bp, tracker_bp):
        app.register_blueprint(bp)

    with app.app_context():
        conn = db.connect()
        try:
            app.enricher.queue_missing(conn)
        finally:
            conn.close()
    return app
