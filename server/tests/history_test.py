"""Historique des échanges : annonces, reprise, partage entre sources, vie privée, purge (sans réseau)."""
import base64, concurrent.futures as cf, os, shutil, sqlite3, sys, time
D = "/tmp/potarr-history"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode, create_app, history
import hashlib
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
app = create_app(); web = app.test_client(); SIZE = 100 * 16384
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); c.execute("PRAGMA foreign_keys=ON"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
web.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://p.test"})
S = {"matt": web}; H = {}
for name in ("bob", "carl", "dora"):
    code = web.post("/api/admin/invites", json={}).get_json()["code"]
    r = web.post("/api/agent/register", json={"invite": code, "username": name, "password": "motdepasse-" + name, "services": {"qbittorrent": True, "radarr": True}}).get_json()
    H[name] = {"Authorization": "Bearer " + r["agent_token"]}; S[name] = app.test_client(); S[name].post("/api/login", json={"username": name, "password": "motdepasse-" + name})
PK = dict(sql("SELECT username, passkey FROM users")); UID = dict(sql("SELECT username, id FROM users"))
info = bencode.encode({"length": SIZE, "name": "Film.mkv", "piece length": 16384, "pieces": os.urandom(2000), "private": 1, "source": "potarr"}); ih = hashlib.sha1(info).hexdigest()
for name in ("bob", "carl"):
    web.post("/api/agent/catalog", headers=H[name], json={"items": [{"id": "m1", "kind": "movie", "title": "Film", "tmdb_id": 5, "release_name": "Film.2020", "size": SIZE}]})
r = web.put("/api/agent/torrents/m1", headers=H["bob"], json={"info": base64.b64encode(info).decode()}); assert r.status_code == 200, r.data
def say(who, left, event="", up=0, port=5000):
    q = "&".join([f"passkey={PK[who]}", "info_hash=" + "".join("%" + ih[i:i+2] for i in range(0, 40, 2)), "peer_id=" + (who * 20)[:20], f"port={port}", f"left={left}", f"uploaded={up}"] + ([f"event={event}"] if event else []))
    r = app.test_client().get("/announce?" + q); assert b"failure" not in r.data, r.data
def see(who, view="transfers", **k): return S[who].get(f"/api/activity/{view}", query_string=k).get_json()
def older(sec): sql("UPDATE transfers SET started_at=started_at-?, updated_at=updated_at-?", sec, sec)

say("bob", 0, "started"); ok(see("matt")["total"] == 0, "un simple seed n'est pas un transfert")
say("matt", SIZE, "started"); say("matt", SIZE // 2)
x = see("matt")["items"]; ok(len(x) == 1 and x[0]["state"] == "active" and x[0]["progress"] == .5 and x[0]["from"][0]["who"] == "bob", "en cours : 50 %, chez bob")
older(100); say("matt", 0, "completed"); x = see("matt")["items"][0]
ok(x["state"] == "done" and abs(x["speed"] - SIZE / 100) < SIZE / 100 * .1 and x["finished_at"] - x["started_at"] >= 100, "terminé : durée et vitesse moyenne")
say("bob", 0, up=SIZE); x = see("matt")["items"][0]; ok(x["from"] == [{"who": "bob", "sent": SIZE, "shared": False}], "bob dit après coup combien il a envoyé")
say("matt", 0); say("bob", 0, up=SIZE); ok(see("matt")["total"] == 1, "les annonces suivantes n'ajoutent rien")
say("bob", 0, up=50 * SIZE); ok(see("matt")["items"][0]["from"][0]["sent"] == SIZE, "chiffre exagéré par un client : plafonné à la taille du fichier")

say("dora", SIZE, "started"); say("dora", SIZE // 4, "stopped"); x = see("dora")["items"][0]; ok(x["state"] == "stopped" and x["progress"] == .75, "arrêté à 75 %")
say("dora", SIZE // 4, "started"); ok(see("dora")["total"] == 1 and see("dora")["items"][0]["state"] == "active", "repris : même ligne")
sql("UPDATE transfers SET updated_at=updated_at-8000 WHERE state='active'"); ok(see("dora")["items"][0]["state"] == "silent" and see("dora", state="failed")["total"] == 1 and see("dora", state="active")["total"] == 0, "plus d'annonce depuis 2 h : sans nouvelles")
say("dora", 0, ""); x = see("dora")["items"][0]; ok(x["state"] == "done" and x["speed"] is None, "fin apprise en retard : pas de vitesse inventée")

ok(see("matt", mine=1)["total"] == 2, "matt seedait aussi : source possible tant que personne ne déclare d'envoi")
say("bob", 0, up=51 * SIZE); ok(see("matt", mine=1)["total"] == 1, "bob déclare l'envoi : matt n'est plus dans la ligne de dora")
ok(see("carl")["total"] == 0, "carl n'a rien échangé : il ne voit rien")
ok(see("bob")["total"] == 2 and all([s["who"] for s in i["from"]] == ["bob"] for i in see("bob")["items"]), "bob voit qui a pris chez lui")
ok(see("dora")["total"] == 1 and see("matt", mine=1)["total"] == 1 and see("matt")["total"] == 2, "dora ne voit que le sien ; l'admin voit tout, ou seulement lui")
ok(app.test_client().get("/api/activity/transfers").status_code == 401 and S["bob"].get("/api/activity/x").status_code == 404, "visiteur refusé")
sql("DELETE FROM transfers"); app.swarms.swarms.clear()
say("bob", 0, "started"); say("carl", 0, "started"); say("matt", SIZE, "started"); say("dora", SIZE, "started")
say("bob", 0, up=SIZE); f = {i["who"]: i["from"] for i in see("matt")["items"]}
ok(f["matt"] == [{"who": "bob", "sent": SIZE // 2, "shared": True}] == f["dora"], "deux preneurs à la fois : part égale, signalée approximative")
ok(see("carl")["total"] == 0, "carl seedait sans rien envoyer : il ne voit rien")
say("carl", 0, up=1000); ok([s["who"] for s in see("carl")["items"][0]["from"]] == ["carl"], "carl ne voit pas les autres sources d'un transfert qui n'est pas le sien")
app.swarms.swarms.clear(); say("carl", 0, up=9 * SIZE); ok(max(s["sent"] for i in see("matt")["items"] for s in i["from"] if s["who"] == "carl") == 500, "serveur redémarré : le cumul d'avant n'est pas compté comme un nouvel envoi")
sql("DELETE FROM transfers")
with cf.ThreadPoolExecutor(8) as ex: list(ex.map(lambda _: say("dora", SIZE), range(16)))
ok(see("matt")["total"] == 1, "16 annonces simultanées : une seule ligne")
for bad in ("abc", "-5", "9" * 40, ""): say("dora", 5, up=bad)
ok(True, "compteurs malformés : l'échange n'est pas gêné")
sql("DROP TABLE transfer_sources"); say("dora", 4); ok(True, "historique en panne : le tracker répond quand même")

u = UID["bob"]; now = int(time.time()); old = now - 91 * 86400
sql("DELETE FROM transfers"); sql("DELETE FROM requests"); sql("DELETE FROM jobs"); tid = sql("SELECT id FROM torrents")[0][0]
for st, at in (("done", old), ("failed", old), ("queued", old), ("done", now)):
    sql("INSERT INTO requests(user_id,kind,title,state,detail,created_at,updated_at) VALUES(?,?,?,?,?,?,?)", u, "movie", "T" + st, st, "déjà dans Radarr : recherche lancée", at, at)
    sql("INSERT INTO jobs(torrent_id,user_id,requested_by,state,created_at,updated_at) VALUES(?,?,?,?,?,?)", tid, u, UID["dora"], st, at, at)
sql("INSERT INTO transfers(info_hash,name,size,user_id,state,first_left,left_bytes,started_at,updated_at) VALUES('a','vieux',1,?,'done',1,0,?,?),('b','récent',1,?,'done',1,0,?,?)", u, old, old, u, now, now)
with app.app_context(): history.purge(history.db.get(), force=True)
ok([r[0] for r in sql("SELECT name FROM transfers")] == ["récent"] and all(sorted(r[0] for r in sql(f"SELECT state FROM {t}")) == ["done", "queued"] for t in ("requests", "jobs")), "plus de 90 jours : effacé, sauf ce qui attend encore un pote")
ok(see("bob", "requests")["total"] == 2 and see("dora", "requests")["total"] == 0 and see("dora", "seeds")["total"] == 2 and see("carl", "seeds")["total"] == 0, "demandes et seeds : chacun les siens")
for i in range(120): sql("INSERT INTO requests(user_id,kind,title,state,created_at,updated_at) VALUES(?,?,?,?,?,?)", u, "movie", f"P{i}", "done", now + i, now)
d = see("bob", "requests", page=3); ok(d["pages"] == 3 and len(d["items"]) == 22 and len(see("bob", "requests")["items"]) == 50 and see("bob", "requests", page="x' OR 1")["page"] == 1, "pages de 50, page invalide ignorée")
print(f"\n{n} vérifications passées")
