"""Agent web UI API: onboarding (locked once done), login, dashboard, settings."""
import hashlib
import json
import os
import re
import secrets
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, send_from_directory, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import arr, paths, ratelimit, totp, updates
from .config import Settings
from .qbit import SHARE_ACTION_DELETE_FILES, Qbit, QbitError
from .seerr import Seerr, SeerrError
from .server import Server, ServerError

bp = Blueprint("agent_ui", __name__)
URL_RE = re.compile(r"^https?://[^\s/]+")
MIN_WEBAPI = (2, 8, 14)  # export de torrent : qBittorrent 4.5+


def _configured():
    return current_app.settings.get()["configured"]


def locked_after_setup(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if _configured():
            return jsonify(ok=False, error="L'agent est déjà configuré"), 403
        return fn(*a, **kw)
    return wrapper


def _fingerprint():
    """Vide par défaut ; changer la 2FA ou la connexion par le serveur ferme donc les sessions déjà ouvertes."""
    ui = current_app.settings.get()["ui"]
    mark = ("2fa" + ui["totp_secret"] if ui["totp_on"] else "") + ("sso" if ui["sso"] else "")
    return hashlib.sha256(mark.encode()).hexdigest()[:16] if mark else ""


def _authed():
    return bool(session.get("ok")) and session.get("fp", "") == _fingerprint()


def _start_session():
    session.clear()
    session["ok"], session["fp"] = True, _fingerprint()


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not _configured():
            return jsonify(error="Configuration requise", setup=True), 401
        if not _authed():
            return jsonify(error="Non authentifié"), 401
        return fn(*a, **kw)
    return wrapper


def _api_tuple(v):
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except ValueError:
        return (0,)


# ---------------------------------------------------------------- pages
@bp.get("/")
def index():
    # ?v= : après une mise à jour, ni le navigateur ni le cache du proxy ne servent l'ancienne interface
    with open(os.path.join(current_app.static_folder, "index.html"), encoding="utf-8") as fh:
        page = re.sub(r'(/static/[\w.-]+\.(?:js|css))"', rf'\1?v={current_app.version}"', fh.read())
    return page, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}


@bp.get("/api/state")
def state():
    c = current_app.settings.get()
    return jsonify(configured=_configured(), authenticated=_authed(), version=current_app.version,
                   sso=_origin(c["agent_url"]) if c["ui"]["sso"] else "")


# ------------------------------------------------------------ onboarding
def _test_arr(data):
    url = (data.get("url") or "").strip().rstrip("/")
    if not URL_RE.match(url):
        raise arr.ArrError("l'URL doit commencer par http:// ou https://")
    c = arr.ArrClient(url, (data.get("api_key") or "").strip(), timeout=15)
    st = c.status()
    return c, st, c.root_folders()


@bp.post("/api/setup/arr")
@locked_after_setup
def setup_arr():
    try:
        _, st, roots = _test_arr(request.get_json(silent=True) or {})
    except arr.ArrError as exc:
        return jsonify(ok=False, error=str(exc))
    return jsonify(ok=True, app=st["app"], version=st["version"], root_folders=roots)


def _test_qbit(data):
    q = Qbit((data.get("url") or "").strip(), (data.get("username") or "").strip(),
             data.get("password") or "", (data.get("api_key") or "").strip(), timeout=15)
    app_v, api_v = q.version()
    if _api_tuple(api_v) < MIN_WEBAPI:
        raise QbitError(f"qBittorrent {app_v} est trop ancien : il faut la version 4.5 ou plus")
    prefs = q.preferences()
    warn = None
    if prefs.get("max_ratio_act") == SHARE_ACTION_DELETE_FILES or prefs.get("max_ratio_action") == SHARE_ACTION_DELETE_FILES:
        warn = ("qBittorrent est réglé pour supprimer torrent ET fichiers quand une limite de partage est atteinte. "
                "potarr fixe des limites illimitées sur ses propres torrents, mais vérifie ce réglage.")
    return app_v, api_v, warn


