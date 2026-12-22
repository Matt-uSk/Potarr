"""Notifications par webhook, au choix de chaque membre : Discord, ntfy, ou JSON (Home Assistant, n8n…).

Seuls les changements sont envoyés : une fois quand ça casse, une fois quand ça revient.
"""
import ipaddress
import json
import logging
import os
import queue
import re
import threading
import time
from urllib.parse import urlencode, urlsplit

import urllib3
from flask import Blueprint, current_app, jsonify, request

from . import core, db, ratelimit, security

bp = Blueprint("notify", __name__)
log = logging.getLogger("potarr.notify")
KINDS = ("discord", "ntfy", "json")
EVENTS = ("offline", "folder", "port", "done")
DEFAULT = ["offline", "folder", "port"]
OFFLINE_AFTER = 3600
RETRIES = (0, 20, 120)

# (titre, message) ; {a} et {b} sont remplacés après traduction. Listés dans tools/messages.txt.
TEXTS = {
    "test": ("Notifications potarr activées", "Tout marche : tu seras prévenu ici."),
    "offline": ("Agent potarr hors ligne", "Ton agent ne répond plus depuis plus d'une heure. Tes potes ne peuvent plus rien prendre chez toi."),
    "offline_ok": ("Agent potarr de retour", "Ton agent répond de nouveau."),
    "folder": ("Dossier invisible", "Ton agent ne voit plus un dossier de Radarr ou Sonarr. Ouvre ses réglages, onglet Partage, pour savoir pourquoi."),
    "folder_ok": ("Dossiers de retour", "Ton agent voit de nouveau tous tes dossiers."),
    "port": ("Port de qBittorrent fermé", "Tes potes n'arrivent pas à joindre ton qBittorrent sur le port {a}. Vérifie la redirection de port sur ta box."),
    "port_ok": ("Port de qBittorrent ouvert", "Tes potes peuvent de nouveau joindre ton qBittorrent."),
    "done": ("Téléchargement terminé", "{a}"),
}
_locales = {}


def translate(text, lang):
    if not lang or lang == "fr" or not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})?", lang):
        return text
    if lang not in _locales:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "locales", f"{lang}.json")
        try:
            with open(path, encoding="utf-8") as fh:
                _locales[lang] = json.load(fh)
        except (OSError, ValueError):
            _locales[lang] = {}
    return _locales[lang].get(text) or text


# ---------------------------------------------------------------- envoi
class SendError(Exception):
    pass


class _Private(Exception):
    pass


def _guard(base):
    """Refuse une adresse privée une fois la connexion ouverte, avant d'envoyer quoi que ce soit :
    contrôler le nom à l'avance ne suffirait pas, il peut changer d'adresse entre les deux."""
    class Guarded(base):
        def _new_conn(self):
            sock = super()._new_conn()
            ip = ipaddress.ip_address(sock.getpeername()[0].split("%")[0])
            if not (getattr(ip, "ipv4_mapped", None) or ip).is_global:
                sock.close()
                raise _Private()
            return sock
    return Guarded


class _PublicHTTP(urllib3.HTTPConnectionPool):
    ConnectionCls = _guard(urllib3.connection.HTTPConnection)


class _PublicHTTPS(urllib3.HTTPSConnectionPool):
    ConnectionCls = _guard(urllib3.connection.HTTPSConnection)


def _pool(local_ok):
    pm = urllib3.PoolManager(num_pools=1)
    if not local_ok:
        pm.pool_classes_by_scheme = {"http": _PublicHTTP, "https": _PublicHTTPS}
    return pm


def guess(url):
    host = (urlsplit(url).hostname or "").lower()
    if host in ("discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"):
        return "discord"
    return "ntfy" if "ntfy" in host else "json"


def valid(url):
    try:
        u = urlsplit(url)
        return (u.scheme in ("http", "https") and bool(u.hostname) and not u.username and u.port != 0
                and len(url) <= 500 and not re.search(r"[\s\x00-\x1f\\]", url))
    except ValueError:
        return False


