"""TMDB enrichment: posters, overviews and localised titles for the catalogue.

Runs in a background thread with its own DB connection. Everything is cached
in the `meta` table and posters on disk, so TMDB is asked once per title.
"""
import os
import queue
import re
import threading
import time

import requests

from . import db

API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w342"
POSTER_DIR = os.path.join(db.DATA_DIR, "posters")
REFRESH_AFTER = 30 * 86400
WORKERS = 6


class TmdbError(Exception):
    pass


def _auth(key: str):
    key = (key or "").strip()
    if not key:
        raise TmdbError("Clé TMDB absente")
    if key.startswith("eyJ"):  # jeton de lecture v4
        return {"Authorization": f"Bearer {key}"}, {}
    return {}, {"api_key": key}


_local = threading.local()


def _http():
    """One keep-alive session per thread: avoids a TLS handshake per request."""
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
    return _local.s


def _get(key, path, **params):
    headers, auth = _auth(key)
    try:
        r = _http().get(API + path, headers=headers, params={**auth, **params}, timeout=15)
    except requests.RequestException as exc:
        raise TmdbError(f"TMDB injoignable : {exc.__class__.__name__}") from exc
    if r.status_code == 401:
        raise TmdbError("Clé TMDB refusée")
    if r.status_code == 404:
        return None
    if r.status_code == 429:
        time.sleep(2)
        return _get(key, path, **params)
    if r.status_code >= 400:
        raise TmdbError(f"TMDB HTTP {r.status_code}")
    return r.json()


def test_key(key: str) -> str:
    _get(key, "/configuration")
    return "ok"


def trailer(key: str, kind: str, tmdb_id: int, lang: str) -> str:
    """YouTube id of the best trailer: in the catalogue language, else in English."""
    for code in dict.fromkeys((lang or "fr-FR", "en-US")):
        data = _get(key, f"/{'movie' if kind == 'movie' else 'tv'}/{int(tmdb_id)}/videos", language=code) or {}
        found = [v for v in data.get("results") or []
                 if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")
                 and re.fullmatch(r"[\w-]{6,20}", str(v.get("key") or ""))]
        if found:
            found.sort(key=lambda v: (v["type"] != "Trailer", not v.get("official")))
            return found[0]["key"]
    return ""


def meta_key(kind: str, tmdb_id, tvdb_id):
    """('movie', 'tmdb:603') / ('tv', 'tmdb:1399') / ('tv', 'tvdb:121361')."""
    kind = "movie" if kind == "movie" else "tv"
    if tmdb_id:
        return kind, f"tmdb:{int(tmdb_id)}"
    if kind == "tv" and tvdb_id:
        return kind, f"tvdb:{int(tvdb_id)}"
    return None


class Enricher:
    def __init__(self, app):
        self.app = app
        self.q = queue.Queue()
        self.pending = set()
        self.lock = threading.Lock()
        os.makedirs(POSTER_DIR, exist_ok=True)
        # Plusieurs requêtes en parallèle : TMDB tolère ~40 req/s, un seul fil
        # mettait des dizaines de minutes à remplir un gros catalogue.
        for _ in range(WORKERS):
            threading.Thread(target=self._loop, daemon=True).start()

    @property
    def pending_count(self):
        with self.lock:
            return len(self.pending)

    def enqueue(self, keys):
        with self.lock:
            for k in keys:
                if k and k not in self.pending:
                    self.pending.add(k)
                    self.q.put(k)

    def queue_missing(self, conn):
        """Queue every catalogue title with no meta yet, or stale meta."""
        rows = conn.execute(
            "SELECT DISTINCT kind, tmdb_id, tvdb_id FROM items "
            "WHERE tmdb_id IS NOT NULL OR tvdb_id IS NOT NULL"
        ).fetchall()
        known = {
            (r["kind"], r["ext_id"]): r["fetched_at"]
            for r in conn.execute("SELECT kind, ext_id, fetched_at FROM meta")
        }
        now = time.time()
        todo = []
        for r in rows:
            k = meta_key(r["kind"], r["tmdb_id"], r["tvdb_id"])
            if k and now - known.get(k, 0) > REFRESH_AFTER:
                todo.append(k)
        self.enqueue(todo)
        return len(todo)

    def _loop(self):
        while True:
            key = self.q.get()
            try:
                self._fetch(key)
            except Exception as exc:  # noqa: BLE001 — never kill the worker
                self.app.logger.warning("TMDB %s : %s", key, exc)
            finally:
                with self.lock:
                    self.pending.discard(key)

    def _fetch(self, key):
        kind, ext = key
        conn = db.connect()
        try:
            from .security import decrypt  # noqa: PLC0415

            with self.app.app_context():
                api_key = decrypt(db.setting(conn, "tmdb_key", ""))
            if not api_key:
                return
            lang = db.setting(conn, "tmdb_language", "fr-FR")
            src, ident = ext.split(":", 1)
            tmdb_id = int(ident) if src == "tmdb" else None
            if src == "tvdb":
                found = _get(api_key, f"/find/{ident}", external_source="tvdb_id")
                hits = (found or {}).get("tv_results") or []
                tmdb_id = hits[0]["id"] if hits else None
            data = _get(api_key, f"/{kind}/{tmdb_id}", language=lang) if tmdb_id else None
            title = overview = poster = None
            year = None
            if data:
                title = data.get("title") or data.get("name")
                overview = data.get("overview")
                date = data.get("release_date") or data.get("first_air_date") or ""
                year = int(date[:4]) if date[:4].isdigit() else None
                if data.get("poster_path"):
                    poster = f"{kind}-{tmdb_id}.jpg"
                    path = os.path.join(POSTER_DIR, poster)
                    if not os.path.exists(path):
                        img = _http().get(IMG + data["poster_path"], timeout=20)
                        if img.ok:
                            tmp = path + ".tmp"
                            with open(tmp, "wb") as fh:
                                fh.write(img.content)
                            os.replace(tmp, path)
                        else:
                            poster = None
            conn.execute(
                "INSERT INTO meta(kind, ext_id, tmdb_id, title, year, overview, poster, fetched_at) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(kind, ext_id) DO UPDATE SET "
                "tmdb_id=excluded.tmdb_id, title=excluded.title, year=excluded.year, "
                "overview=excluded.overview, poster=excluded.poster, trailer=NULL, fetched_at=excluded.fetched_at",
                (kind, ext, tmdb_id, title, year, overview, poster, int(time.time())),
            )
        finally:
            conn.close()