@bp.post("/api/setup/qbit")
@locked_after_setup
def setup_qbit():
    try:
        app_v, api_v, warn = _test_qbit(request.get_json(silent=True) or {})
    except QbitError as exc:
        return jsonify(ok=False, error=str(exc))
    return jsonify(ok=True, version=app_v, webapi=api_v, warning=warn)


def _roots(cfg):
    return [(n, r.rstrip("/")) for n in ("radarr", "sonarr") if (cfg.get(n) or {}).get("enabled")
            for r in cfg[n].get("root_folders") or []]


def _paths_report(cfg):
    results = paths.check(cfg)
    return jsonify(ok=all(r["state"] != "error" for r in results), results=results, command=paths.COMMAND)


def _paths_solve(cfg, text):
    res = paths.solve(str(text or "")[:200000], _roots(cfg))
    if not res["ok"]:
        res["host_lines"] = paths.host_lines(_roots(cfg))
    return jsonify(res)


@bp.post("/api/setup/paths")
@locked_after_setup
def setup_paths():
    """Can the agent read real files of each selected root, and if not, why?"""
    return _paths_report(request.get_json(silent=True) or {})


@bp.post("/api/setup/paths/solve")
@locked_after_setup
def setup_paths_solve():
    data = request.get_json(silent=True) or {}
    return _paths_solve(data, data.get("text"))


@bp.get("/api/paths")
@login_required
def paths_report():
    res = _paths_report(current_app.settings.get())
    current_app.agent.status["paths"] = [r for r in res.get_json()["results"] if r["state"] == "error" and r["code"] != "arr"]
    return res


@bp.post("/api/paths/solve")
@login_required
def paths_solve():
    return _paths_solve(current_app.settings.get(), (request.get_json(silent=True) or {}).get("text"))


@bp.post("/api/setup/server")
@locked_after_setup
def setup_server():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip().rstrip("/")
    if not URL_RE.match(url):
        return jsonify(ok=False, error="l'adresse doit commencer par http:// ou https://")
    try:
        srv = Server(url, timeout=15)
        hello = srv.hello()
        if not hello.get("configured"):
            return jsonify(ok=False, error="ce serveur potarr n'est pas encore configuré")
        if data.get("invite"):
            chk = srv.invite_check(data["invite"].strip())
            if not chk.get("ok"):
                return jsonify(ok=False, error=chk.get("error") or "code refusé")
    except ServerError as exc:
        return jsonify(ok=False, error=str(exc))
    return jsonify(ok=True, name=hello.get("name"), version=hello.get("version"))


