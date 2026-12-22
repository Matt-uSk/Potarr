"""The agent's background work.

  sync      : Radarr/Sonarr → catalogue → server (every N minutes)
  prepare   : build the torrent of each file the server is waiting for
              (export from qBit when possible, otherwise hash in background)
  jobs      : seed on demand — add a torrent to qBit when someone asks
  cleanup   : remove idle potarr torrents from qBit (never any file)
  heartbeat : tell the server how this agent is doing
"""
import base64
import collections
import ipaddress
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from . import arr, paths, seerr, torrents
from .config import HISTORY, PENDING_DIR, QINDEX
from .history import History
from .qindex import QbitIndex
from .qbit import Qbit, QbitError
from .server import Server, ServerError

CHECKING = {"checkingUP", "checkingDL", "checkingResumeData", "queuedForChecking", "moving", "metaDL",
            "allocating"}
SIZE_SLACK = 200 * 1024 * 1024
SERVICE_NAMES = {"radarr": "Radarr", "sonarr": "Sonarr", "qbittorrent": "qBittorrent"}


def strip_private(item):
    return {k: v for k, v in item.items() if not k.startswith("_")}


def browser_url(cfg, name):
    """Address of Radarr/Sonarr for a link opened in the browser, or "" if it could not work there."""
    if not cfg[name]["enabled"]:
        return ""
    if cfg["links"][name]:
        return cfg["links"][name]
    u = urlsplit(cfg[name]["url"] or "")
    host = u.hostname or ""
    # « radarr » (nom de conteneur) ou localhost n'existent que du côté de l'agent.
    if ("." not in host and ":" not in host) or host.startswith("127.") or host == "::1":
        return ""
    return f"{u.scheme}://{u.netloc.rpartition('@')[2]}{u.path}".rstrip("/")