def send(kind, url, event, title, message, who, server, local_ok):
    """Raises SendError with a reason fit for display. The answer itself is never shown."""
    headers = {"User-Agent": "potarr"}
    if kind == "ntfy":
        url += ("&" if urlsplit(url).query else "?") + urlencode({"title": title})
        body = message.encode()
    else:
        headers["Content-Type"] = "application/json"
        payload = ({"content": f"**{title}**\n{message}"[:1900], "username": "potarr", "allowed_mentions": {"parse": []}}
                   if kind == "discord" else
                   {"event": event, "title": title, "message": message, "user": who, "server": server})
        body = json.dumps(payload).encode()
    try:
        r = _pool(local_ok).request("POST", url, body=body, headers=headers, redirect=False, retries=False,
                                    timeout=urllib3.Timeout(connect=5, read=10), preload_content=False)
        status = r.status
        r.close()
    except _Private as exc:
        raise SendError("cette adresse est sur un réseau local : seul l'administrateur peut en utiliser une") from exc
    except (urllib3.exceptions.HTTPError, OSError, ValueError) as exc:
        raise SendError("cette adresse ne répond pas") from exc
    if not 200 <= status < 300:
        raise SendError(f"cette adresse a répondu HTTP {status}")


class Notifier:
    def __init__(self, app, background=True):
        self.app, self.started = app, time.time()
        self.jobs = queue.Queue(maxsize=1000)
        if background:
            threading.Thread(target=self._loop, daemon=True).start()
            threading.Thread(target=self._deliver, daemon=True).start()

    # ------------------------------------------------------------ quoi envoyer
    def push(self, conn, user, event, a=""):
        title, message = (translate(x, user["lang"]) for x in TEXTS[event])
        with self.app.app_context():  # la clé de chiffrement, aussi depuis la boucle
            url = security.decrypt(user["notify_url"] or "")
        try:
            self.jobs.put_nowait({
                "uid": user["id"], "url": url, "kind": user["notify_kind"], "event": event,
                "title": title, "message": message.replace("{a}", str(a)), "who": user["username"],
                "server": db.setting(conn, "server_name", "potarr"), "local": bool(user["is_admin"])})
        except queue.Full:
            log.warning("file de notifications pleine")

    def downloaded(self, conn, uid, name):
        u = conn.execute("SELECT * FROM users WHERE id=? AND banned=0 AND notify_url IS NOT NULL", (uid,)).fetchone()
        if u and "done" in json.loads(u["notify_events"] or "[]"):
            self.push(conn, u, "done", name)

    def tick(self, conn, now=None):
        """Compare chaque abonné à son dernier état connu et envoie ce qui a changé."""
        now = now or time.time()
        for u in conn.execute("SELECT * FROM users WHERE banned=0 AND notify_url IS NOT NULL AND agent_token_hash IS NOT NULL").fetchall():
            wanted, known = json.loads(u["notify_events"] or "[]"), json.loads(u["notify_state"] or "{}")
            state, arg = dict(known), {}
            # Depuis le démarrage au plus tôt : après une panne du serveur, tout le monde semblerait éteint.
            silent = now - max(u["agent_seen_at"] or 0, self.started)
            if silent > OFFLINE_AFTER:
                state["offline"] = True
            elif u["agent_seen_at"] and now - u["agent_seen_at"] < core.ONLINE:
                state["offline"] = False
                try:
                    status = json.loads(u["agent_status"] or "{}")
                except ValueError:
                    status = {}
                if "bad_folders" in status:
                    state["folder"] = status["bad_folders"] > 0
                port = self.app.ports.view(u["id"])
                if port["state"] in ("open", "closed"):
                    state["port"], arg["port"] = port["state"] == "closed", port["port"]
            for ev in ("offline", "folder", "port"):
                if ev in wanted and bool(state.get(ev)) != bool(known.get(ev)):
                    self.push(conn, u, ev if state[ev] else f"{ev}_ok", arg.get(ev, ""))
                elif ev not in wanted:
                    state.pop(ev, None)
            if state != known:
                conn.execute("UPDATE users SET notify_state=? WHERE id=?", (json.dumps(state), u["id"]))

    # ------------------------------------------------------------ boucles
    def _loop(self):
        while True:
            time.sleep(60)
            conn = db.connect()
            try:
                self.tick(conn)
            except Exception:  # noqa: BLE001 — la boucle ne doit jamais mourir
                log.exception("notifications")
            finally:
                conn.close()

    def deliver(self, job, pauses=RETRIES):
        error = None
        for pause in pauses:
            time.sleep(pause)
            try:
                send(job["kind"], job["url"], job["event"], job["title"], job["message"], job["who"], job["server"], job["local"])
                error = None
                break
            except SendError as exc:
                error = str(exc)
        conn = db.connect()
        try:
            conn.execute("UPDATE users SET notify_error=? WHERE id=?", (error, job["uid"]))
        finally:
            conn.close()

    def _deliver(self):
        while True:
            job = self.jobs.get()
            # Chacun dans son fil : une adresse en panne ne retarde pas les autres.
            threading.Thread(target=self._safe, args=(job,), daemon=True).start()

    def _safe(self, job):
        try:
            self.deliver(job)
        except Exception:  # noqa: BLE001
            log.exception("envoi d'une notification")