@bp.post("/api/setup/finish")
@locked_after_setup
def setup_finish():
    """Everything is re-tested here; the account is only created at the very end."""
    d = request.get_json(silent=True) or {}
    services = {}
    cfg = {}
    for name in ("radarr", "sonarr"):
        svc = d.get(name) or {}
        if svc.get("enabled"):
            try:
                _, _, roots = _test_arr(svc)
            except arr.ArrError as exc:
                return jsonify(ok=False, error=f"{name.title()} : {exc}"), 400
            chosen = [r.rstrip("/") for r in svc.get("root_folders") or []]
            known = {r["path"] for r in roots}
            if not chosen or not set(chosen) <= known:
                return jsonify(ok=False, error=f"{name.title()} : choisis au moins un dossier à partager"), 400
            cfg[name] = {"enabled": True, "url": svc["url"].strip().rstrip("/"),
                         "api_key": svc["api_key"].strip(), "root_folders": chosen}
            services[name] = True
        else:
            cfg[name] = {"enabled": False, "url": "", "api_key": "", "root_folders": []}
    if not services:
        return jsonify(ok=False, error="Il faut au moins Radarr ou Sonarr"), 400
    q = d.get("qbit") or {}
    try:
        _test_qbit(q)
    except QbitError as exc:
        return jsonify(ok=False, error=f"qBittorrent : {exc}"), 400
    services["qbittorrent"] = True

    srv = d.get("server") or {}
    account = d.get("account") or {}
    url = (srv.get("url") or "").strip().rstrip("/")
    try:
        reg = Server(url, timeout=30).register(
            invite=(srv.get("invite") or "").strip(), username=(account.get("username") or "").strip(),
            password=account.get("password") or "", services=services,
            code=str(account.get("code") or "").strip(),
            agent_name=(account.get("agent_name") or "").strip() or None, agent_version=current_app.version,
        )
    except ServerError as exc:
        return jsonify(ok=False, error=str(exc), totp=bool(exc.data.get("totp"))), 400

    current_app.settings.update({
        "configured": True,
        "ui": {"username": reg["username"], "password_hash": generate_password_hash(account["password"])},
        "radarr": cfg["radarr"], "sonarr": cfg["sonarr"],
        "qbit": {"url": q.get("url", "").strip().rstrip("/"), "username": (q.get("username") or "").strip(),
                 "password": q.get("password") or "", "api_key": (q.get("api_key") or "").strip()},
        "server": {"url": url, "username": reg["username"], "agent_token": reg["agent_token"],
                   "torznab_url": reg["torznab"]["url"], "torznab_key": reg["torznab"]["api_key"]},
        "paths": {"mappings": [m for m in d.get("mappings") or [] if m.get("from") and m.get("to")]},
        "agent_url": _clean_url(d.get("agent_url")),
    })
    _start_session()
    current_app.agent.start()
    return jsonify(ok=True, torznab=reg["torznab"])


def _clean_url(v):
    v = str(v or "").strip().rstrip("/")
    return v if URL_RE.match(v) else ""


def _origin(url):
    m = URL_RE.match(url or "")
    return m.group(0) if m else ""


# ---------------------------------------------------------------- session
@bp.post("/api/login")
def login():
    if not _configured():
        return jsonify(error="Configuration requise", setup=True), 401
    d = request.get_json(silent=True) or {}
    ui = current_app.settings.get()["ui"]
    wait = current_app.guesses.take(request.remote_addr)
    if wait:
        return jsonify(error=ratelimit.message(wait)), 429
    if d.get("username", "").strip().lower() != ui["username"].lower() or \
            not check_password_hash(ui["password_hash"], d.get("password") or ""):
        return jsonify(error="Identifiants incorrects"), 401
    current_app.guesses.give_back(request.remote_addr)
    if ui["totp_on"] and not str(d.get("code") or "").strip():
        return jsonify(ok=False, totp=True)
    refused = _second_factor(d.get("code"))
    if refused:
        return jsonify(error=refused[0], totp=True), refused[1]
    _start_session()
    return jsonify(ok=True)


def _sso_start(origin):
    verifier = secrets.token_urlsafe(32)
    url = current_app.agent.server().sso_start(hashlib.sha256(verifier.encode()).hexdigest(), origin)
    return verifier, url


@bp.post("/api/login/server")
def login_server():
    """Première moitié de « Se connecter avec le serveur » : renvoie la page du serveur à ouvrir."""
    c = current_app.settings.get()
    if not _configured() or not c["ui"]["sso"]:
        return jsonify(error="La connexion par le serveur n'est pas activée sur cet agent"), 403
    wait = current_app.sso_tries.take(request.remote_addr)
    if wait:
        return jsonify(error=ratelimit.message(wait)), 429
    try:
        session["sso"], url = _sso_start(_origin(c["agent_url"]))
    except ServerError as exc:
        return jsonify(error=str(exc)), 502
    return jsonify(ok=True, url=url)


