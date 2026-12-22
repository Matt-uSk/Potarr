"""Radarr / Sonarr: clients and catalogue building.

The release name published for each file is the one the file had BEFORE
Radarr/Sonarr renamed it — that is what other members' *arr will parse, and
what cross-seed recognises. Sources, best first:
  movies   : history import sourceTitle → sceneName → original file name → file name
  episodes : sceneName → original file name → sourceTitle (only if it names
             this very episode, never a season pack) → file name
"""
import os
import re
import time

import requests

MEDIA_EXT = {".mkv", ".mp4", ".avi", ".m4v", ".ts", ".m2ts", ".mov", ".wmv", ".webm", ".iso"}
HEX40 = re.compile(r"^[0-9a-fA-F]{40}$")
EP_RE = re.compile(r"S(\d{1,3})E(\d{1,4})", re.I)
HISTORY_PAGES = 60


class ArrError(Exception):
    pass


class GrabError(ArrError):
    """The title is in Radarr/Sonarr, but it could not download the chosen release."""


class ArrClient:
    def __init__(self, url, api_key, timeout=30):
        self.url = (url or "").rstrip("/")
        self.s = requests.Session()
        self.s.headers.update({"X-Api-Key": api_key or "", "Accept": "application/json"})
        self.timeout = timeout

    def get(self, path, **params):
        return self.call("GET", path, params=params)

    def post(self, path, body):
        return self.call("POST", path, json=body)

    def put(self, path, body):
        return self.call("PUT", path, json=body)

    def call(self, method, path, **kw):
        if not self.url:
            raise ArrError("URL manquante")
        try:
            r = self.s.request(method, f"{self.url}/api/v3{path}", timeout=self.timeout, **kw)
        except requests.exceptions.ConnectionError as exc:
            raise ArrError("connexion impossible (URL ou réseau)") from exc
        except requests.exceptions.Timeout as exc:
            raise ArrError("délai dépassé") from exc
        if r.status_code == 401:
            raise ArrError("clé API refusée")
        if r.status_code >= 400:
            raise ArrError(_arr_error(r))
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError as exc:
            raise ArrError("réponse non JSON (mauvaise URL ?)") from exc

    def status(self):
        d = self.get("/system/status")
        return {"app": d.get("appName", "?"), "version": d.get("version", "?")}

    def root_folders(self):
        return [{"path": rf["path"].rstrip("/"), "free": rf.get("freeSpace")} for rf in self.get("/rootfolder")]

    def imports(self):
        """Latest download-import record per media id, and per imported path."""
        by_id, by_path, page = {}, {}, 1
        while page <= HISTORY_PAGES:
            d = self.get("/history", page=page, pageSize=1000, sortKey="date",
                         sortDirection="descending", eventType=3)
            records = d.get("records", []) if isinstance(d, dict) else []
            for rec in records:
                if rec.get("eventType") not in ("downloadFolderImported", 3):
                    continue
                key = rec.get("movieId") or rec.get("episodeId")
                if key and key not in by_id:
                    by_id[key] = rec
                path = (rec.get("data") or {}).get("importedPath")
                if path and path not in by_path:
                    by_path[path] = rec
            if not records or page * 1000 >= int(d.get("totalRecords", 0) or 0):
                break
            page += 1
        return by_id, by_path


def _arr_error(r):
    """Radarr/Sonarr explain refusals as [{"errorMessage": ...}] or {"message": ...}."""
    try:
        d = r.json()
    except ValueError:
        return f"HTTP {r.status_code}"
    if isinstance(d, list) and d and isinstance(d[0], dict):
        return d[0].get("errorMessage") or f"HTTP {r.status_code}"
    if isinstance(d, dict):
        return d.get("message") or d.get("error") or f"HTTP {r.status_code}"
    return f"HTTP {r.status_code}"


def profiles(client):
    return [{"id": p["id"], "name": p["name"]} for p in client.get("/qualityprofile")]


def _pick(client, profile_id, root):
    profs = profiles(client)
    if not profs:
        raise ArrError("aucun profil de qualité")
    pid = profile_id if any(p["id"] == profile_id for p in profs) else profs[0]["id"]
    roots = [r["path"] for r in client.root_folders()]
    if not roots:
        raise ArrError("aucun dossier racine")
    path = root if root in roots else roots[0]
    return pid, path


