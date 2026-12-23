"""Private BitTorrent tracker (HTTP announce/scrape, BEP-3/23/7).

Peers live in memory: a restart empties the swarms and clients repopulate
them at their next announce. That is why gunicorn must run one worker.
"""
import ipaddress
import socket
import struct
import threading
import time
from urllib.parse import parse_qs

from flask import Blueprint, Response, current_app, request

from . import bencode, core, db, history

bp = Blueprint("tracker", __name__)

INTERVAL = 1800
MIN_INTERVAL = 300
PEER_TTL = INTERVAL * 2 + 300
NUMWANT_MAX = 80


class Swarms:
    def __init__(self):
        self.lock = threading.Lock()
        # info_hash(hex) -> {peer_id(bytes): {ip, port, left, user_id, seen}}
        self.swarms = {}

    def update(self, ih, peer_id, ip, port, left, user_id, event, uploaded=0):
        """Returns this peer's previous announce, or None."""
        now = time.time()
        with self.lock:
            swarm = self.swarms.setdefault(ih, {})
            before = swarm.get(peer_id)
            if event == "stopped":
                swarm.pop(peer_id, None)
            else:
                swarm[peer_id] = {"ip": ip, "port": port, "left": left, "user_id": user_id, "seen": now,
                                  "uploaded": uploaded}
            if not swarm:
                self.swarms.pop(ih, None)
        return before if before and before["user_id"] == user_id else None

    def peers(self, ih, exclude_peer, want, exclude_banned):
        now = time.time()
        with self.lock:
            swarm = self.swarms.get(ih, {})
            for pid in [p for p, v in swarm.items() if now - v["seen"] > PEER_TTL]:
                swarm.pop(pid, None)
            out = [v for p, v in swarm.items() if p != exclude_peer and v["user_id"] not in exclude_banned]
            seeders = sum(1 for v in swarm.values() if v["left"] == 0)
            leechers = len(swarm) - seeders
        out.sort(key=lambda v: (v["left"] != 0, -v["seen"]))  # seeders d'abord
        return out[:want], seeders, leechers

    def counts(self, ih):
        now = time.time()
        with self.lock:
            swarm = self.swarms.get(ih, {})
            live = [v for v in swarm.values() if now - v["seen"] <= PEER_TTL]
        seeders = sum(1 for v in live if v["left"] == 0)
        return seeders, len(live) - seeders

    def seeding_users(self, ih):
        now = time.time()
        with self.lock:
            return {v["user_id"] for v in self.swarms.get(ih, {}).values()
                    if v["left"] == 0 and now - v["seen"] <= PEER_TTL}

    def drop_user(self, user_id):
        with self.lock:
            for ih in list(self.swarms):
                swarm = self.swarms[ih]
                for pid in [p for p, v in swarm.items() if v["user_id"] == user_id]:
                    swarm.pop(pid, None)
                if not swarm:
                    self.swarms.pop(ih, None)

    def stats(self):
        """Vue d'ensemble. Un client coupé net ne prévient pas : on écarte ici ceux qui n'annoncent plus."""
        now = time.time()
        with self.lock:
            for ih in list(self.swarms):
                swarm = self.swarms[ih]
                for pid in [p for p, v in swarm.items() if now - v["seen"] > PEER_TTL]:
                    del swarm[pid]
                if not swarm:
                    del self.swarms[ih]
            live = [(ih, v) for ih, swarm in self.swarms.items() for v in swarm.values()]
        # Par membre, pas par connexion : un client relancé change d'identifiant et compterait deux fois.
        return {"swarms": len({ih for ih, _ in live}), "users": len({v["user_id"] for _, v in live}),
                "downloads": len({(ih, v["user_id"]) for ih, v in live if v["left"] > 0})}


