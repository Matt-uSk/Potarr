"""Agent éteint ou qBittorrent en panne : la release ne compte plus comme source (sans réseau)."""
import base64, hashlib, os, re, shutil, sqlite3, sys, time
D = "/tmp/potarr-offline"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode, create_app
app = create_app(); web = app.test_client(); n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
SVC = {"qbittorrent": True, "radarr": True}
web.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://p.test"})
key = web.get("/api/account").get_json()["torznab"]["api_key"]
def member(name):
    code = web.post("/api/admin/invites", json={}).get_json()["code"]
    r = web.post("/api/agent/register", json={"invite": code, "username": name, "password": "motdepasse-" + name, "services": SVC}).get_json()
    return {"Authorization": "Bearer " + r["agent_token"]}
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
info = bencode.encode({"length": 1000, "name": "Film.mkv", "piece length": 16384, "pieces": hashlib.sha1(b"x").digest(), "private": 1, "source": "potarr"})
ih = hashlib.sha1(info).hexdigest()
film = [{"id": "m1", "kind": "movie", "title": "Film", "tmdb_id": 5, "release_name": "Film.2020", "size": 1000}]
bob, carl = member("bob"), member("carl")
web.post("/api/agent/catalog", headers=bob, json={"items": film})
r = web.put("/api/agent/torrents/m1", headers=bob, json={"info": base64.b64encode(info).decode()}); assert r.status_code == 200, r.data
seeders = lambda: int(re.search(r'name="seeders" value="(\d+)"', web.get(f"/torznab/api?t=movie&tmdbid=5&apikey={key}").text).group(1))
rel = lambda: web.get("/api/title?kind=movie&tmdb_id=5").get_json()["releases"][0]
away = lambda who, s: sql("UPDATE users SET agent_seen_at=? WHERE username=?", int(time.time()) - s, who)
ok(seeders() == 1 and rel()["online"], "agent en ligne : 1 source")
away("bob", 200); ok(seeders() == 1, "redémarrage de l'agent (3 min) : toujours compté")
away("bob", 400); ok(seeders() == 0 and not rel()["online"] and rel()["seen_at"], "agent éteint : 0 source, fiche hors ligne")
bid = sql("SELECT id FROM users WHERE username='bob'")[0][0]
app.swarms.update(ih, b"B" * 20, "1.2.3.4", 5000, 0, bid, "")
ok(seeders() == 0 and rel()["seeders"] == 0, "machine coupée mais encore connue du tracker : 0 source")
passkey = sql("SELECT passkey FROM users WHERE username='matt'")[0][0]
web.post("/api/agent/catalog", headers=carl, json={"items": film})
ok(seeders() == 1, "un autre pote en ligne a la même release : 1 source")
sql("DELETE FROM jobs")
q = "&".join([f"passkey={passkey}", "info_hash=" + "".join("%" + ih[i:i+2] for i in range(0, 40, 2)), "peer_id=" + "M" * 20, "port=6000", "left=500"])
web.get("/announce?" + q)
asked = [x[0] for x in sql("SELECT u.username FROM jobs j JOIN users u ON u.id=j.user_id ORDER BY j.id")]
ok(asked[0] == "carl", "source éteinte en plein téléchargement : le pote en ligne est sollicité en premier")
away("carl", 9999); web.get("/api/agent/jobs", headers=bob); ok(seeders() == 1, "l'agent revient : de nouveau 1 source")
web.post("/api/agent/heartbeat", headers=bob, json={"services": {"qbittorrent": False}}); ok(seeders() == 0, "agent en ligne mais qBittorrent en panne : 0 source")
web.post("/api/agent/heartbeat", headers=bob, json={"services": {"qbittorrent": True}}); ok(seeders() == 1, "qBittorrent revenu : 1 source")
print(f"\n{n} vérifications passées")