def _movie(client, tmdb_id):
    try:
        found = client.get("/movie/lookup/tmdb", tmdbId=int(tmdb_id))
    except ArrError as exc:
        if str(exc) not in ("NotFound", "HTTP 404"):
            raise
        found = None
    movie = found[0] if isinstance(found, list) else found
    if not movie:
        raise ArrError("film introuvable dans Radarr")
    return movie


def _create_movie(client, movie, profile_id, root, search):
    pid, path = _pick(client, profile_id, root)
    movie.update(qualityProfileId=pid, rootFolderPath=path, monitored=True,
                 minimumAvailability=movie.get("minimumAvailability") or "released",
                 addOptions={"searchForMovie": search})
    return client.post("/movie", movie), path


def add_movie(client, tmdb_id, profile_id=0, root=""):
    """Add a film to Radarr and search it, or search it if it is already there."""
    movie = _movie(client, tmdb_id)
    if movie.get("id"):
        if movie.get("hasFile"):
            return "déjà dans Radarr, fichier présent"
        client.post("/command", {"name": "MoviesSearch", "movieIds": [movie["id"]]})
        return "déjà dans Radarr : recherche lancée"
    _, path = _create_movie(client, movie, profile_id, root, True)
    return f"ajouté à Radarr ({path}), recherche lancée"


def _series(client, tvdb_id):
    found = client.get("/series/lookup", term=f"tvdb:{int(tvdb_id)}")
    if not found:
        raise ArrError("série introuvable dans Sonarr")
    return found[0]


def _create_series(client, series, profile_id, root, everything):
    pid, path = _pick(client, profile_id, root)
    series.update(qualityProfileId=pid, rootFolderPath=path, monitored=True, seasonFolder=True)
    try:  # Sonarr v3 exige un profil de langue, v4 n'en a plus
        langs = client.get("/languageprofile")
        if langs:
            series["languageProfileId"] = langs[0]["id"]
    except ArrError:
        pass
    if everything:
        series["addOptions"] = {"monitor": "all", "searchForMissingEpisodes": True}
        return client.post("/series", series), path
    for se in series.get("seasons") or []:
        se["monitored"] = False
    series["addOptions"] = {"monitor": "none", "searchForMissingEpisodes": False}
    return _settled(client, client.post("/series", series)["id"]), path


def _settled(client, series_id, timeout=90):
    """A new series gets its episodes a few seconds later, then Sonarr applies « monitor: none »
    and drops addOptions. Anything set before that would be lost."""
    end = time.time() + timeout
    while True:
        series = client.get(f"/series/{series_id}")
        if not series.get("addOptions") and client.get("/episode", seriesId=series_id):
            return series
        if time.time() > end:
            raise ArrError("série ajoutée, mais Sonarr n'a pas encore chargé ses épisodes : réessaie dans un instant")
        time.sleep(2)


def add_series(client, tvdb_id, seasons=None, profile_id=0, root=""):
    """Add a series to Sonarr (all of it, or some seasons) and search what was asked."""
    series, wanted = _series(client, tvdb_id), set(seasons or [])
    if series.get("id"):
        if not wanted:
            client.post("/command", {"name": "SeriesSearch", "seriesId": series["id"]})
            return "déjà dans Sonarr : recherche lancée"
        return _complete_series(client, client.get(f"/series/{series['id']}"), wanted)
    series, path = _create_series(client, series, profile_id, root, not wanted)
    if not wanted:
        return f"ajoutée à Sonarr ({path}), recherche lancée"
    _complete_series(client, series, wanted)
    label = ", ".join(str(n) for n in sorted(wanted))
    if len(wanted) > 1:
        return f"ajoutée à Sonarr ({path}) : saisons {label} suivies, recherche lancée"
    return f"ajoutée à Sonarr ({path}) : saison {label} suivie, recherche lancée"


# ---------------------------------------------------- une release précise
def grab_movie(client, tmdb_id, info_hash, profile_id=0, root=""):
    """Make Radarr download this very release. False if its indexers did not return it."""
    movie = _movie(client, tmdb_id)
    if not movie.get("id"):
        movie, _ = _create_movie(client, movie, profile_id, root, False)
    return _grab(client, info_hash, [{"movieId": movie["id"]}], {"movieId": movie["id"]})


