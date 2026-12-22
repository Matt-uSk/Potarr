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
VERSION = 1     # à augmenter quand _fetch rapporte plus de choses : tout est alors redemandé
MAX_CAST = 25
PHOTO = "https://image.tmdb.org/t/p/w185"
PEOPLE_DIR = os.path.join(POSTER_DIR, "people")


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


def cast(data: dict) -> list:
    """[(person id, name, photo path, role)] in billing order; a series counts all its seasons."""
    out = []
    for p in ((data.get("credits") or data.get("aggregate_credits") or {}).get("cast") or [])[:MAX_CAST]:
        if not p.get("id") or not p.get("name"):
            continue
        role = p.get("character") or next((r.get("character") for r in p.get("roles") or [] if r.get("character")), "")
        photo = p.get("profile_path") or ""
        out.append((int(p["id"]), str(p["name"])[:120], photo if PHOTO_PATH.fullmatch(photo) else None, str(role or "")[:160]))
    return out


PHOTO_PATH = re.compile(r"/[\w-]+\.(jpg|png)")


def photo_file(person_id: int, photo: str):
    """Local copy of a portrait, downloaded the first time someone sees it; None if unavailable."""
    path = os.path.join(PEOPLE_DIR, f"{int(person_id)}.jpg")
    if os.path.exists(path):
        return path
    if not PHOTO_PATH.fullmatch(photo or ""):
        return None
    try:
        r = _http().get(PHOTO + photo, timeout=8)
    except requests.RequestException:
        return None
    if not r.ok or not r.headers.get("Content-Type", "").startswith("image/") or len(r.content) > 2_000_000:
        return None
    os.makedirs(PEOPLE_DIR, exist_ok=True)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(r.content)
    os.replace(tmp, path)
    return path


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
            (r["kind"], r["ext_id"]): r["fetched_at"] if r["v"] >= VERSION else 0
            for r in conn.execute("SELECT kind, ext_id, fetched_at, v FROM meta")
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
            data = _get(api_key, f"/{kind}/{tmdb_id}", language=lang,
                        append_to_response="credits" if kind == "movie" else "aggregate_credits") if tmdb_id else None
            title = overview = poster = None
            year = rating = None
            votes, people = 0, []
            if data:
                title = data.get("title") or data.get("name")
                overview = data.get("overview")
                date = data.get("release_date") or data.get("first_air_date") or ""
                year = int(date[:4]) if date[:4].isdigit() else None
                votes = int(data.get("vote_count") or 0)
                rating = round(float(data.get("vote_average") or 0), 1) if votes else None
                people = cast(data)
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
                "INSERT INTO meta(kind, ext_id, tmdb_id, title, year, overview, poster, fetched_at, rating, votes, v) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind, ext_id) DO UPDATE SET "
                "tmdb_id=excluded.tmdb_id, title=excluded.title, year=excluded.year, "
                "overview=excluded.overview, poster=excluded.poster, trailer=NULL, fetched_at=excluded.fetched_at, "
                "rating=excluded.rating, votes=excluded.votes, v=excluded.v",
                (kind, ext, tmdb_id, title, year, overview, poster, int(time.time()), rating, votes, VERSION),
            )
            conn.execute("BEGIN IMMEDIATE")
            conn.executemany("INSERT INTO people(id, name, photo) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
                             "name=excluded.name, photo=excluded.photo", [p[:3] for p in people])
            conn.execute("DELETE FROM credits WHERE kind=? AND ext_id=?", (kind, ext))
            conn.executemany("INSERT OR IGNORE INTO credits(kind, ext_id, person_id, role, position) VALUES(?,?,?,?,?)",
                             [(kind, ext, p[0], p[3], n) for n, p in enumerate(people)])
            conn.execute("COMMIT")
        finally:
            conn.close()
