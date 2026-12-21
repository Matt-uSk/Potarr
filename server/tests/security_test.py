"""Attaque un serveur neuf (BASE). Lancer sur une base vide."""
import base64, json, os, sys, time, xml.dom.minidom
import concurrent.futures as cf
import requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import bencode
B = os.environ.get("BASE", "http://127.0.0.1:7676"); n = 0
def ok(c, l):
    global n
    if not c: print("ÉCHEC :", l); sys.exit(1)
    n += 1; print("  ✓", l)
S = requests.Session(); svc = {"qbittorrent": True, "radarr": True}
ok(S.post(B+"/api/setup", json={"username": "matt", "password": "motdepasse-matt", "public_url": B}).ok, "serveur neuf")
code = S.post(B+"/api/admin/invites", json={}).json()["code"]
R = requests.post(B+"/api/agent/register", json={"invite": code, "username": "eve", "password": "motdepasse-eve", "services": svc}).json()
H = {"Authorization": "Bearer " + R["agent_token"]}
r = requests.get(B+"/")
ok("script-src 'self'" in r.headers["Content-Security-Policy"] and r.headers["X-Frame-Options"] == "DENY" and "<script>" not in r.text, "en-têtes de sécurité, aucun script en ligne")
ok(requests.post(B+"/api/login", data=b"a"*1_000_000, headers={"Content-Type": "application/json"}).status_code == 413, "corps d'1 Mo sans connexion : 413")
def gen():
    for _ in range(20): yield b"a"*50_000
ok(requests.post(B+"/api/login", data=gen(), headers={"Content-Type": "application/json"}).status_code in (401, 413), "même chose en envoi fragmenté")
ok("Secure" not in S.post(B+"/api/login", json={"username": "matt", "password": "motdepasse-matt"}).headers["Set-Cookie"], "cookie en http:// local : utilisable")
old = dict(S.cookies.get_dict())
ok(S.post(B+"/api/account/password", json={"current": "motdepasse-matt", "new": "nouveau-mdp-matt"}).ok and S.get(B+"/api/account").ok, "changement de mot de passe : session courante gardée")
ok(requests.get(B+"/api/account", cookies=old).status_code == 401, "les autres sessions sont fermées")
def cat(items): return requests.post(B+"/api/agent/catalog", headers=H, json={"items": items})
ok(cat([{"id": "m1", "kind": "movie", "title": "T\x00<b>", "tmdb_id": 1, "release_name": "Bad\x01Name", "size": 100}, {"id": "m2", "kind": "movie", "release_name": "x", "size": 10**30}, "texte"]).json()["rejected"] == 2, "catalogue : valeurs absurdes rejetées, pas de 500")
def put(info): return requests.put(B+"/api/agent/torrents/m1", headers=H, json={"info": base64.b64encode(info).decode()}).status_code
def tor(**k): return bencode.encode({"name": "Bad", "private": 1, "source": "potarr", "piece length": 16384, "pieces": b"a"*20, **k})
ok(put(b"l"*200000) == 422, "bencode imbriqué à l'infini : refusé")
ok(put(tor(name="../../x", length=100)) == 422, "nom de torrent avec ../ : refusé")
ok(put(tor(files=[{"length": 100, "path": ["..", "etc", "x"]}])) == 422, "fichier hors du dossier : refusé")
ok(put(tor(files=[{"length": 200, "path": ["a"]}, {"length": -100, "path": ["b"]}])) == 422, "taille négative : refusée")
ok(put(tor(name="東京.mkv", length=100)) == 200, "nom japonais : accepté")
k = S.get(B+"/api/account").json()["torznab"]["api_key"]
x = requests.get(B+"/torznab/api", params={"t": "search", "apikey": k})
doc = xml.dom.minidom.parseString(x.content); ih = doc.getElementsByTagName("guid")[0].firstChild.data
ok(True, "flux XML valide malgré un nom piégé")
ok(requests.get(B+"/torznab/download/"+ih, params={"apikey": k}).status_code == 200, "téléchargement d'un nom non latin")
requests.post(B+"/api/agent/heartbeat", headers=H, json={"services": "x", "hashing": [], "seeding": "z", "errors": "y"})
ok(S.get(B+"/api/admin/overview").json()["users"][1]["services"] == {}, "état d'agent mal formé : page admin intacte")
ok(S.get(B+"/api/admin/overview", headers={"X-Forwarded-For": "1.2.3.4"}).json()["settings"]["proxy_untrusted"], "proxy sans TRUSTED_PROXIES : signalé à l'admin")
E = requests.Session(); E.post(B+"/api/login", json={"username": "eve", "password": "motdepasse-eve"})
ok(E.get(B+"/api/admin/overview").status_code == 403 and E.delete(B+"/api/admin/users/1").status_code == 403, "un membre n'a pas accès à l'administration")
for m, p in (("get", "/api/catalog"), ("get", "/api/admin/overview"), ("post", "/api/requests"), ("post", "/api/admin/settings"), ("get", "/api/agent/jobs")):
    ok(getattr(requests, m)(B+p).status_code == 401, f"sans connexion : {p} refusé")
with cf.ThreadPoolExecutor(16) as ex:
    rs = list(ex.map(lambda i: requests.post(B+("/api/login" if i % 2 else "/api/agent/register"), json={"username": "matt", "password": f"essai-{i}", "services": svc}).status_code, range(60)))
ok(sum(c != 429 for c in rs) <= 10, f"60 mots de passe essayés en parallèle : {sum(c != 429 for c in rs)} vérifiés, le reste bloqué (429)")
ok(S.get(B+"/api/account").ok, "une session déjà ouverte n'est pas gênée par le blocage")
print(f"\n{n} vérifications passées")
