import os
"""Matt's qBit sits on the server's LAN; Bobby downloads from the Internet."""
import sys, urllib.parse, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode
BASE = "http://127.0.0.1:7676"
adm = requests.Session(); adm.post(f"{BASE}/api/login", json={"username": "matt", "password": "motdepasse-matt"})
ih = adm.get(f"{BASE}/api/title", params={"kind": "movie", "tmdb_id": 438631}).json()
import sqlite3
conn = sqlite3.connect("/tmp/pcfg/potarr.db"); conn.row_factory = sqlite3.Row
IH = conn.execute("SELECT info_hash FROM torrents LIMIT 1").fetchone()[0]
pk = {r["username"]: r["passkey"] for r in conn.execute("SELECT username, passkey FROM users")}

def announce(who, peer, port, left, ip):
    q = urllib.parse.urlencode({"passkey": pk[who], "info_hash": bytes.fromhex(IH), "peer_id": peer, "port": port, "left": left})
    r = requests.get(f"{BASE}/announce?{q}", headers={"X-Forwarded-For": ip})
    peers = bencode.decode(r.content).get(b"peers", b"")
    return [".".join(str(b) for b in peers[i:i+4]) + f":{int.from_bytes(peers[i+4:i+6], 'big')}" for i in range(0, len(peers), 6)]

def ok(c, l):
    print(("  ✓ " if c else "ÉCHEC : ") + l)
    if not c: sys.exit(1)

adm.post(f"{BASE}/api/admin/settings", json={"wan_ip": ""})
announce("matt", b"-qB5230-matt-seeding", 6881, 0, "192.168.0.50")
seen = announce("bobby", b"-qB5230-bobby-leeche", 51413, 1000, "85.195.10.20")
print("    vu :", seen); ok(all(not p.startswith(("192.168.", "127.")) for p in seen), "sans IP publique connue, l'adresse locale de matt n'est pas envoyée à bobby")
adm.post(f"{BASE}/api/admin/settings", json={"wan_ip": "85.218.40.7"})
seen = announce("bobby", b"-qB5230-bobby-leeche", 51413, 1000, "85.195.10.20")
ok(seen == ["85.218.40.7:6881"], f"bobby (Internet) reçoit matt sous l'IP publique : {seen}")
seen = announce("carl", b"-qB5230-carl-sur-lan", 40000, 1000, "192.168.0.77")
ok("192.168.0.50:6881" in seen and "85.195.10.20:51413" in seen, f"un pair du même réseau reçoit l'adresse locale : {seen}")
ok(adm.post(f"{BASE}/api/admin/settings", json={"wan_ip": "pas-une-ip"}).status_code == 400, "IP publique invalide refusée")
ok(b"<item>" not in requests.get(f"{BASE}/torznab/api", params={"t": "search", "limit": "abc", "apikey": "x"}).content, "limit non numérique : pas d'erreur 500")