# ---------------------------------------------------------------- réglages
def view(u):
    """L'adresse vaut un mot de passe : on n'en montre que le site."""
    url = security.decrypt(u["notify_url"] or "")
    return {"on": bool(url), "host": urlsplit(url).hostname or "" if url else "", "kind": u["notify_kind"] or "",
            "events": json.loads(u["notify_events"] or "null") or DEFAULT if not url else json.loads(u["notify_events"] or "[]"),
            "error": u["notify_error"]}


def _test(u, kind, url):
    wait = current_app.notify_tries.take(u["id"])
    if wait:
        return ratelimit.message(wait), 429
    title, message = (translate(x, u["lang"]) for x in TEXTS["test"])
    try:
        send(kind, url, "test", title, message, u["username"], db.setting(db.get(), "server_name", "potarr"), bool(u["is_admin"]))
    except SendError as exc:
        return str(exc), 400
    return None


@bp.post("/api/account/notify")
@security.login_required
def save():
    """Une nouvelle adresse n'est enregistrée que si elle reçoit le message d'essai."""
    d, u = request.get_json(silent=True) or {}, request.user
    if d.get("off"):
        db.get().execute("UPDATE users SET notify_url=NULL, notify_kind=NULL, notify_events=NULL, notify_state=NULL, "
                         "notify_error=NULL WHERE id=?", (u["id"],))
        return jsonify(ok=True)
    events = [e for e in EVENTS if e in (d.get("events") or [])]
    url = str(d.get("url") or "").strip()
    stored = security.decrypt(u["notify_url"] or "")
    if not url and not stored:
        return jsonify(error="Colle l'adresse du webhook"), 400
    if url and not valid(url):
        return jsonify(error="l'adresse doit commencer par http:// ou https://"), 400
    kind = d.get("kind") if d.get("kind") in KINDS else guess(url) if url else u["notify_kind"]
    if url or kind != u["notify_kind"]:
        refused = _test(u, kind, url or stored)
        if refused:
            return jsonify(error=refused[0]), refused[1]
    db.get().execute("UPDATE users SET notify_url=?, notify_kind=?, notify_events=?, notify_error=NULL WHERE id=?",
                     (security.encrypt(url or stored), kind, json.dumps(events), u["id"]))
    return jsonify(ok=True, tested=bool(url or kind != u["notify_kind"]))


@bp.post("/api/account/notify/test")
@security.login_required
def test():
    url = security.decrypt(request.user["notify_url"] or "")
    if not url:
        return jsonify(error="Colle l'adresse du webhook"), 400
    refused = _test(request.user, request.user["notify_kind"], url)
    db.get().execute("UPDATE users SET notify_error=? WHERE id=?", (refused[0] if refused and refused[1] == 400 else None, request.user["id"]))
    return (jsonify(error=refused[0]), refused[1]) if refused else jsonify(ok=True)