def grab_episodes(client, tvdb_id, info_hash, episodes, profile_id=0, root=""):
    """Same for Sonarr. episodes: {season: [numbers]} covered by the release; only those are monitored."""
    series = _series(client, tvdb_id)
    if not series.get("id"):
        series, _ = _create_series(client, series, profile_id, root, False)
    sid, wanted = series["id"], {(int(s), e) for s, nums in episodes.items() for e in nums}
    eps = [e for e in client.get("/episode", seriesId=sid) if (e.get("seasonNumber"), e.get("episodeNumber")) in wanted]
    lacking = [e["id"] for e in eps if not e.get("hasFile")]
    if lacking:
        client.put("/episode/monitor", {"episodeIds": lacking, "monitored": True})
    by_season = [{"seriesId": sid, "seasonNumber": int(s)} for s in episodes]
    single = [{"episodeId": eps[0]["id"]}] if eps else []
    body = {"seriesId": sid, **({"episodeId": eps[0]["id"]} if len(eps) == 1 else {})}
    return _grab(client, info_hash, single + by_season if len(wanted) == 1 else by_season + single, body)


def _grab(client, info_hash, searches, body):
    """Interactive search, then « download » on the result with this exact info hash."""
    before, client.timeout = client.timeout, 180  # interroge tous les indexeurs : souvent long
    try:
        for params in searches:
            for r in client.get("/release", **params) or []:
                if info_hash in ((r.get("infoHash") or "").lower(), (r.get("guid") or "").lower()):
                    client.post("/release", {"guid": r["guid"], "indexerId": r["indexerId"], **body})
                    return True
    except ArrError as exc:
        raise GrabError(str(exc)) from exc
    finally:
        client.timeout = before
    return False


def download_category(client, kind, port=None):
    """Category this *arr watches in qBittorrent, or None."""
    found = []
    for d in client.get("/downloadclient"):
        if d.get("implementation") != "QBittorrent" or not d.get("enable"):
            continue
        f = {x.get("name"): x.get("value") for x in d.get("fields") or []}
        cat = f.get("movieCategory" if kind == "movie" else "tvCategory")
        if cat:
            found.append((f.get("port") != port, d.get("priority") or 1, cat))
    return min(found)[2] if found else None


def _complete_series(client, series, wanted):
    """Search only the aired episodes without a file; those already there are left alone."""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    have, lacking = set(), {}
    for e in client.get("/episode", seriesId=series["id"]):
        n = e.get("seasonNumber")
        if n not in wanted:
            continue
        if e.get("hasFile"):
            have.add(n)
        elif (e.get("airDateUtc") or "") <= now:
            lacking.setdefault(n, []).append(e["id"])
    if not lacking:
        return "déjà dans Sonarr, aucun épisode manquant"
    # Suivre une saison fait suivre tous ses épisodes par Sonarr : seulement si elle est vide.
    empty = set(lacking) - have
    if empty:
        for se in series.get("seasons") or []:
            if se.get("seasonNumber") in empty:
                se["monitored"] = True
        client.put(f"/series/{series['id']}", series)
    ids = [i for v in lacking.values() for i in v]
    client.put("/episode/monitor", {"episodeIds": ids, "monitored": True})
    for n in sorted(empty):
        client.post("/command", {"name": "SeasonSearch", "seriesId": series["id"], "seasonNumber": n})
    single = [i for n, v in sorted(lacking.items()) if n not in empty for i in v]
    if single:
        client.post("/command", {"name": "EpisodeSearch", "episodeIds": single})
    return f"déjà dans Sonarr : recherche lancée pour les épisodes manquants ({len(ids)})"


def _stem(path):
    base = os.path.basename(path or "")
    root, ext = os.path.splitext(base)
    return root if ext.lower() in MEDIA_EXT else base


def _hash(rec):
    h = (rec or {}).get("downloadId") or ""
    return h.lower() if HEX40.match(h) else None


def _under(path, roots):
    p = os.path.normpath(path or "")
    return any(p == os.path.normpath(r) or p.startswith(os.path.normpath(r) + os.sep) for r in roots)