@bp.post("/api/login/server/finish")
def login_server_finish():
    d = request.get_json(silent=True) or {}
    verifier = session.pop("sso", "")
    if not _configured() or not current_app.settings.get()["ui"]["sso"]:
        return jsonify(error="La connexion par le serveur n'est pas activée sur cet agent"), 403
    if not verifier:
        return jsonify(error="Cette demande a expiré : recommence depuis ton agent"), 410
    try:
        current_app.agent.server().sso_finish(str(d.get("id") or ""), str(d.get("code") or ""), verifier)
    except ServerError as exc:
        return jsonify(error=str(exc)), 502 if not exc.status else 401
    _start_session()
    return jsonify(ok=True)


@bp.post("/api/account/sso")
@login_required
def sso_toggle():
    """Activer demande le mot de passe (et le code) : cela ouvre une deuxième porte. Couper est libre."""
    d = request.get_json(silent=True) or {}
    if not d.get("on"):
        current_app.settings.update({"ui": {"sso": False}})
        _start_session()
        return jsonify(ok=True)
    c = current_app.settings.get()
    url = c["agent_url"] or _clean_url(d.get("origin"))
    if not url:
        return jsonify(error="Indique d'abord l'adresse de cet agent (Réglages → Général)"), 400
    try:
        _sso_start(_origin(url))  # le serveur connaît-il cette fonction ?
    except ServerError as exc:
        return jsonify(error=str(exc)), 502
    refused = _reauth(d, c["ui"]["totp_on"])
    if refused:
        return jsonify(error=refused[0]), refused[1]
    current_app.settings.update({"ui": {"sso": True}, "agent_url": url})
    _start_session()
    return jsonify(ok=True)


def _second_factor(code):
    """None if 2FA is off or the code is right, otherwise (message, status)."""
    settings = current_app.settings
    with settings.lock:  # un même code ne sert qu'une fois, même en parallèle
        ui = settings.get()["ui"]
        if not ui["totp_on"]:
            return None
        if not str(code or "").strip():
            return "Code de double authentification requis", 401
        wait = current_app.codes.take("ui")
        if wait:
            return ratelimit.message(wait), 429
        step = totp.match(ui["totp_secret"], code, ui["totp_last"])
        left = None if step else totp.spend_recovery(code, ui["totp_recovery"])
        if not step and left is None:
            return "Code incorrect", 401
        settings.update({"ui": {"totp_last": step} if step else {"totp_recovery": left}})
    current_app.codes.give_back("ui")
    return None


def _reauth(data, with_code):
    wait = current_app.guesses.take(request.remote_addr)
    if wait:
        return ratelimit.message(wait), 429
    if not check_password_hash(current_app.settings.get()["ui"]["password_hash"], str(data.get("password") or "")):
        return "Mot de passe actuel incorrect", 403
    current_app.guesses.give_back(request.remote_addr)
    return _second_factor(data.get("code")) if with_code else None


@bp.get("/api/account/2fa")
@login_required
def totp_state():
    ui = current_app.settings.get()["ui"]
    return jsonify(totp=ui["totp_on"], recovery_left=len(ui["totp_recovery"]), sso=ui["sso"])


@bp.post("/api/account/2fa/start")
@login_required
def totp_start():
    ui = current_app.settings.get()["ui"]
    if ui["totp_on"]:
        return jsonify(error="La double authentification est déjà active"), 400
    refused = _reauth(request.get_json(silent=True) or {}, False)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    # Recommencer sans avoir validé garde la même clé : un QR code déjà scanné reste bon.
    secret = ui["totp_pending"] or totp.new_secret()
    current_app.settings.update({"ui": {"totp_pending": secret}})
    return jsonify(ok=True, **totp.enrolment(secret, ui["username"], "potarr agent"))


@bp.post("/api/account/2fa/enable")
@login_required
def totp_enable():
    ui = current_app.settings.get()["ui"]
    if ui["totp_on"] or not ui["totp_pending"]:
        return jsonify(error="Recommence depuis le début"), 400
    step = totp.match(ui["totp_pending"], (request.get_json(silent=True) or {}).get("code"))
    if not step:
        return jsonify(error="Code incorrect : vérifie aussi que l'heure du téléphone et du serveur est juste"), 400
    codes, hashes = totp.new_recovery()
    current_app.settings.update({"ui": {"totp_on": True, "totp_secret": ui["totp_pending"], "totp_pending": "",
                                        "totp_last": step, "totp_recovery": hashes}})
    _start_session()
    return jsonify(ok=True, recovery=codes)


