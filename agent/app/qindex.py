"""Find, for a library file, the qBittorrent torrents that contain it.

With the usual hardlink layout (TRaSH: /data/torrents and /data/media on the
same volume), a file Radarr/Sonarr imported is the very same inode as the
file qBittorrent is seeding. Looking files up by inode finds the original
torrent even when the *arr history has no download id, and it finds season
packs: the episode is one file of a bigger torrent. Either way its piece
hashes can be reused, so nothing has to be hashed.
"""
import json
import os
import threading
import time


STALE = 24 * 3600  # fichiers introuvables : on redemande la liste à qBit au plus une fois par jour


class QbitIndex:
    def __init__(self, cache=None):
        self.cache = cache  # évite de redemander des milliers de listes à qBit à chaque redémarrage
        self.lock = threading.Lock()
        self.files = {}     # hash -> {"at": date, "files": [[name, size]]}
        self.by_inode = {}  # (dev, ino) -> [candidat]
        self.built_at = 0
        self.torrents = 0
        self.error = None
        try:
            with open(cache, encoding="utf-8") as fh:
                data = json.load(fh)
            self.files = {h: v for h, v in data.items() if isinstance(v, dict) and isinstance(v.get("files"), list)}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def _save(self):
        if not self.cache:
            return
        try:
            with open(self.cache + ".tmp", "w", encoding="utf-8") as fh:
                json.dump(self.files, fh, ensure_ascii=False)
            os.replace(self.cache + ".tmp", self.cache)
        except OSError:
            pass

    def refresh(self, q, to_agent_path, skip_category=None, skip_tag=None, budget=None):
        """Rebuild the inode map. `budget` limits new files() calls per run (first build of a big qBit)."""
        index, seen, calls, failed = {}, set(), 0, 0
        for t in q.info():
            h = (t.get("hash") or "").lower()
            if not h or float(t.get("progress") or 0) < 1:
                continue
            tags = {x.strip() for x in (t.get("tags") or "").split(",")}
            if (skip_category and t.get("category") == skip_category) or (skip_tag and skip_tag in tags):
                continue  # nos propres torrents potarr
            seen.add(h)
            if h not in self.files:
                if budget is not None and calls >= budget:
                    continue
                try:
                    self.files[h] = {"at": time.time(), "files": [[f["name"], int(f["size"])] for f in q.files(h)]}
                except Exception:  # noqa: BLE001 — un torrent illisible ne bloque pas les autres
                    failed += 1
                    if failed >= 3:  # qBit ne répond plus : inutile d'insister sur des milliers de torrents
                        self._save()
                        raise
                    continue
                failed = 0
                calls += 1
                if calls % 200 == 0:
                    self._save()
                time.sleep(0.02)  # laisse l'interface de qBit respirer
            flist = self.files[h]["files"]
            found = False
            total = sum(s for _, s in flist)
            save = (t.get("save_path") or "").rstrip("/")
            for name, size in flist:
                path = to_agent_path(f"{save}/{name}")
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                found = True
                if st.st_size != size:
                    continue
                index.setdefault((st.st_dev, st.st_ino), []).append({
                    "hash": h, "name": t.get("name") or "", "nfiles": len(flist), "total": total,
                    "save_path": t.get("save_path"), "file": name,
                })
            if not found and time.time() - self.files[h]["at"] > STALE:
                del self.files[h]  # fichiers renommés ou déplacés : relu au prochain passage
        for h in list(self.files):
            if h not in seen:
                del self.files[h]
        self._save()
        with self.lock:
            self.by_inode = index
            self.built_at = int(time.time())
            self.torrents = len(seen)
        return calls

    def lookup(self, path):
        try:
            st = os.stat(path)
        except OSError:
            return []
        with self.lock:
            return list(self.by_inode.get((st.st_dev, st.st_ino), []))