def _is_lan(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def _localize(peers, requester_ip, wan_ip):
    """Un pair qui annonce depuis le réseau local du serveur (ton propre qBit)
    n'est joignable de l'extérieur que par l'IP publique de ce réseau.
    Entre machines du même réseau, on garde l'adresse locale."""
    if _is_lan(requester_ip):
        return peers
    out, seen = [], set()
    for p in peers:
        if _is_lan(p["ip"]):
            if not wan_ip:
                continue
            p = {**p, "ip": wan_ip}
        key = (p["ip"], p["port"])
        if key not in seen:  # deux pairs locaux sur le même port = une seule adresse vue d'Internet
            seen.add(key)
            out.append(p)
    return out


def _fail(reason):
    return Response(bencode.encode({"failure reason": reason}), mimetype="text/plain")


def _raw_args():
    """Flask decodes percent-escapes as UTF-8, which mangles the binary
    info_hash/peer_id. Re-parse the query string as latin-1 bytes."""
    qs = request.query_string.decode("latin-1")
    parsed = parse_qs(qs, keep_blank_values=True, encoding="latin-1")
    return {k: [v.encode("latin-1") for v in vals] for k, vals in parsed.items()}


def _compact(peers):
    v4, v6 = [], []
    for p in peers:
        try:
            addr = ipaddress.ip_address(p["ip"])
        except ValueError:
            continue
        if isinstance(addr, ipaddress.IPv4Address):
            v4.append(socket.inet_aton(str(addr)) + struct.pack(">H", p["port"]))
        elif addr.ipv4_mapped:
            v4.append(socket.inet_aton(str(addr.ipv4_mapped)) + struct.pack(">H", p["port"]))
        else:
            v6.append(addr.packed + struct.pack(">H", p["port"]))
    return b"".join(v4), b"".join(v6)


def _passkey_from_query():
    vals = _raw_args().get("passkey") or [b""]
    return vals[0].decode("latin-1")


# Forme canonique : /announce?passkey=… — la seule que libtorrent (donc
# qBittorrent) accepte vers un tracker en localhost (protection anti-SSRF).
@bp.get("/announce")
@bp.get("/<passkey>/announce")
def announce(passkey=None):
    passkey = passkey or _passkey_from_query()
    conn = db.get()
    user = conn.execute(
        "SELECT id, banned FROM users WHERE passkey=?", (passkey,)
    ).fetchone()
    if not user:
        return _fail("Passkey inconnue")
    if user["banned"]:
        return _fail("Compte suspendu")

    args = _raw_args()
    try:
        ih_raw = args["info_hash"][0]
        peer_id = args["peer_id"][0]
        port = int(args["port"][0])
        left = int(args.get("left", [b"0"])[0])
    except (KeyError, ValueError, IndexError):
        return _fail("Requête d'announce invalide")
    if len(ih_raw) != 20 or len(peer_id) != 20 or not (0 < port < 65536):
        return _fail("info_hash, peer_id ou port invalide")
    ih = ih_raw.hex()
    torrent = conn.execute("SELECT id, name, size FROM torrents WHERE info_hash=?", (ih,)).fetchone()
    if not torrent:
        return _fail("Torrent non enregistré sur ce tracker")

    event = args.get("event", [b""])[0].decode("latin-1")
    try:
        numwant = min(NUMWANT_MAX, max(0, int(args.get("numwant", [b"50"])[0])))
    except ValueError:
        numwant = 50

    if event != "stopped":
        current_app.ports.announce(user["id"], request.remote_addr, port)
    swarms = current_app.swarms
    uploaded = history.number(args.get("uploaded", [b"0"])[0])
    before = swarms.update(ih, peer_id, request.remote_addr, port, left, user["id"], event, uploaded)
    try:
        history.record(conn, ih, torrent["name"], torrent["size"], user["id"], max(0, left), event, uploaded, before,
                       swarms.seeding_users(ih))
    except Exception:  # noqa: BLE001 — l'historique ne doit jamais empêcher un échange
        current_app.logger.exception("historique")

    banned = {r["id"] for r in conn.execute("SELECT id FROM users WHERE banned=1")}
    peers, seeders, leechers = swarms.peers(ih, peer_id, numwant, banned)

    # Un téléchargeur sans source joignable : on réveille les agents qui ont le fichier.
    # Couvre les grabs RSS automatiques et les seeds retirés entre-temps.
    if left > 0 and event != "stopped" and not (swarms.seeding_users(ih) & core.online_ids(conn)):
        core.request_seed(conn, swarms, torrent["id"], ih, user["id"])

    peers = _localize(peers, request.remote_addr, current_app.wan_ip())
    v4, v6 = _compact(peers)
    resp = {"interval": INTERVAL, "min interval": MIN_INTERVAL,
            "complete": seeders, "incomplete": leechers, "peers": v4}
    if v6:
        resp["peers6"] = v6
    return Response(bencode.encode(resp), mimetype="text/plain")


@bp.get("/scrape")
@bp.get("/<passkey>/scrape")
def scrape(passkey=None):
    passkey = passkey or _passkey_from_query()
    conn = db.get()
    user = conn.execute("SELECT banned FROM users WHERE passkey=?", (passkey,)).fetchone()
    if not user or user["banned"]:
        return _fail("Passkey inconnue")
    files = {}
    for ih_raw in _raw_args().get("info_hash", []):
        if len(ih_raw) != 20:
            continue
        s, l = current_app.swarms.counts(ih_raw.hex())
        files[ih_raw] = {"complete": s, "incomplete": l, "downloaded": 0}
    return Response(bencode.encode({"files": files}), mimetype="text/plain")
