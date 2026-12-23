import logging
import os

from flask import Flask

from .config import Settings, State, secret_key
from .ratelimit import Limiter
from .worker import Agent

VERSION = "0.11.2"

SECURITY_HEADERS = {
    # Aucun script hors des fichiers de l'app : un titre, un nom de release ou une
    # traduction piégés ne peuvent rien exécuter.
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; "
                               "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def create_app() -> Flask:
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    app = Flask(__name__, static_folder=static_dir, static_url_path="/static")
    app.secret_key = secret_key()
    app.version = VERSION
    app.config.update(SESSION_COOKIE_NAME="potarr_agent", SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      MAX_CONTENT_LENGTH=2 * 1024 * 1024)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app.settings = Settings()
    app.state = State()
    app.agent = Agent(app.settings, app.state, app.logger)
    app.agent.version = VERSION

    app.guesses = Limiter()
    app.sso_tries = Limiter(30)
    app.codes = Limiter()

    @app.after_request
    def security_headers(resp):
        for k, v in SECURITY_HEADERS.items():
            resp.headers.setdefault(k, v)
        return resp

    from .routes import bp
    app.register_blueprint(bp)

    if app.settings.get()["configured"]:
        app.agent.start()
    return app
