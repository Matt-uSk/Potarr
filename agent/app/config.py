"""Agent settings and local state, under /config.

Secrets are encrypted with a key that is generated on first start and kept
in /config/.secret — nothing to set up for the member.
"""
import base64
import copy
import hashlib
import json
import os
import secrets
import threading

from cryptography.fernet import Fernet, InvalidToken

DATA_DIR = os.environ.get("DATA_DIR", "/config")
SETTINGS = os.path.join(DATA_DIR, "settings.json")
STATE = os.path.join(DATA_DIR, "state.json")
KEYFILE = os.path.join(DATA_DIR, ".secret")
PENDING_DIR = os.path.join(DATA_DIR, "pending")
HISTORY = os.path.join(DATA_DIR, "history.db")
QINDEX = os.path.join(DATA_DIR, "qindex.json")

DEFAULTS = {
    "configured": False,
    "ui": {"username": "", "password_hash": "",
           # totp_on à part du secret : si le secret devient illisible, la connexion est refusée, pas ouverte
           "totp_on": False, "totp_secret": "", "totp_pending": "", "totp_recovery": [], "totp_last": 0,
           "sso": False},             # ouvrir l'agent avec la session du serveur
    "radarr": {"enabled": False, "url": "", "api_key": "", "root_folders": []},
    "sonarr": {"enabled": False, "url": "", "api_key": "", "root_folders": []},
    "qbit": {"url": "", "username": "", "password": "", "api_key": ""},
    "server": {"url": "", "username": "", "agent_token": "", "torznab_url": "", "torznab_key": "",
               "torznab_changed": False},
    "paths": {"mappings": []},          # [{"from": chemin vu par l'agent, "to": chemin vu par qBit}]
    "seeding": {"idle_days": 7, "category": "potarr", "tag": "potarr"},
    "hashing": {"enabled": True, "max_mbps": 100},
    "sync_minutes": 30,
    # « Ajouter à mon Radarr/Sonarr » depuis le site : profil et dossier utilisés (0/"" = le premier).
    "adding": {"radarr_profile": 0, "radarr_root": "", "sonarr_profile": 0, "sonarr_root": "",
               "via_seerr": False},
    "seerr": {"url": "", "api_key": ""},
    "agent_url": "",
    # Adresses ouvertes par le navigateur ; vide = celle des connexions, si un navigateur peut la joindre.
    "links": {"radarr": "", "sonarr": ""},
}
SECRET_FIELDS = ("radarr.api_key", "sonarr.api_key", "qbit.password", "qbit.api_key",
                 "server.agent_token", "server.torznab_key", "seerr.api_key",
                 "ui.totp_secret", "ui.totp_pending")


def secret_key() -> str:
    env = os.environ.get("SECRET_KEY", "")
    if env:
        return env
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(KEYFILE):
        with open(KEYFILE, "w") as fh:
            fh.write(secrets.token_hex(32))
        os.chmod(KEYFILE, 0o600)
    with open(KEYFILE) as fh:
        return fh.read().strip()


def _fernet():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret_key().encode()).digest()))


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _get(d, dotted):
    for part in dotted.split("."):
        d = d.get(part) if isinstance(d, dict) else None
    return d


def _set(d, dotted, value):
    parts = dotted.split(".")
    for part in parts[:-1]:
        d = d.setdefault(part, {})
    d[parts[-1]] = value


def _atomic_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


class Settings:
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        os.makedirs(PENDING_DIR, exist_ok=True)
        self.lock = threading.RLock()
        self.data = self._load()

    def _load(self):
        if not os.path.exists(SETTINGS):
            return copy.deepcopy(DEFAULTS)
        with open(SETTINGS, encoding="utf-8") as fh:
            data = _merge(DEFAULTS, json.load(fh))
        f = _fernet()
        for field in SECRET_FIELDS:
            enc = _get(data, field)
            if enc:
                try:
                    _set(data, field, f.decrypt(enc.encode()).decode())
                except InvalidToken:
                    _set(data, field, "")
        return data

    def save(self):
        with self.lock:
            out = copy.deepcopy(self.data)
            f = _fernet()
            for field in SECRET_FIELDS:
                plain = _get(out, field)
                if plain:
                    _set(out, field, f.encrypt(plain.encode()).decode())
            _atomic_json(SETTINGS, out)

    def get(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def update(self, patch):
        with self.lock:
            self.data = _merge(self.data, patch)
            self.save()

    def public(self):
        view = self.get()
        view["ui"] = {"username": view["ui"]["username"]}
        for field in SECRET_FIELDS:
            if _get(view, field):
                _set(view, field, "••••••••")
        return view

    @staticmethod
    def masked(v):
        return isinstance(v, str) and v != "" and v.strip("•") == ""


class State:
    """Small persistent state: torrents this agent added to qBit, prepared items."""

    def __init__(self):
        self.lock = threading.RLock()
        self.data = {"seeded": {}, "prepared": {}, "sources": {}}
        if os.path.exists(STATE):
            try:
                with open(STATE, encoding="utf-8") as fh:
                    self.data.update(json.load(fh))
            except (ValueError, OSError):
                pass

    def save(self):
        with self.lock:
            _atomic_json(STATE, self.data)

    def mark_seeded(self, info_hash, meta):
        with self.lock:
            self.data["seeded"][info_hash] = meta
            self.save()

    def unmark_seeded(self, info_hash):
        with self.lock:
            self.data["seeded"].pop(info_hash, None)
            self.save()

    def seeded(self):
        with self.lock:
            return dict(self.data["seeded"])

    def set_source(self, info_hash, qbit_hash):
        """potarr info-hash -> hash of the qBit torrent its pieces came from."""
        with self.lock:
            if self.data.setdefault("sources", {}).get(info_hash) != qbit_hash:
                self.data["sources"][info_hash] = qbit_hash
                self.save()

    def source_for(self, info_hash):
        with self.lock:
            return self.data.get("sources", {}).get(info_hash)

    def mark_prepared(self, local_id, meta):
        with self.lock:
            self.data["prepared"][local_id] = meta
            self.save()
