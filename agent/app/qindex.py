"""Find, for a library file, the qBittorrent torrents that contain it.

With the usual hardlink layout (TRaSH: /data/torrents and /data/media on the
same volume), a file Radarr/Sonarr imported is the very same inode as the
file qBittorrent is seeding. Looking files up by inode finds the original
torrent even when the *arr history has no download id, and it finds season
packs: the episode is one file of a bigger torrent. Either way its piece
hashes can be reused, so nothing has to be hashed.
"""
import os
import threading
import time


class QbitIndex:
    def __init__(self):
        self.lock = threading.Lock()
        self.files = {}     # hash -> [(name, size)] ; le contenu d'un torrent ne change pas
        self.by_inode = {}  # (dev, ino) -> [candidat]
        self.built_at = 0
        self.torrents = 0
        self.error = None

    def refresh(self, q, to_agent_path, skip_category=None, skip_tag=None, budget=None):
        """Rebuild the inode map. `budget` limits new files() calls per run (first build of a big qBit)."""
        index, seen, calls = {}, set(), 0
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
                    self.files[h] = [(f["name"], int(f["size"])) for f in q.files(h)]
                except Exception:  # noqa: BLE001 — un torrent illisible ne bloque pas les autres
                    continue
                calls += 1
            flist = self.files[h]
            total = sum(s for _, s in flist)
            save = (t.get("save_path") or "").rstrip("/")
            for name, size in flist:
                path = to_agent_path(f"{save}/{name}")
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                if st.st_size != size:
                    continue
                index.setdefault((st.st_dev, st.st_ino), []).append({
                    "hash": h, "name": t.get("name") or "", "nfiles": len(flist), "total": total,
                    "save_path": t.get("save_path"), "file": name,
                })
        for h in list(self.files):
            if h not in seen:
                del self.files[h]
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
