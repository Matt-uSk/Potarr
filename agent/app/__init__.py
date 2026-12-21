import logging
import os

from flask import Flask

from .config import Settings, State, secret_key
from .worker import Agent

VERSION = "0.3.0"


def create_app() -> Flask:
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    app = Flask(__name__, static_folder=static_dir, static_url_path="/static")
    app.secret_key = secret_key()
    app.version = VERSION
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      MAX_CONTENT_LENGTH=2 * 1024 * 1024)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app.settings = Settings()
    app.state = State()
    app.agent = Agent(app.settings, app.state, app.logger)
    app.agent.version = VERSION

    from .routes import bp
    app.register_blueprint(bp)

    if app.settings.get()["configured"]:
        app.agent.start()
    return app
