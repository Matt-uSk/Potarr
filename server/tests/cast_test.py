"""Notes et casting, avec un faux TMDB (sans réseau)."""
import os, shutil, sqlite3, sys, time, types
D = "/tmp/potarr-cast"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, db, security, tmdb
n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
who = lambda i, name, role, photo="/a.jpg": {"id": i, "name": name, "character": role, "profile_path": photo}
CILLIAN, TOM = who(1, "Cillian", "Soldat"), who(2, "Tom", "Farrier", None)
WORLD = {"/movie/10": {"title": "Dunkerque", "vote_average": 7.456, "vote_count": 15000, "credits": {"cast": [CILLIAN, TOM, {"id": None}, who(1, "Cillian", "encore lui")]}},
         "/movie/11": {"title": "Inception", "vote_average": 8.37, "vote_count": 36000, "credits": {"cast": [TOM, CILLIAN]}},
         "/movie/12": {"title": "Inconnu", "vote_average": 0, "vote_count": 0, "credits": {"cast": [who(3, "<script>", "x", "/../../etc/passwd")]}},
         "/movie/13": {"title": "Pas partagé", "vote_average": 5, "vote_count": 1, "credits": {"cast": [CILLIAN]}},
         "/tv/20": {"name": "Peaky", "vote_average": 8.5, "vote_count": 9000, "aggregate_credits": {"cast": [{"id": 1, "name": "Cillian", "profile_path": "/a.jpg", "roles": [{"character": "Tommy"}]}]}}}
asked, images = [], []
def fake_get(key, path, **p):
    asked.append((path, p.get("append_to_response")))
    return {"tv_results": [{"id": 20}]} if path.startswith("/find/") else WORLD.get(path)
tmdb._get = fake_get
IMG = {"type": "image/jpeg", "ok": True}
def http_get(url, timeout=0): images.append(url); return types.SimpleNamespace(ok=IMG["ok"], content=b"\xff\xd8jpeg", headers={"Content-Type": IMG["type"]})
tmdb._http = lambda: types.SimpleNamespace(get=http_get)
app = create_app(); c = app.test_client()
def sql(q, *a):
    x = sqlite3.connect(D + "/potarr.db", timeout=20); r = x.execute(q, a).fetchall(); x.commit(); x.close(); return r
def settle():
    end = time.time() + 10
    while app.enricher.pending_count and time.time() < end: time.sleep(.05)
c.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://p.test"})
tok = c.post("/api/agent/register", json={"username": "matt", "password": "motdepasse-matt", "services": {"qbittorrent": True, "radarr": True}}).get_json()["agent_token"]
code = c.post("/api/admin/invites", json={}).get_json()["code"]
bob = c.post("/api/agent/register", json={"invite": code, "username": "bob", "password": "motdepasse-bob", "services": {"qbittorrent": True, "radarr": True}}).get_json()["agent_token"]
with app.app_context(): x = db.connect(); db.set_setting(x, "tmdb_key", security.encrypt("cle")); x.close()
# une fiche déjà connue avant cette version, encore fraîche
sql("INSERT INTO meta(kind, ext_id, tmdb_id, title, trailer, fetched_at) VALUES('movie','tmdb:10',10,'Ancien titre','abc',?)", int(time.time()))
film = lambda i, **k: {"id": f"m{i}", "kind": "movie", "title": f"F{i}", "tmdb_id": i, "release_name": f"F{i}-GRP", "size": 10, **k}
c.post("/api/agent/catalog", headers={"Authorization": "Bearer " + tok}, json={"items": [film(10, rt=92), film(12, rt=0), {"id": "e", "kind": "episode", "title": "Peaky", "tvdb_id": 77, "season": 1, "episodes": [1], "release_name": "P.S01E01", "size": 5}]})
c.post("/api/agent/catalog", headers={"Authorization": "Bearer " + bob}, json={"items": [film(11, rt="n/a"), film(10, rt=250)]}); settle()
app.enricher._fetch(("movie", "tmdb:13"))
cat = {i["title"]: i for i in c.get("/api/catalog").get_json()["items"]}
ok(cat["Dunkerque"]["rating"] == 7.5 and cat["Dunkerque"]["votes"] == 15000, "fiche d'avant la mise à jour : redemandée, note reçue")
ok(cat["Inconnu"]["rating"] is None and cat["Dunkerque"]["rt"] == 92 and cat["Inconnu"]["rt"] is None and cat["Inception"]["rt"] is None, "aucun vote : pas de note ; Rotten Tomatoes hors 1–100 ignoré")
ok(("/movie/10", "credits") in asked and ("/tv/20", "aggregate_credits") in asked, "une seule requête par titre, casting compris")
k = len(asked); c.post("/api/agent/catalog", headers={"Authorization": "Bearer " + bob}, json={"items": [film(11), film(10)]}); settle(); ok(len(asked) == k, "titres à jour : pas redemandés")
t = c.get("/api/title?kind=movie&tmdb_id=10").get_json(); ok(t["rating"] == 7.5 and t["rt"] == 92, "notes sur la fiche")
r = c.get("/api/cast?kind=movie&tmdb_id=10").get_json()["cast"]
ok([(p["name"], p["role"], p["others"], p["photo"]) for p in r] == [("Cillian", "Soldat", 2, "/people/1.jpg"), ("Tom", "Farrier", 1, None)], "casting dans l'ordre, sans doublon ; « autres titres » compte seulement ce qui est partagé")
ok(c.get("/api/cast?kind=episode&tvdb_id=77").get_json()["cast"][0]["role"] == "Tommy", "série connue par son numéro TVDB : casting et rôle")
p = c.get("/api/person/1").get_json(); ok({(x["title"], x["role"]) for x in p["titles"]} == {("Dunkerque", "Soldat"), ("Inception", "Soldat"), ("Peaky", "Tommy")}, "page de l'acteur : ses titres chez les potes, pas les autres")
ok(next(x for x in p["titles"] if x["title"] == "Peaky")["tvdb_id"] == 77, "chaque titre s'ouvre par l'identifiant du catalogue")
sql("UPDATE users SET banned=1 WHERE username='bob'"); ok(len(c.get("/api/person/1").get_json()["titles"]) == 2, "titres d'un membre suspendu : masqués")
images.clear(); ok(c.get("/people/1.jpg").status_code == 200 and c.get("/people/1.jpg").status_code == 200 and len(images) == 1 and images[0].startswith("https://image.tmdb.org/"), "portrait : téléchargé une fois, puis gardé")
ok([c.get(f"/people/{i}.jpg").status_code for i in (2, 3, 99)] == [404] * 3 and len(images) == 1, "sans photo, chemin piégé ou inconnu : rien n'est téléchargé")
sql("UPDATE people SET photo='/b.jpg' WHERE id=2"); IMG["type"] = "text/html"; ok(c.get("/people/2.jpg").status_code == 404 and not os.path.exists(tmdb.PEOPLE_DIR + "/2.jpg"), "réponse qui n'est pas une image : refusée")
a = app.test_client(); ok([a.get(u).status_code for u in ("/people/1.jpg", "/api/cast?kind=movie&tmdb_id=10", "/api/person/1")] == [401] * 3, "sans connexion : refusé")
ok(c.get("/api/person/99").status_code == 404 and c.get("/api/cast?kind=x").status_code == 400, "personne ou titre inconnus")
csp = c.get("/").headers["Content-Security-Policy"]; ok("frame-src https://www.youtube-nocookie.com;" in csp and "script-src 'self';" in csp, "seul le lecteur YouTube sans cookies peut être intégré, aucun script extérieur")
print(f"\n{n} vérifications passées")