@bp.post("/api/account/2fa/disable")
@login_required
def totp_disable():
    refused = _reauth(request.get_json(silent=True) or {}, True)
    if refused:
        return jsonify(error=refused[0]), refused[1]
    current_app.settings.update({"ui": {"totp_on": False, "totp_secret": "", "totp_recovery": [], "totp_last": 0}})
    _start_session()
    return jsonify(ok=True)


@bp.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


# -------------------------------------------------------------- dashboard
@bp.get("/api/update")
@login_required
def update():
    return jsonify(agent=updates.check(current_app.version)[0])


@bp.get("/api/status")
@login_required
def status():
    a = current_app.agent
    c = current_app.settings.get()
    st = a.status
    return jsonify(
        version=current_app.version, username=c["server"]["username"],
        server={"url": c["server"]["url"], "ok": st["server"], "error": st["server_error"]},
        torznab={"url": c["server"]["torznab_url"], "api_key": c["server"]["torznab_key"],
                 "changed": c["server"]["torznab_changed"]},
        server_totp=st["server_totp"],
        services=st["services"], service_errors=st["service_errors"], last_sync=st["last_sync"], sync_error=st["sync_error"],
        counts=st["counts"], prepare=st["prepare"], seeding=st["seeding"], index=st["index"],
        hashing=c["hashing"], agent_url=c.get("agent_url") or "", recent=a.history.page(size=8)["items"], errors=list(st["errors"]),
        paths=st["paths"],
    )


@bp.get("/api/history")
@login_required
def history():
    page = request.args.get("page", "1")
    return jsonify(current_app.agent.history.page(request.args.get("kind", ""), request.args.get("failed") == "1",
                                                  int(page) if page.isdecimal() and len(page) < 6 else 1))


@bp.post("/api/torznab/done")
@login_required
def torznab_done():
    """La nouvelle clé est recopiée dans Radarr et Sonarr : on arrête de le rappeler."""
    current_app.settings.update({"server": {"torznab_changed": False}})
    return jsonify(ok=True)


@bp.post("/api/sync")
@login_required
def sync_now():
    current_app.agent.sync_now.set()
    return jsonify(ok=True)


@bp.get("/api/settings")
@login_required
def get_settings():
    v = current_app.settings.public()
    v["server"] = {"url": v["server"]["url"]}
    return jsonify(settings={k: v[k] for k in ("radarr", "sonarr", "qbit", "paths", "seeding", "hashing", "sync_minutes",
                                               "adding", "seerr", "agent_url", "links", "server")})


@bp.post("/api/services/check")
@login_required
def services_check():
    a = current_app.agent
    a.check_services()
    a.prepare_wake.set()
    return jsonify(ok=True, services=a.status["services"], errors=a.status["service_errors"])


def _secret(new, stored):
    """Masked or missing: keep the stored one."""
    return stored if new is None or Settings.masked(new) else str(new).strip()


