"""Building the potarr `info` dictionaries.

Two ways, same result:
- from_export: the file is still in qBittorrent. Reuse its info dict and
  its piece hashes, add source=potarr and private=1 → new info-hash,
  independent swarm, nothing recomputed.
- hash_file: the file left qBittorrent. Hash it, as a single-file torrent
  named after the original release.
"""
import hashlib
import os
import time

from . import bencode

SOURCE = b"potarr"
V2_KEYS = (b"meta version", b"file tree")


class TorrentBuildError(Exception):
    pass


def total_size(info):
    if b"files" in info:
        return sum(int(f.get(b"length", 0)) for f in info[b"files"])
    return int(info.get(b"length", 0))


def file_lengths(info):
    if b"files" in info:
        return [int(f.get(b"length", 0)) for f in info[b"files"]]
    return [int(info.get(b"length", 0))]


def from_export(torrent_bytes):
    """qBit export → potarr info bytes, or None if it can't be reused."""
    meta = bencode.decode(torrent_bytes)
    info = {k: v for k, v in meta[b"info"].items()}
    if b"pieces" not in info:
        return None  # torrent v2 pur : pas de couche v1 à réutiliser
    for k in V2_KEYS:  # torrent hybride : on garde la couche v1
        info.pop(k, None)
    info[b"private"] = 1
    info[b"source"] = SOURCE  # déjà potarr : inchangé, même info-hash
    return bencode.encode(info)


def piece_length(size):
    """Deterministic: two members hashing the same file get the same torrent."""
    k = 18  # 256 Kio
    while k < 24 and size / (1 << k) > 2000:  # au plus 16 Mio, ~2000 pièces
        k += 1
    return 1 << k


def safe_name(name):
    name = (name or "").replace("/", "_").replace("\\", "_").strip().strip(".")
    return name[:220] or "potarr"


def torrent_name(release_name, path):
    ext = os.path.splitext(path)[1]
    return safe_name(release_name) + ext


def hash_file(path, name, max_mbps=0, cancel=None, progress=None):
    size = os.path.getsize(path)
    if size <= 0:
        raise TorrentBuildError("fichier vide")
    plen = piece_length(size)
    pieces = []
    done = 0
    budget = max_mbps * 1024 * 1024 if max_mbps else 0
    t0 = time.monotonic()
    buf = bytearray(plen)
    view = memoryview(buf)
    with open(path, "rb", buffering=0) as fh:
        while True:
            if cancel is not None and cancel.is_set():
                raise TorrentBuildError("annulé")
            n = 0
            while n < plen:
                got = fh.readinto(view[n:])
                if not got:
                    break
                n += got
            if not n:
                break
            pieces.append(hashlib.sha1(view[:n]).digest())
            done += n
            if progress:
                progress(done, size)
            if budget:  # limite de débit, pour ne pas étouffer Plex sur des disques mécaniques
                ahead = done / budget - (time.monotonic() - t0)
                if ahead > 0:
                    time.sleep(ahead)
            if n < plen:
                break
    if done != size:
        raise TorrentBuildError("le fichier a changé pendant le hachage")
    return bencode.encode({
        "name": name, "length": size, "piece length": plen, "pieces": b"".join(pieces),
        "private": 1, "source": SOURCE,
    })


def info_hash(info_raw):
    return hashlib.sha1(info_raw).hexdigest()


def info_of(torrent_bytes):
    meta = bencode.decode(torrent_bytes)
    return bencode.decode(meta[b"__info_raw__"]), meta[b"__info_raw__"]
