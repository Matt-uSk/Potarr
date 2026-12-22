"""Bande-annonce et lien Seerr, avec un faux TMDB (en mémoire)."""
import os, shutil, sys, time
D = "/tmp/potarr-links"; shutil.rmtree(D, ignore_errors=True); os.environ.update(DATA_DIR=D, WAN_AUTODETECT="0")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app, tmdb
calls, n, down = [], 0, [False]
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
V = lambda key, type="Trailer", site="YouTube", official=True: {"key": key, "type": type, "site": site, "official": official}
def fake(key, path, **p):
    calls.append((path, p.get("language")))
    if path == "/configuration": return {}
    if path.startswith("/find/"): return {"tv_results": [{"id": 95396}]}
    if path.endswith("/videos"):
        if down[0]: raise tmdb.TmdbError("panne")
        fr = p["language"] == "fr-FR"
        if path == "/movie/1/videos": return {"results": [V("teaserFR01", "Teaser"), V("vimeo00001", site="Vimeo"), V("fanmade001", official=False), V("officielFR")]}
        if path == "/tv/95396/videos": return {"results": [] if fr else [V("anglais001")]}
        if path == "/movie/3/videos": return {"results": [V('"><script>x')]}
        return {"results": []}
    return {"title": "T", "name": "T"}
tmdb._get = fake
app = create_app(); c = app.test_client()
c.post("/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": "http://x.test", "tmdb_key": "k"})
reg = c.post("/api/agent/register", json={"username": "matt", "password": "motdepasse-matt", "services": {"qbittorrent": True, "radarr": True}}).get_json()
H = {"Authorization": "Bearer " + reg["agent_token"]}
film = lambda i: {"id": f"m{i}", "kind": "movie", "title": f"F{i}", "tmdb_id": i, "release_name": f"F{i}", "size": 10}
c.post("/api/agent/catalog", headers=H, json={"items": [film(1), film(2), film(3), {"id": "e1", "kind": "episode", "title": "S", "tvdb_id": 371980, "season": 1, "episodes": [1], "release_name": "S.S01E01", "size": 10}]})
for _ in range(50):
    if not app.enricher.pending_count: break
    time.sleep(.1)
yt = lambda **a: c.get("/api/trailer", query_string=a).get_json()["youtube"]
ok(app.test_client().get("/api/trailer?kind=movie&tmdb_id=1").status_code == 401, "sans connexion : refusé")
ok(yt(kind="movie", tmdb_id=1) == "officielFR", "bande-annonce officielle française choisie, pas le teaser ni Vimeo")
k = len(calls); ok(yt(kind="movie", tmdb_id=1) == "officielFR" and len(calls) == k, "mémorisée : TMDB n'est plus interrogé")
ok(yt(kind="episode", tvdb_id=371980) == "anglais001", "série connue par TVDB : repli sur l'anglais")
ok(yt(kind="movie", tmdb_id=3) is None, "identifiant vidéo suspect ignoré")
down[0] = True; ok(yt(kind="movie", tmdb_id=2) is None, "TMDB en panne : pas d'erreur"); down[0] = False
k = len(calls); yt(kind="movie", tmdb_id=2); ok(len(calls) > k, "et nouvel essai ensuite")
k = len(calls); ok(yt(kind="movie", tmdb_id=2) is None and len(calls) == k, "aucune bande-annonce : mémorisé aussi")
k = len(calls); ok(yt(kind="movie", tmdb_id=99999) is None and len(calls) == k, "titre hors catalogue : TMDB pas sollicité")
seerr = lambda: c.get("/api/title?kind=movie&tmdb_id=1").get_json()["seerr_url"]
hb = lambda **d: c.post("/api/agent/heartbeat", headers=H, json=d)
ok(seerr() is None, "pas de Seerr par défaut")
hb(seerr_url="http://192.168.1.10:5055/"); ok(seerr() == "http://192.168.1.10:5055", "adresse de Seerr transmise par l'agent")
hb(); ok(seerr() is not None, "ancien agent sans ce champ : conservée")
hb(seerr_url="javascript:alert(1)"); ok(seerr() is None, "adresse javascript: refusée")
hb(seerr_url="https://s.test"); hb(seerr_url=""); ok(seerr() is None, "retirée de l'agent : lien supprimé")
arr = lambda q: c.get("/api/title?" + q).get_json()["arr_url"]
FILM, SERIE = "kind=movie&tmdb_id=1", "kind=episode&tvdb_id=371980"
ok(arr(FILM) is None, "Radarr inconnu : pas de bouton")
hb(radarr_url="http://192.168.1.10:7878/", sonarr_url="http://192.168.1.10:8989")
ok(arr(FILM) == "http://192.168.1.10:7878/movie/1", "film à moi : lien vers sa page Radarr")
ok(arr(SERIE) is None, "série sans nom de page (ancien agent) : pas de lien cassé")
serie = {"id": "e1", "kind": "episode", "title": "S", "tvdb_id": 371980, "season": 1, "episodes": [1], "release_name": "S.S01E01", "size": 10, "slug": "se/ver ance"}
c.post("/api/agent/catalog", headers=H, json={"items": [film(1), serie]})
ok(arr(SERIE) == "http://192.168.1.10:8989/series/se%2Fver%20ance", "série à moi : lien vers sa page Sonarr, nom échappé")
code = c.post("/api/admin/invites", json={}).get_json()["code"]
bob = c.post("/api/agent/register", json={"invite": code, "username": "bob", "password": "motdepasse-bob", "services": {"qbittorrent": True, "radarr": True}}).get_json()
c.post("/api/agent/catalog", headers={"Authorization": "Bearer " + bob["agent_token"]}, json={"items": [film(7)]})
ok(arr("kind=movie&tmdb_id=7") is None, "film d'un pote que je n'ai pas : pas de bouton")
b = app.test_client(); b.post("/api/login", json={"username": "bob", "password": "motdepasse-bob"})
ok(b.get("/api/title?" + FILM).get_json()["arr_url"] is None, "mon adresse Radarr n'est pas montrée aux autres")
H2 = {"Authorization": "Bearer " + bob["agent_token"]}
big = dict(film(1), size=30); small = dict(film(1), size=20)
c.post("/api/agent/catalog", headers=H, json={"items": [big, dict(serie, size=10), dict(serie, id="e2", episodes=[2], release_name="S.S01E02", size=15), {"id": "x", "kind": "movie", "title": "Sans id", "release_name": "X", "size": 7}]})
c.post("/api/agent/catalog", headers=H2, json={"items": [small]})
size = {(i["kind"], i["alt"] or i["title"]): i["size"] for i in c.get("/api/catalog").get_json()["items"]}
ok(sorted(size.values()) == [7, 25, 30], "taille : une copie par film (30, pas 50), somme des épisodes pour une série")
print(f"\n{n} vérifications passées")