@bp.post("/api/services/<name>")
@login_required
def service_edit(name):
    """Test a connection with new values and, with save=true, store them if it works."""
    d = request.get_json(silent=True) or {}
    settings, agent = current_app.settings, current_app.agent
    c, save = settings.get(), bool(d.get("save"))
    url = _clean_url(d.get("url"))
    if name in ("radarr", "sonarr"):
        other = "sonarr" if name == "radarr" else "radarr"
        if save and not d.get("enabled", True):
            if not c[other]["enabled"]:
                return jsonify(ok=False, error="Il faut au moins Radarr ou Sonarr")
            settings.update({name: {"enabled": False}})
            agent.sync_now.set()
            return jsonify(ok=True, disabled=True)
        key = _secret(d.get("api_key"), c[name]["api_key"])
        try:
            _, st, roots = _test_arr({"url": d.get("url"), "api_key": key})
        except arr.ArrError as exc:
            return jsonify(ok=False, error=str(exc))
        known = [r["path"] for r in roots]
        chosen = [r.rstrip("/") for r in (d.get("root_folders") if d.get("root_folders") is not None
                                           else c[name]["root_folders"])]
        chosen = [r for r in chosen if r in known]
        if save:
            if not chosen:
                return jsonify(ok=False, error="Choisis au moins un dossier à partager", root_folders=known, chosen=chosen)
            settings.update({name: {"enabled": True, "url": url, "api_key": key, "root_folders": chosen}})
        reply = {"version": f"{st['app']} {st['version']}", "root_folders": known, "chosen": chosen}
    elif name == "qbittorrent":
        q = {"url": url, "username": "", "password": "", "api_key": ""}
        if not url:
            return jsonify(ok=False, error="l'URL doit commencer par http:// ou https://")
        if d.get("use_key"):
            q["api_key"] = _secret(d.get("api_key"), c["qbit"]["api_key"])
        else:
            q["username"] = str(d.get("username") or "").strip()
            new = d.get("password")
            q["password"] = c["qbit"]["password"] if new is None or Settings.masked(new) else str(new)
        try:
            version, _, warn = _test_qbit(q)
        except QbitError as exc:
            return jsonify(ok=False, error=str(exc))
        if save:
            settings.update({"qbit": q})
        reply = {"version": f"qBittorrent {version}", "warning": warn}
    elif name == "seerr":
        if save and not str(d.get("url") or "").strip():
            settings.update({"seerr": {"url": "", "api_key": ""}, "adding": {"via_seerr": False}})
            return jsonify(ok=True, disabled=True)
        if not url:
            return jsonify(ok=False, error="l'adresse doit commencer par http:// ou https://")
        key, warn = _secret(d.get("api_key"), c["seerr"]["api_key"]), None
        if not key and c["adding"]["via_seerr"]:
            return jsonify(ok=False, error="Il faut la clé API : tes ajouts passent par Seerr")
        try:
            client = Seerr(url, key, timeout=15)
            version = f"Seerr {client.status()['version']}"
            if key:
                client.check_key()
            else:
                warn = "Sans clé API : le lien sur les fiches marche, mais pas les ajouts par Seerr."
        except SeerrError as exc:
            if key:
                return jsonify(ok=False, error=str(exc))
            # Lien seul : c'est le navigateur qui doit joindre Seerr, pas l'agent.
            version, warn = "Seerr", "L'agent ne joint pas cette adresse. Le lien marchera si ton navigateur, lui, peut l'ouvrir."
        if save:
            settings.update({"seerr": {"url": url, "api_key": key}})
            return jsonify(ok=True, saved=True, version=version, warning=warn)
        reply = {"version": version, "warning": warn}
    elif name == "server":
        if not url:
            return jsonify(ok=False, error="l'adresse doit commencer par http:// ou https://")
        try:
            srv = Server(url, c["server"]["agent_token"], timeout=20)
            hello = srv.hello()
            srv.heartbeat({"version": current_app.version, "services": agent.status["services"],
                           "agent_url": c.get("agent_url") or None})
        except ServerError as exc:
            return jsonify(ok=False, error=str(exc))
        if save:
            settings.update({"server": {"url": url}})
        reply = {"version": f"{hello.get('name')} {hello.get('version')}"}
    else:
        return jsonify(ok=False, error="service inconnu"), 404
    if save:
        if name != "server":
            agent.check_services()
        agent.sync_now.set()
        agent.prepare_wake.set()
    return jsonify(ok=True, saved=save, **reply)