class Agent:
    def __init__(self, settings, state, log):
        self.settings, self.state, self.log = settings, state, log
        self.catalog = {}
        self.queue = []
        self.qlock = threading.Lock()
        self.sync_now = threading.Event()
        self.prepare_wake = threading.Event()
        self.cancel = threading.Event()
        self.jobs_running = set()
        self.pool = ThreadPoolExecutor(max_workers=3)
        self.started = False
        self.qindex = QbitIndex(QINDEX)
        self.history = History(HISTORY)
        self.priority = set()
        self.last_port = None
        self.status = {
            "services": {}, "service_errors": {}, "services_at": 0, "server": None, "server_error": None,
            "last_sync": None, "sync_error": None, "counts": {"movies": 0, "episodes": 0, "total": 0, "needed": 0},
            "prepare": {"queue": 0, "current": None, "done": 0, "size": 0, "rate": 0, "exported": 0, "hashed": 0,
                        "packs": 0, "reasons": {}, "priority": 0},
            "index": {"torrents": 0, "built_at": 0, "files": 0, "error": None},
            "errors": collections.deque(maxlen=20), "seeding": 0, "paths": None, "server_totp": None, "port": None,
        }

    # ------------------------------------------------------------ clients
    def cfg(self):
        return self.settings.get()

    def qbit(self, c=None):
        q = (c or self.cfg())["qbit"]
        return Qbit(q["url"], q["username"], q["password"], q["api_key"])

    def server(self, c=None):
        s = (c or self.cfg())["server"]
        return Server(s["url"], s["agent_token"])

    def map_path(self, path):
        """Path as the agent sees it → path as qBittorrent sees it."""
        maps = sorted(self.cfg()["paths"].get("mappings") or [], key=lambda m: -len(m.get("from", "")))
        for m in maps:
            src = (m.get("from") or "").rstrip("/")
            if src and (path == src or path.startswith(src + "/")):
                return (m.get("to") or "").rstrip("/") + path[len(src):]
        return path

    def unmap_path(self, path):
        """Path as qBittorrent sees it → path as the agent sees it."""
        maps = sorted(self.cfg()["paths"].get("mappings") or [], key=lambda m: -len(m.get("to", "")))
        for m in maps:
            dst = (m.get("to") or "").rstrip("/")
            if dst and (path == dst or path.startswith(dst + "/")):
                return (m.get("from") or "").rstrip("/") + path[len(dst):]
        return path

    def refresh_index(self, c=None):
        c = c or self.cfg()
        try:
            self.qindex.refresh(self.qbit(c), self.unmap_path, c["seeding"]["category"], c["seeding"]["tag"])
            self.status["index"].update(torrents=self.qindex.torrents, built_at=self.qindex.built_at,
                                        files=len(self.qindex.by_inode), error=None)
        except Exception as exc:  # noqa: BLE001
            if self.status["index"]["error"] == str(exc):
                return
            self.status["index"]["error"] = str(exc)
            self.error(f"lecture des torrents de qBittorrent : {exc}")

    def error(self, msg):
        self.log.warning(msg)
        self.status["errors"].appendleft({"at": int(time.time()), "msg": msg})

    # -------------------------------------------------------------- start
    def start(self):
        if self.started:
            return
        self.started = True
        for target in (self._sync_loop, self._prepare_loop, self._job_loop, self._cleanup_loop, self._heartbeat_loop):
            threading.Thread(target=target, daemon=True).start()

    # --------------------------------------------------------------- sync
    def _sync_loop(self):
        while True:
            self.check_paths()
            try:
                self.sync()
            except Exception as exc:  # noqa: BLE001 — la boucle ne doit jamais mourir
                self.status["sync_error"] = str(exc)
                self.error(f"synchronisation : {exc}")
            minutes = max(5, int(self.cfg().get("sync_minutes") or 30))
            self.sync_now.wait(minutes * 60)
            self.sync_now.clear()

    def check_paths(self):
        """Un dossier qui n'est plus visible (disque débranché, volume oublié) se signale tout seul."""
        try:
            results = paths.check(self.cfg())
        except Exception as exc:  # noqa: BLE001 — un contrôle ne doit pas empêcher la synchro
            self.error(f"accès aux fichiers : {exc}")
            return
        self.note_paths(results)

    def note_paths(self, results):
        old = self.status["paths"] or []
        mute = {r["service"] for r in results if r["code"] == "arr"}  # Radarr éteint : on ne sait pas, on garde l'état connu
        bad = [r for r in results if r["state"] == "error" and r["code"] != "arr"] + [r for r in old if r["service"] in mute]
        known = {r["root"] for r in old}
        for r in bad:
            if r["root"] not in known:
                self.error(f"dossier invisible pour l'agent : {r['root']}")
        if self.status["paths"] is not None or not mute:
            self.status["paths"] = bad

    def sync(self):
        c = self.cfg()
        items = []
        if c["radarr"]["enabled"]:
            items += arr.movies(arr.ArrClient(c["radarr"]["url"], c["radarr"]["api_key"]), c["radarr"]["root_folders"])
        if c["sonarr"]["enabled"]:
            items += arr.episodes(arr.ArrClient(c["sonarr"]["url"], c["sonarr"]["api_key"]), c["sonarr"]["root_folders"])
        items = [i for i in items if i["size"] and i["release_name"]]
        self.catalog = {i["id"]: i for i in items}
        resp = self.server(c).push_catalog([strip_private(i) for i in items])
        needed = [n["id"] for n in resp.get("needed", []) if n["id"] in self.catalog]
        if needed:
            self.refresh_index(c)

        def order(lid):
            it = self.catalog[lid]
            cheap = it.get("source_hash") or self.qindex.lookup(it.get("_path") or "")
            return (0 if lid in self.priority else 1, 0 if cheap else 1, -(_ts(it.get("added"))))

        with self.qlock:
            self.queue = sorted(needed, key=order)
            self.status["prepare"]["queue"] = len(self.queue)
        self.prepare_wake.set()
        self.status["counts"] = {
            "movies": sum(1 for i in items if i["kind"] == "movie"),
            "episodes": sum(1 for i in items if i["kind"] == "episode"),
            "total": resp.get("total", len(items)), "needed": len(needed),
        }
        self.status["last_sync"] = int(time.time())
        self.status["sync_error"] = None

    # ------------------------------------------------------------ prepare
    def set_priority(self, local_ids):
        """Items a member is waiting for: prepared before everything else."""
        new = {i for i in local_ids if i in self.catalog}
        if new == self.priority:
            return
        self.priority = new
        with self.qlock:
            self.queue.sort(key=lambda lid: 0 if lid in self.priority else 1)  # tri stable
        self.status["prepare"]["priority"] = len(new)
        self.prepare_wake.set()

    def _next(self):
        with self.qlock:
            if not self.queue:
                return None
            lid = self.queue.pop(0)
            self.status["prepare"]["queue"] = len(self.queue)
            return self.catalog.get(lid)

    def _prepare_loop(self):
        while True:
            if self.status["index"]["error"]:
                # Sans qBittorrent, on hacherait pour rien des fichiers qu'il permet de reprendre.
                self.prepare_wake.wait(60)
                self.prepare_wake.clear()
                self.refresh_index()
                continue
            item = self._next()
            if not item:
                self.prepare_wake.wait(60)
                self.prepare_wake.clear()
                continue
            try:
                self.prepare(item)
            except Exception as exc:  # noqa: BLE001
                self.error(f"préparation de « {item['release_name']} » : {exc}")
            finally:
                self.status["prepare"].update(current=None, done=0, size=0, rate=0)

    def _upload(self, item, info_raw, source_hash=None):
        try:
            self.server().put_torrent(item["id"], info_raw, source_hash or item.get("source_hash"))
            return "stored"
        except ServerError as exc:
            if exc.status == 409:  # une version de référence existe déjà : on l'adoptera
                return "adopt"
            if exc.status == 422:
                return "rejected"
            raise

    def prepare(self, item):
        c = self.cfg()
        pending = os.path.join(PENDING_DIR, item["id"] + ".info")
        if os.path.exists(pending):  # hachage déjà fait, envoi interrompu
            with open(pending, "rb") as fh:
                if self._upload(item, fh.read()) != "rejected":
                    os.remove(pending)
                    return

        # 1. Le fichier est encore dans qBittorrent (torrent d'origine, cross-seed ou
        #    pack de saison) : on réutilise ses hachages, rien à calculer.
        reused = self._reuse_from_qbit(c, item)
        if reused:
            return

        # 2. Sinon : hachage du fichier, en tâche de fond.
        if not c["hashing"]["enabled"]:
            return
        path = item.get("_path") or ""
        if not os.path.isfile(path):
            self.error(f"fichier introuvable pour l'agent : {path} — le volume est-il monté au même chemin que dans Radarr/Sonarr ?")
            return
        name = torrents.torrent_name(item["release_name"], path)
        t0 = time.monotonic()
        st = self.status["prepare"]
        st.update(current=item["release_name"], done=0, size=item["size"])

        def progress(done, size):
            elapsed = max(0.001, time.monotonic() - t0)
            st.update(done=done, size=size, rate=int(done / elapsed))

        info = torrents.hash_file(path, name, c["hashing"].get("max_mbps") or 0, self.cancel, progress)
        with open(pending, "wb") as fh:
            fh.write(info)
        if self._upload(item, info) != "rejected":
            os.remove(pending)
            st["hashed"] += 1
        else:
            os.remove(pending)
            self.error(f"torrent refusé par le serveur pour « {item['release_name']} »")

    def _why(self, reason):
        r = self.status["prepare"]["reasons"]
        r[reason] = r.get(reason, 0) + 1

    def _candidates(self, item):
        """qBit torrents holding this file, best first."""
        src = (item.get("source_hash") or "").lower()
        found = {cand["hash"]: cand for cand in self.qindex.lookup(item.get("_path") or "")}
        if src and src not in found:
            found[src] = {"hash": src, "nfiles": 0, "total": 0}  # via l'historique *arr, à vérifier
        size = item["size"]

        def rank(cand):
            fits = size <= cand["total"] <= size * 1.2 + SIZE_SLACK
            return (0 if cand["hash"] == src else 1, 0 if fits else 1, cand["total"] or 0)

        return sorted(found.values(), key=rank)[:4]

    def _reuse_from_qbit(self, c, item):
        cands = self._candidates(item)
        if not cands:
            self._why("absent de qBittorrent")
            return False
        try:
            q = self.qbit(c)
            why = None
            for cand in cands:
                t = q.get(cand["hash"])
                if not t:
                    why = why or "torrent d'origine retiré de qBittorrent"
                    continue
                if float(t.get("progress") or 0) < 1:
                    why = why or "torrent d'origine incomplet"
                    continue
                info = torrents.from_export(q.export(cand["hash"]))
                if not info:
                    why = why or "torrent v2 pur (pas réutilisable)"
                    continue
                meta = torrents.bencode.decode(info)
                total = torrents.total_size(meta)
                sizes = torrents.file_lengths(meta)
                whole = item["size"] <= total <= item["size"] * 1.2 + SIZE_SLACK
                has_file = item["size"] in sizes
                # pack : d'autres fichiers vidéo de taille comparable à côté du nôtre
                in_pack = has_file and sum(1 for x in sizes if x >= item["size"] * 0.3) > 1
                if not (whole or has_file):
                    why = why or "torrent d'origine trop différent du fichier"
                    continue
                res = self._upload(item, info, cand["hash"])
                if res == "rejected":
                    why = why or "torrent refusé par le serveur"
                    continue
                self.state.set_source(torrents.info_hash(info), cand["hash"])
                st = self.status["prepare"]
                st["exported"] += 1
                if in_pack:
                    st["packs"] += 1
                return True
            self._why(why or "absent de qBittorrent")
        except QbitError as exc:
            self.status["index"]["error"] = str(exc)  # met la préparation en pause
            with self.qlock:
                self.queue.insert(0, item["id"])
                self.status["prepare"]["queue"] = len(self.queue)
            self.error(f"export depuis qBittorrent : {exc}")
            return True
        return False

    # --------------------------------------------------------------- jobs
    def _job_loop(self):
        while True:
            try:
                jobs, reqs, prio, probes = self.server().tasks()
                for job in jobs:
                    if job["info_hash"] not in self.jobs_running:
                        self.jobs_running.add(job["info_hash"])
                        self.pool.submit(self._run_job, job)
                for req in reqs:
                    self.pool.submit(self._run_request, req)
                for p in probes[:3]:
                    threading.Thread(target=self._run_probe, args=(p,), daemon=True).start()  # la file peut être longue
                self.set_priority(prio)
            except ServerError as exc:
                self.status["server_error"] = str(exc)
            except Exception as exc:  # noqa: BLE001
                self.error(f"tâches : {exc}")
            time.sleep(20)

    def _run_probe(self, p):
        """Le port de qBittorrent d'un pote qui partage le réseau du serveur : simple connexion, sans rien envoyer."""
        try:
            ok = port_open(str(p["ip"]), int(p["port"]))
            self.server().probe_result(str(p["id"]), ok)
        except (ServerError, KeyError, TypeError, ValueError) as exc:
            self.log.info("test de port : %s", exc)

    def _run_job(self, job):
        event = self.history.add("seed", job.get("name"))
        try:
            state, detail, reason = self.seed(job)
        except Exception as exc:  # noqa: BLE001
            state, detail, reason = "failed", str(exc), None
        self.history.finish(event, state, detail)
        try:
            self.server().job_result(job["id"], state, detail, reason)
        except ServerError as exc:
            self.error(f"compte-rendu de tâche : {exc}")
        finally:
            self.jobs_running.discard(job["info_hash"])

    def _run_request(self, req):
        ident = f"TMDB {req['tmdb_id']}" if req.get("tmdb_id") else f"TVDB {req.get('tvdb_id')}"
        label = (req.get("title") or ident) + (f" ({req['year']})" if req.get("year") else "")
        if req.get("seasons"):
            label += " · " + ", ".join(f"S{n:02d}" for n in req["seasons"])
        rel = req.get("release")
        if rel:
            label = rel.get("name") or label
        event = self.history.add("download" if rel else "add", label)
        try:
            state, detail = "done", self.grab_release(req) if rel else self.add_title(req)
        except (arr.ArrError, seerr.SeerrError) as exc:
            state, detail = ("done", str(exc)) if "déjà demandé" in str(exc) else ("failed", str(exc))
        except Exception as exc:  # noqa: BLE001
            state, detail = "failed", str(exc)
        self.history.finish(event, state, detail)
        try:
            self.server().request_result(req["id"], state, detail)
        except ServerError as exc:
            self.error(f"compte-rendu d'ajout : {exc}")

    def _arr_for(self, req):
        """(client, name, id, profile, root) for this request."""
        c, movie = self.cfg(), req["kind"] == "movie"
        name, ident = ("radarr", req.get("tmdb_id")) if movie else ("sonarr", req.get("tvdb_id"))
        if not c[name]["enabled"]:
            raise arr.ArrError(f"{SERVICE_NAMES[name]} n'est pas configuré sur cet agent")
        if not ident:
            raise arr.ArrError("pas d'identifiant TMDB pour ce film" if movie else "pas d'identifiant TVDB pour cette série")
        a = c.get("adding") or {}
        return (arr.ArrClient(c[name]["url"], c[name]["api_key"]), name, ident,
                a.get(f"{name}_profile") or 0, a.get(f"{name}_root") or "")

    def grab_release(self, req):
        """« Télécharger cette release » : Radarr/Sonarr la télécharge lui-même, donc l'importe sans
        deviner. S'il ne la voit pas dans ses indexeurs, on la met dans sa catégorie qBittorrent."""
        rel = req["release"]
        if rel.get("gone"):
            raise arr.ArrError("cette release n'existe plus")
        client, name, ident, profile, root = self._arr_for(req)
        label, ih, q = SERVICE_NAMES[name], rel["info_hash"], self.qbit()
        if q.get(ih):
            return "déjà dans qBittorrent"
        why = "absente de ses indexeurs"
        try:
            if name == "radarr":
                sent = arr.grab_movie(client, ident, ih, profile, root)
            else:
                sent = arr.grab_episodes(client, ident, ih, rel.get("episodes") or {}, profile, root)
            if sent:
                return f"téléchargement lancé par {label}"
        except arr.GrabError as exc:  # titre introuvable ou ajout refusé : pas de secours, rien ne l'importerait
            why = str(exc)
        if q.get(ih):  # Radarr/Sonarr a répondu trop tard, mais l'a bien lancé
            return f"téléchargement lancé par {label}"
        category = arr.download_category(client, req["kind"], urlsplit(q.url).port)
        if not category:
            raise arr.ArrError(f"{label} n'a pas pu la prendre ({why}) et n'a pas de catégorie qBittorrent où la déposer")
        q.add_download(base64.b64decode(rel["torrent"]), category)
        q.wait_for(ih)
        return f"envoyée à qBittorrent, catégorie {category} : {label} l'importera à la fin ({why})"

    def add_title(self, req):
        """« Ajouter à mon Radarr/Sonarr » demandé depuis le site."""
        c = self.cfg()
        a = c.get("adding") or {}
        if a.get("via_seerr") and c["seerr"]["url"]:
            return seerr.Seerr(c["seerr"]["url"], c["seerr"]["api_key"]).request(
                req["kind"], req.get("tmdb_id"), req.get("seasons"))
        client, name, ident, profile, root = self._arr_for(req)
        if name == "radarr":
            return arr.add_movie(client, ident, profile, root)
        return arr.add_series(client, ident, req.get("seasons"), profile, root)

    def seed(self, job):
        """Returns (state, detail, reason). Never deletes or moves a file."""
        c = self.cfg()
        q = self.qbit(c)
        ih = job["info_hash"].lower()
        cat, tag = c["seeding"]["category"], c["seeding"]["tag"]
        tb = base64.b64decode(job["torrent"])
        info, _ = torrents.info_of(tb)

        present = q.get(ih)
        if present and _complete(present):
            q.force_start(ih)
            return "done", "déjà présent dans qBittorrent", None
        if present and present.get("category") == cat:
            # Reste d'un essai interrompu, posé sur un fichier de la bibliothèque : le démarrer
            # laisserait qBit « compléter », donc réécrire, ce fichier. On repart de zéro.
            q.delete(ih)
        elif present:  # téléchargement en cours du membre lui-même : on n'y touche pas
            return "failed", "téléchargement encore en cours chez ce membre", None

        item = self.catalog.get(job.get("local_id") or "")
        src = (self.state.source_for(ih) or job.get("source_hash") or "").lower()

        # Cas 1 : on a le torrent d'origine, complet, et c'est exactement la même disposition.
        if src:
            t = q.get(src)
            if t and t.get("progress", 0) >= 1:
                rebuilt = torrents.from_export(q.export(src))
                if rebuilt and torrents.info_hash(rebuilt) == ih:
                    q.add(tb, t["save_path"], cat, tag, skip_checking=True, stopped=False)
                    q.wait_for(ih)
                    q.unlimited_sharing(ih)
                    q.force_start(ih)
                    self.state.mark_seeded(ih, {"name": job.get("name"), "at": int(time.time()), "mode": "origine"})
                    return "done", "seed depuis le torrent d'origine", None

        # Cas 2 : torrent à un seul fichier → on le fait pointer sur notre fichier, et qBit vérifie.
        if not item:
            return "failed", "élément absent du catalogue local (resynchronisation en cours ?)", None
        path = item.get("_path") or ""
        if b"length" not in info or int(info[b"length"]) != int(item["size"]):
            return "failed", "disposition du torrent différente de notre fichier", "mismatch"
        if not os.path.isfile(path):
            return "failed", f"fichier introuvable : {path}", None

        savepath = self.map_path(os.path.dirname(path))
        q.add(tb, savepath, cat, tag, skip_checking=False, stopped=True)
        try:
            q.wait_for(ih)
            q.unlimited_sharing(ih)
            torrent_file = info[b"name"].decode("utf-8", "replace")
            real = os.path.basename(path)
            if torrent_file != real:
                q.rename_file(ih, torrent_file, real)
                time.sleep(1)
            q.recheck(ih)
            progress = self._wait_check(q, ih)
            # 100 % exactement, pas « presque » : au moindre bloc manquant, qBit le téléchargerait
            # chez un autre membre et l'écrirait dans le fichier de la bibliothèque.
            if not _complete(q.get(ih)):
                q.delete(ih)
                return "failed", f"vérification à {min(progress * 100, 99.99):.2f} % : fichier différent", "mismatch"
        except QbitError:
            try:
                q.delete(ih)
            except QbitError:
                pass
            raise
        q.start(ih)
        q.force_start(ih)
        self.state.mark_seeded(ih, {"name": job.get("name"), "at": int(time.time()), "mode": "fichier"})
        return "done", "seed depuis la bibliothèque", None

    @staticmethod
    def _wait_check(q, ih, timeout=3600):
        end = time.time() + timeout
        seen_checking = False
        start = time.time()
        while time.time() < end:
            t = q.get(ih)
            if not t:
                return 0.0
            if t["state"] in CHECKING:
                seen_checking = True
            elif seen_checking or time.time() - start > 15 or t.get("progress", 0) >= 1:
                return float(t.get("progress", 0))
            time.sleep(1)
        return float((q.get(ih) or {}).get("progress", 0))

    # ------------------------------------------------------------ cleanup
    def _cleanup_loop(self):
        while True:
            time.sleep(300)
            try:
                self.cleanup()
            except Exception as exc:  # noqa: BLE001
                self.error(f"nettoyage : {exc}")
            time.sleep(3300)

    def cleanup(self):
        c = self.cfg()
        q = self.qbit(c)
        idle = max(1, int(c["seeding"]["idle_days"] or 7)) * 86400
        mine = self.state.seeded()
        present = {t["hash"].lower(): t for t in q.info(tag=c["seeding"]["tag"])}
        now = time.time()
        removed = 0
        for ih, t in present.items():
            if ih not in mine:
                continue  # étiqueté potarr mais pas ajouté par cet agent : on n'y touche pas
            last = max(t.get("last_activity") or 0, t.get("added_on") or 0)
            broken = t.get("state") in ("missingFiles", "error")
            if broken or now - last > idle:
                q.delete(ih)  # deleteFiles=false, toujours
                self.history.add("remove", mine[ih].get("name") or t.get("name"), "done", "fichiers introuvables pour qBittorrent"
                                 if broken else f"aucun échange depuis {idle // 86400} j")
                self.state.unmark_seeded(ih)
                removed += 1
        for ih in list(mine):
            if ih not in present:
                self.state.unmark_seeded(ih)
        self.status["seeding"] = len([h for h in present if h in self.state.seeded()])
        return removed

    # ---------------------------------------------------------- heartbeat
    def check_services(self):
        c = self.cfg()
        res, errors = {}, {}
        for name in ("radarr", "sonarr"):
            if c[name]["enabled"]:
                try:
                    arr.ArrClient(c[name]["url"], c[name]["api_key"], timeout=10).status()
                    res[name] = True
                except arr.ArrError as exc:
                    res[name] = False
                    errors[name] = str(exc)
        try:
            self.qbit(c).version()
            res["qbittorrent"] = True
        except QbitError as exc:
            res["qbittorrent"] = False
            errors["qbittorrent"] = str(exc)
        for name, msg in errors.items():
            if self.status["service_errors"].get(name) != msg:  # une fois par panne, pas à chaque contrôle
                self.error(f"{SERVICE_NAMES[name]} : {msg}")
        self.status["services"] = res
        self.status["service_errors"] = errors
        self.status["services_at"] = int(time.time())
        return res

    def learn(self, reply):
        """Clé Torznab et 2FA telles que le serveur les connaît (absentes d'un serveur plus ancien)."""
        if isinstance(reply.get("totp"), bool):
            self.status["server_totp"] = reply["totp"]
        if isinstance(reply.get("port"), dict):
            self.status["port"] = reply["port"]
        tz, mine = reply.get("torznab") or {}, self.cfg()["server"]
        url, key = str(tz.get("url") or ""), str(tz.get("api_key") or "")
        if url and key and (url, key) != (mine["torznab_url"], mine["torznab_key"]):
            self.settings.update({"server": {"torznab_url": url, "torznab_key": key, "torznab_changed": True}})

    def _heartbeat_loop(self):
        while True:
            try:
                every = 55 if self.status["service_errors"] else 300  # en panne : on revérifie chaque minute
                if time.time() - self.status["services_at"] > every:
                    self.check_services()
                try:
                    seeding = len(self.qbit().info(tag=self.cfg()["seeding"]["tag"]))
                except QbitError:
                    seeding = 0
                try:
                    port = int(self.qbit().preferences().get("listen_port") or 0) or None
                except (QbitError, ValueError, TypeError, AttributeError):
                    port = self.last_port
                self.last_port = port
                self.status["seeding"] = seeding
                p = self.status["prepare"]
                reply = self.server().heartbeat({
                    "version": self.version, "agent_url": self.cfg().get("agent_url") or None,
                    "seerr_url": self.cfg()["seerr"]["url"] or "",
                    "radarr_url": browser_url(self.cfg(), "radarr"), "sonarr_url": browser_url(self.cfg(), "sonarr"),
                    "services": self.status["services"], "seeding": seeding, "port": port, "bad_folders": None if self.status["paths"] is None else len(self.status["paths"]),
                    "hashing": {"pending": p["queue"] + (1 if p["current"] else 0), "current": p["current"]},
                    "errors": [e["msg"] for e in list(self.status["errors"])[:5]],
                })
                self.status["server"] = True
                self.status["server_error"] = None
                self.learn(reply)
            except ServerError as exc:
                self.status["server"] = False
                self.status["server_error"] = str(exc)
            except Exception as exc:  # noqa: BLE001
                self.error(f"heartbeat : {exc}")
            time.sleep(60)

    version = "0.11.1"


def port_open(ip, port):
    """Adresses publiques seulement : le serveur ne doit pas pouvoir faire explorer ce réseau."""
    if not ipaddress.ip_address(ip).is_global or not 0 < port < 65536:
        return None
    for _ in range(2):
        try:
            socket.create_connection((ip, port), timeout=5).close()
            return True
        except (TimeoutError, ConnectionError):
            time.sleep(1)
        except OSError:
            return None
    return False


def _complete(t):
    return bool(t) and float(t.get("progress") or 0) >= 1 and int(t.get("amount_left") or 0) == 0


def _ts(value):
    from datetime import datetime  # noqa: PLC0415
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return 0