def _quality(f):
    q = (f.get("quality") or {}).get("quality") or {}
    return {"name": q.get("name", ""), "resolution": q.get("resolution") or 0}


def _langs(f):
    return [l.get("name") for l in (f.get("languages") or []) if l.get("name")]


def movies(client, roots):
    by_id, by_path = client.imports()
    out = []
    for m in client.get("/movie"):
        f = m.get("movieFile")
        if not f or not m.get("hasFile") or not _under(m.get("rootFolderPath"), roots):
            continue
        rec = by_path.get(f.get("path")) or by_id.get(m.get("id"))
        release = ((rec or {}).get("sourceTitle") or f.get("sceneName")
                   or _stem((rec or {}).get("data", {}).get("droppedPath")) or _stem(f.get("path")))
        out.append({
            "id": f"radarr-{f['id']}", "kind": "movie", "title": m.get("title"), "year": m.get("year"),
            "tmdb_id": m.get("tmdbId"), "imdb_id": m.get("imdbId"),
            "rt": int(((m.get("ratings") or {}).get("rottenTomatoes") or {}).get("value") or 0) or None,
            "release_name": release, "size": f.get("size", 0), "quality": _quality(f),
            "languages": _langs(f), "source_hash": _hash(rec), "added": f.get("dateAdded"),
            "_path": f.get("path"),
        })
    return out


def _names_episode(title, season, episodes):
    m = EP_RE.search(title or "")
    return bool(m) and int(m.group(1)) == season and int(m.group(2)) in episodes


def episodes(client, roots):
    by_id, by_path = client.imports()
    out = []
    for s in client.get("/series"):
        if not _under(s.get("rootFolderPath"), roots):
            continue
        if not (s.get("statistics") or {}).get("episodeFileCount"):
            continue
        eps_by_file = {}
        for ep in client.get("/episode", seriesId=s["id"]):
            if ep.get("episodeFileId"):
                eps_by_file.setdefault(ep["episodeFileId"], []).append(ep)
        for f in client.get("/episodefile", seriesId=s["id"]):
            eps = sorted(eps_by_file.get(f["id"], []), key=lambda e: e.get("episodeNumber") or 0)
            numbers = [e.get("episodeNumber") for e in eps if e.get("episodeNumber") is not None]
            season = f.get("seasonNumber")
            rec = by_path.get(f.get("path")) or next((by_id[e["id"]] for e in eps if e["id"] in by_id), None)
            src_title = (rec or {}).get("sourceTitle")
            release = (f.get("sceneName")
                       or _stem((rec or {}).get("data", {}).get("droppedPath"))
                       or (src_title if _names_episode(src_title, season, numbers) else None)
                       or _stem(f.get("path")))
            # Le hash d'origine ne sert que si le torrent ne contenait que cet épisode ;
            # pour un pack de saison, l'agent le verra à la taille et hachera le fichier seul.
            out.append({
                "id": f"sonarr-{f['id']}", "kind": "episode", "title": s.get("title"), "year": s.get("year"),
                "tvdb_id": s.get("tvdbId"), "tmdb_id": s.get("tmdbId"), "imdb_id": s.get("imdbId"),
                "slug": s.get("titleSlug"), "season": season, "episodes": numbers,
                "release_name": release, "size": f.get("size", 0), "quality": _quality(f),
                "languages": _langs(f), "source_hash": _hash(rec), "added": f.get("dateAdded"),
                "_path": f.get("path"),
            })
    return out


def first_file_per_root(service, client, roots):
    """One real file per selected root folder, to check the agent can read it."""
    found = {}
    if service == "radarr":
        for m in client.get("/movie"):
            f = m.get("movieFile")
            root = (m.get("rootFolderPath") or "").rstrip("/")
            if f and root in roots and root not in found:
                found[root] = f.get("path")
    else:
        for s in client.get("/series"):
            root = (s.get("rootFolderPath") or "").rstrip("/")
            if root in roots and root not in found and (s.get("statistics") or {}).get("episodeFileCount"):
                files = client.get("/episodefile", seriesId=s["id"])
                if files:
                    found[root] = files[0].get("path")
            if len(found) == len(roots):
                break
    return found