@bp.get("/api/arr-options")
@login_required
def arr_options():
    """Quality profiles and root folders, for « Ajouter à mon Radarr/Sonarr »."""
    c = current_app.settings.get()
    out = {}
    for name in ("radarr", "sonarr"):
        if not c[name]["enabled"]:
            continue
        try:
            client = arr.ArrClient(c[name]["url"], c[name]["api_key"], timeout=15)
            out[name] = {"profiles": arr.profiles(client), "roots": [r["path"] for r in client.root_folders()]}
        except arr.ArrError as exc:
            out[name] = {"error": str(exc)}
    return jsonify(out)


@bp.post("/api/settings")
@login_required
def save_settings():
    d = request.get_json(silent=True) or {}
    patch = {}
    if "seeding" in d:
        patch["seeding"] = {"idle_days": max(1, min(90, int(d["seeding"].get("idle_days") or 7)))}
    if "hashing" in d:
        patch["hashing"] = {"enabled": bool(d["hashing"].get("enabled", True)),
                            "max_mbps": max(0, min(2000, int(d["hashing"].get("max_mbps") or 0)))}
    if "sync_minutes" in d:
        patch["sync_minutes"] = max(5, min(1440, int(d["sync_minutes"] or 30)))
    if "adding" in d:
        a = d["adding"] or {}
        patch["adding"] = {}
        for k in ("radarr_profile", "sonarr_profile"):
            if k in a:
                patch["adding"][k] = int(a[k] or 0)
        for k in ("radarr_root", "sonarr_root"):
            if k in a:
                patch["adding"][k] = str(a[k] or "")
        if "via_seerr" in a:
            patch["adding"]["via_seerr"] = bool(a["via_seerr"])
        sv = current_app.settings.get()["seerr"]
        if patch["adding"].get("via_seerr") and not (sv["url"] and sv["api_key"]):
            return jsonify(error="Pour passer par Seerr, renseigne d'abord son adresse et sa clé API dans Connexions"), 400
    if "agent_url" in d:
        patch["agent_url"] = _clean_url(d["agent_url"])
    if "links" in d:
        patch["links"] = {k: _clean_url((d["links"] or {}).get(k)) for k in ("radarr", "sonarr")}
    if "paths" in d:
        patch["paths"] = {"mappings": [
            {"from": m["from"].rstrip("/"), "to": m["to"].rstrip("/")}
            for m in d["paths"].get("mappings") or [] if m.get("from") and m.get("to")]}
    current_app.settings.update(patch)
    if set(patch) - {"agent_url", "adding", "links"}:
        current_app.agent.sync_now.set()
    return jsonify(ok=True)


# ---------------------------------------------------------------- langues
# Fichiers de langue : locales/<code>.json à côté du code. Un fichier du même nom
# dans <config>/locales/ le remplace ou en ajoute un (pour tester une traduction
# sans reconstruire l'image).
LOCALE_DIRS = [os.path.join(os.environ.get("DATA_DIR", "/config"), "locales"),
               os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales")]
LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


@bp.get("/locales/index.json")
def locales_index():
    seen = {}
    for d in reversed(LOCALE_DIRS):
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            code = name[:-5] if name.endswith(".json") else ""
            if not LOCALE_RE.match(code):
                continue
            try:
                with open(os.path.join(d, name), encoding="utf-8") as fh:
                    meta = json.load(fh).get("_meta", {})
            except (OSError, ValueError):
                continue
            seen[code] = {"code": code, "label": str(meta.get("label") or code)}
    seen.setdefault("fr", {"code": "fr", "label": "Français"})
    return jsonify(sorted(seen.values(), key=lambda x: x["label"].lower()))


@bp.get("/locales/<code>.json")
def locale_file(code):
    if not LOCALE_RE.match(code):
        return jsonify(error="langue inconnue"), 404
    for d in LOCALE_DIRS:
        path = os.path.join(d, f"{code}.json")
        if os.path.isfile(path):
            resp = send_from_directory(d, f"{code}.json", max_age=300)
            resp.headers["Content-Type"] = "application/json; charset=utf-8"
            return resp
    return jsonify(error="langue inconnue"), 404
