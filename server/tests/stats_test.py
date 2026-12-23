"""Page Stats : chiffres du groupe, classement, vie privée (sans réseau)."""
import os, shutil, sqlite3, sys, time
D = "/tmp/potarr-stats"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app
n = 0
def ok(c, l, i=""):
    global n
    if not c: print("ÉCHEC :", l, i); sys.exit(1)
    n += 1; print("  ✓", l)
app = create_app(); web = app.test_client()
def sql(q, *a):
    c = sqlite3.connect(D + "/potarr.db"); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r
web.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://p.test"})
ok(app.test_client().get("/api/stats").status_code == 401, "visiteur refusé")
d = web.get("/api/stats").get_json(); ok(d["members"] == [] and d["library"] == {"films": 0, "series": 0, "episodes": 0, "files": 0, "size": 0}, "serveur vide", d)
H, S = {}, {}
for name in ("bob", "carl"):
    code = web.post("/api/admin/invites", json={}).get_json()["code"]
    H[name] = {"Authorization": "Bearer " + web.post("/api/agent/register", json={"invite": code, "username": name, "password": "motdepasse-" + name, "services": {"qbittorrent": True, "radarr": True}}).get_json()["agent_token"]}
    S[name] = app.test_client(); S[name].post("/api/login", json={"username": name, "password": "motdepasse-" + name})
mov = lambda i, tm, rel, size: {"id": i, "kind": "movie", "title": "F", "tmdb_id": tm, "release_name": rel, "size": size}
ep = lambda i, eps, rel, size: {"id": i, "kind": "episode", "title": "S", "tvdb_id": 9, "season": 1, "episodes": eps, "release_name": rel, "size": size}
web.post("/api/agent/catalog", headers=H["bob"], json={"items": [mov("1", 1, "A", 100), mov("2", 2, "B", 50), mov("3", 2, "B.4K", 70), ep("4", [1, 2], "S01E01E02", 10), ep("5", [2], "S01E02", 5)]})
web.post("/api/agent/catalog", headers=H["carl"], json={"items": [mov("1", 1, "A", 100), ep("2", [2], "S01E02.X", 7), ep("3", [3], "S01E03", 8)]})
d = S["carl"].get("/api/stats").get_json(); l = d["library"]
ok(l == {"films": 2, "series": 1, "episodes": 3, "files": 7, "size": 250}, "titres et releases communs comptés une fois", l)
m = {x["who"]: x for x in d["members"]}
ok(m["bob"]["size"] == 235 and m["bob"]["films"] == 2 and m["bob"]["episodes"] == 2 and m["carl"]["size"] == 115 and m["carl"]["me"] and not m["bob"]["me"], "chiffres par membre", m)
ok("matt" not in m and m["bob"]["online"], "un compte sans agent n'est pas classé")
uid = dict(sql("SELECT username, id FROM users")); now = int(time.time())
sql("INSERT INTO transfers(info_hash, name, size, user_id, state, first_left, left_bytes, started_at, updated_at) VALUES('a','SECRET.mkv',100,?,'done',100,0,?,?),('b','SECRET2.mkv',100,?,'stopped',100,60,?,?)", uid["bob"], now, now, uid["carl"], now, now)
r = S["carl"].get("/api/stats"); ok(r.get_json()["exchanged"] == {"done": 1, "size": 140}, "volume échangé, reprises et arrêts compris", r.get_json()["exchanged"])
ok("SECRET" not in r.get_data(as_text=True) and set(m["bob"]) == {"who", "me", "online", "films", "series", "episodes", "files", "size"}, "ni nom de fichier, ni volume par membre")
sql("UPDATE users SET banned=1 WHERE username='bob'"); d = web.get("/api/stats").get_json(); ok([x["who"] for x in d["members"]] == ["carl"] and d["library"]["films"] == 1, "membre suspendu : retiré partout")
print(f"\n{n} vérifications passées")
