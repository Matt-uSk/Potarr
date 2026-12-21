"""Validation of the `info` dictionaries agents upload, and building the
personalised .torrent each member downloads."""
import hashlib

from . import bencode

SOURCE_TAG = b"potarr"


class TorrentError(ValueError):
    pass


def info_hash(info_raw: bytes) -> str:
    return hashlib.sha1(info_raw).hexdigest()


def _safe_component(part):
    """A member's torrent must never name a path outside its own folder."""
    if (not isinstance(part, bytes) or part in (b"", b".", b"..") or b"/" in part or b"\\" in part
            or any(c < 32 or c == 127 for c in part)):
        raise TorrentError("nom de fichier interdit dans le torrent")


def validate_info(info_raw: bytes) -> dict:
    """Return a summary of a bencoded `info` dict, or raise TorrentError.

    Required: v1 layout, private=1, source=potarr. These two flags are what
    make the swarm independent from any other tracker and keep DHT/PEX off.
    """
    try:
        info = bencode.decode(info_raw)
    except bencode.BencodeError as exc:
        raise TorrentError(f"info illisible : {exc}") from exc
    if not isinstance(info, dict):
        raise TorrentError("info n'est pas un dictionnaire")
    if bencode.encode({k: v for k, v in info.items() if k != b"__info_raw__"}) != info_raw:
        raise TorrentError("info non canonique (clés non triées ou encodage inhabituel)")
    if info.get(b"private") != 1:
        raise TorrentError("le torrent doit être privé (private=1)")
    if info.get(b"source") != SOURCE_TAG:
        raise TorrentError("le champ source doit valoir « potarr »")
    if b"pieces" not in info or b"piece length" not in info or b"name" not in info:
        raise TorrentError("info incomplet (pieces, piece length ou name manquant)")
    if b"meta version" in info and info[b"meta version"] != 1:
        raise TorrentError("seuls les torrents v1 sont acceptés pour l'instant")
    pieces = info[b"pieces"]
    plen = info[b"piece length"]
    if not isinstance(pieces, bytes) or len(pieces) % 20 or not isinstance(plen, int) or plen <= 0:
        raise TorrentError("pieces ou piece length invalide")

    _safe_component(info[b"name"])
    if b"files" in info:
        files = info[b"files"]
        if not isinstance(files, list) or not files or not all(isinstance(f, dict) for f in files):
            raise TorrentError("liste de fichiers invalide")
        for f in files:
            path = f.get(b"path")
            if not isinstance(path, list) or not path:
                raise TorrentError("chemin de fichier invalide")
            for part in path:
                _safe_component(part)
        lengths = [f.get(b"length") for f in files]
    else:
        lengths = [info.get(b"length")]
    if any(not isinstance(n, int) or n < 0 for n in lengths):
        raise TorrentError("taille de fichier invalide")
    total, nfiles = sum(lengths), len(lengths)
    expected = -(-total // plen) if total else 0
    if expected != len(pieces) // 20:
        raise TorrentError("le nombre de pièces ne correspond pas à la taille")
    try:
        name = info[b"name"].decode("utf-8")
    except UnicodeDecodeError:
        name = info[b"name"].decode("latin-1")
    return {"info_hash": info_hash(info_raw), "name": name, "size": total, "files": nfiles, "lengths": set(lengths)}


def build_torrent(info_raw: bytes, announce: str, comment: str = "") -> bytes:
    """Wrap the stored info dict in a per-member .torrent. The raw bytes are
    spliced in verbatim so the info-hash can never drift."""
    head = {"announce": announce, "created by": "potarr"}
    if comment:
        head["comment"] = comment
    body = bencode.encode(head)
    # body = d ... e ; insert "4:info<raw>" at the right sorted position
    entries = []
    for k, v in sorted(head.items()):
        entries.append((k.encode(), bencode.encode(k) + bencode.encode(v)))
    entries.append((b"info", bencode.encode("info") + info_raw))
    entries.sort(key=lambda kv: kv[0])
    del body
    return b"d" + b"".join(e for _, e in entries) + b"e"
